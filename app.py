from pathlib import Path
import time
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="XRP Trading Bot", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""<style>
.stApp {background:#020307}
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
        if response.status_code == 400 and path == "/control" and body.get("action") in ("start_comparison", "stop_comparison"):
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
        previous = (now, paper_request("GET", "/kalshi-portfolio"))
        st.session_state["kalshi_portfolio"] = previous
    return previous[1]


@st.fragment(run_every=2)
def dashboard():
    owner_configured, is_owner = owner_account()
    if owner_configured:
        if getattr(st.user, "is_logged_in", False):
            if st.button("Sign out of account view"):
                st.logout()
        elif st.button("Sign in to see your Kalshi balance"):
            st.login()
    state=paper_request("GET","/state")
    event=mobile(
        snapshot=market_snapshot(), paper=state,
        can_view_kalshi_balance=is_owner, kalshi_balance_cents=private_kalshi_balance(is_owner),
        kalshi_portfolio=private_kalshi_portfolio(is_owner),
        control_error=st.session_state.pop("paper_control_error", False),
        key="xrp_mobile_dashboard", default=None,
    )
    if isinstance(event,dict) and isinstance(event.get("id"),str) and event["id"]!=st.session_state.get("last_paper_event"):
        st.session_state["last_paper_event"]=event["id"]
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

