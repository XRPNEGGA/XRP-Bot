from pathlib import Path
import time
from urllib.parse import urlencode
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="XRP-Bot", page_icon=str(Path(__file__).with_name("mobile_frontend") / "xrp-icon-180.png"), layout="wide", initial_sidebar_state="collapsed")
st.markdown("""<style>
.stApp {background:#0B0C12}
header[data-testid="stHeader"],#MainMenu,footer {display:none}
.block-container {padding:0!important;max-width:100%!important}
[data-testid="stVerticalBlock"] {gap:0}
iframe {display:block;border:0!important}
</style>""", unsafe_allow_html=True)
mobile = components.declare_component("xrp_mobile", path=str(Path(__file__).with_name("mobile_frontend")))

@st.cache_data(ttl=4, show_spinner=False)
def market_snapshot():
    for host in ("external-api.kalshi.com", "api.elections.kalshi.com"):
        try:
            response = requests.get(
                f"https://{host}/trade-api/v2/markets",
                params={"series_ticker": "KXXRP15M", "status": "open", "limit": 100},
                timeout=5,
            )
            response.raise_for_status()
            markets = response.json()["markets"]
            if isinstance(markets, list) and markets:
                return {"markets": markets, "fetched_at": int(time.time()*1000)}
        except (requests.RequestException, ValueError, KeyError):
            continue
    return {"markets": [], "fetched_at": int(time.time()*1000)}

def paper_request(method, path, body=None):
    try:
        url=st.secrets["PAPER_SERVICE_URL"].rstrip("/")
        token=st.secrets["PAPER_SERVICE_TOKEN"]
        if not url.startswith("https://"):
            return None
        response=requests.request(method,url+path,headers={"Authorization":"Bearer "+token},json=body,timeout=5,allow_redirects=False)
        if response.status_code == 400 and path == "/control" and body.get("action") in ("start_comparison", "stop_comparison", "activate_session", "stop_session"):
            return response.json()
        response.raise_for_status()
        return response.json() if response.status_code == 200 else None
    except (requests.RequestException, KeyError, ValueError, FileNotFoundError):
        return None

def owner_account():
    try:
        email = st.secrets.get("KALSHI_OWNER_EMAIL")
        if not isinstance(email, str) or not email.strip() or not st.secrets.get("auth"):
            return False, False
    except FileNotFoundError:
        return False, False

    user = st.user
    signed_in = getattr(user, "is_logged_in", False)
    address = getattr(user, "email", "")
    verified = getattr(user, "email_verified", False) is True
    return True, signed_in and verified and isinstance(address, str) and address.casefold() == email.strip().casefold()


def private_kalshi_balance(is_owner):
    if not is_owner:
        return None
    response = paper_request("GET", "/kalshi-balance")
    balance = response.get("balance_cents") if isinstance(response, dict) else None
    return balance if type(balance) is int else None


def private_kalshi_portfolio(is_owner):
    if not is_owner:
        st.session_state.pop("kalshi_portfolio", None)
        return None
    now = time.monotonic()
    previous = st.session_state.get("kalshi_portfolio")
    if not previous or now - previous[0] >= 15:
        previous = (now, paper_request("GET", "/kalshi-summary"))
        st.session_state["kalshi_portfolio"] = previous
    account = previous[1]
    if not isinstance(account, dict) or account.get("status") != "connected":
        return None
    as_of = account.get("as_of")
    return account if type(as_of) in (int, float) and 0 <= time.time()-as_of <= 180 else None


def request_history(event, is_owner):
    source = event.get("source")
    paths = {"paper": "/paper-history", "real": "/kalshi-history", "chart": "/paper-chart"}
    if not isinstance(source, str) or source not in paths or source == "real" and not is_owner:
        return None
    keys = ("account", "kind", "activity", "sort", "stamp", "seq", "record", "offset", "generation", "export")
    params = {k: event[k] for k in keys if type(event.get(k)) in (str, int, float) and len(str(event[k])) <= 80}
    return paper_request("GET", paths[source] + "?" + urlencode(params))


@st.fragment(run_every=2)
def dashboard():
    owner_configured, is_owner = owner_account()
    if owner_configured:
        if getattr(st.user, "is_logged_in", False):
            if st.button("Sign out of account view"):
                st.logout()
        elif st.button("Sign in to see your Kalshi balance"):
            st.login()
    now = time.monotonic()
    cached = st.session_state.get("worker_poll")
    if cached and now-cached[0] < 6 and cached[1].get("worker", {}).get("phase") == "standby":
        state = cached[1]
    else:
        state = paper_request("GET", "/state")
        st.session_state["worker_poll"] = (now, state or {})
    reply = st.session_state.get("history_reply")
    if reply and (reply.get("one_shot") or reply["source"] == "real" and not is_owner):
        st.session_state.pop("history_reply", None)
        if reply["source"] == "real" and not is_owner:
            reply = None
    event=mobile(
        snapshot=market_snapshot() if st.session_state.get("markets_visible") else None, paper=state, history_reply=reply,
        can_view_kalshi_balance=is_owner, kalshi_balance_cents=private_kalshi_balance(is_owner),
        kalshi_portfolio=private_kalshi_portfolio(is_owner),
        control_error=st.session_state.pop("paper_control_error", False),
        key="xrp_mobile_dashboard", default=None,
    )
    if isinstance(event,dict) and isinstance(event.get("id"),str) and event["id"]!=st.session_state.get("last_paper_event"):
        st.session_state["last_paper_event"]=event["id"]
        if event.get("read") == "markets":
            st.session_state["markets_visible"] = event.get("visible") is True
            st.rerun(scope="fragment")
            return
        if event.get("read") == "history":
            st.session_state["history_reply"] = {
                "id": event["id"], "source": event.get("source"), "result": request_history(event, is_owner),
                "one_shot": event.get("export") == "1" or event.get("source") == "chart" or event.get("kind") == "skips",
            }
            st.rerun(scope="fragment")
            return
        st.session_state.pop("worker_poll", None)
        result = None
        if state is not None:
            result = paper_request(
                "POST", "/control",
                {key: event.get(key) for key in ("active", "budget", "limit", "action", "spent", "minutes")},
            )
        if result is None:
            st.session_state["paper_control_error"] = True
        elif isinstance(result, dict) and isinstance(result.get("error"), str):
            st.session_state["paper_control_error"] = result["error"]
        st.rerun(scope="fragment")

st.navigation([st.Page(dashboard, title="XRP Trading Bot")], position="hidden").run()

