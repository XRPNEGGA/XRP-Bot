from pathlib import Path
import time
import hmac
from urllib.parse import urlencode
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="XRP-Bot",
    page_icon=str(
        Path(__file__).with_name("mobile_frontend")
        / "xrp-icon-180.png"
    ),
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""<style>
.stApp {background:#0B0C12}
header[data-testid="stHeader"],#MainMenu,footer {display:none}
.block-container {padding:0!important;max-width:100%!important}
[data-testid="stVerticalBlock"] {gap:0}
iframe {display:block;border:0!important}
.st-key-lock_kalshi_account {padding:4px 12px;max-width:430px;margin:auto;width:100%}
.st-key-lock_kalshi_account button {background:#151221!important;color:#A78BFA!important;border:1px solid #A78BFA!important;border-radius:12px!important;min-height:36px;box-shadow:0 0 8px #A78BFA33}
[data-testid="stForm"] {max-width:430px;margin:auto;border-color:#303044!important;background:#151221;border-radius:16px}
[data-testid="stFormSubmitButton"] button {color:#00CFFF!important;border-color:#00CFFF!important;background:#151221!important}
</style>""", unsafe_allow_html=True)

mobile = components.declare_component(
    "xrp_mobile",
    path=str(Path(__file__).with_name("mobile_frontend")),
)


@st.cache_resource
def market_feed_state():
    from threading import Lock
    return {"lock": Lock(), "retry_at": 0.0, "delay": 2.0, "last": None}


@st.cache_data(ttl=1.5, show_spinner=False)
def market_snapshot():
    state = market_feed_state()
    with state["lock"]:
        if time.monotonic() < state["retry_at"]:
            return state["last"] or {"markets": [], "fetched_at": 0}
        for host in ("external-api.kalshi.com", "api.elections.kalshi.com"):
            try:
                response = requests.get(
                    f"https://{host}/trade-api/v2/markets",
                    params={"series_ticker": "KXXRP15M", "status": "open", "limit": 100},
                    timeout=5,
                )
                if response.status_code == 429:
                    try:
                        retry = float(response.headers.get("Retry-After", "0"))
                    except (ValueError, TypeError):
                        retry = 0
                    state["retry_at"] = time.monotonic() + max(state["delay"], retry)
                    state["delay"] = min(60.0, state["delay"] * 2)
                    break
                response.raise_for_status()
                markets = response.json()["markets"]
                if isinstance(markets, list) and markets:
                    state["last"] = {"markets": markets, "fetched_at": int(time.time() * 1000)}
                    state["delay"] = 2.0
                    state["retry_at"] = 0.0
                    return state["last"]
            except (requests.RequestException, ValueError, KeyError):
                continue
        return state["last"] or {"markets": [], "fetched_at": 0}


def paper_request(method, path, body=None):
    try:
        url = st.secrets["PAPER_SERVICE_URL"].rstrip("/")
        token = st.secrets["PAPER_SERVICE_TOKEN"]

        if not (url.startswith("https://") or url == "http://127.0.0.1:8080"):
            return None

        response = requests.request(
            method,
            url + path,
            headers={"Authorization": "Bearer " + token},
            json=body,
            timeout=5,
            allow_redirects=False,
        )

        if (
            response.status_code == 400
            and path == "/control"
            and isinstance(body, dict)
            and body.get("action") in (
                "start_comparison",
                "stop_comparison",
                "activate_session",
                "stop_session",
            )
        ):
            return response.json()

        response.raise_for_status()

        return (
            response.json()
            if response.status_code == 200
            else None
        )

    except (
        requests.RequestException,
        KeyError,
        ValueError,
        FileNotFoundError,
    ):
        return None


def lock_owner_account():
    st.session_state.pop("owner_authenticated", None)
    st.session_state.pop("owner_authenticated_at", None)
    st.session_state.pop("kalshi_portfolio", None)
    st.session_state.pop("history_reply", None)


def owner_account():
    try:
        password = st.secrets.get("KALSHI_OWNER_PASSWORD")
    except FileNotFoundError:
        lock_owner_account()
        st.error("Login is unavailable. Contact the app owner.")
        return False

    if not isinstance(password, str) or not password:
        lock_owner_account()
        st.error("Login is unavailable. Contact the app owner.")
        return False

    authenticated = st.session_state.get(
        "owner_authenticated", False
    )

    authenticated_at = st.session_state.get(
        "owner_authenticated_at", 0
    )

    if authenticated and (
        0 <= time.monotonic() - authenticated_at < 3600
    ):
        return True

    lock_owner_account()

    st.markdown("""<style>
    [data-testid="stMainBlockContainer"]:has(.xrp-login-title), .stMainBlockContainer:has(.xrp-login-title) {
      box-sizing:border-box!important;max-width:430px!important;width:100%!important;
      min-height:100dvh!important;padding:24px!important;display:flex!important;
      flex-direction:column!important;justify-content:center!important;margin-inline:auto!important;
    }
    [data-testid="stMain"]:has(.xrp-login-title) {background:#0D0E13!important}
    .xrp-login-title {text-align:center;color:#00CFFF;font-size:clamp(27px,8vw,34px);font-weight:600;line-height:1.2;margin:0 0 12px}
    [data-testid="stForm"] {box-sizing:border-box!important;width:100%!important;background:#151221!important;border:1px solid #303044!important;border-radius:16px!important;padding:16px!important}
    [data-testid="stForm"] [data-testid="stWidgetLabel"] p {color:#D0C5E5!important;font-size:20px!important;font-weight:500!important}
    [data-testid="stForm"] [data-baseweb="input"], [data-testid="stForm"] [data-baseweb="base-input"] {background:#0D0E13!important;box-shadow:none!important}
    [data-testid="stForm"] [data-baseweb="input"] {border:1px solid #A78BFA!important;border-radius:8px!important;min-height:48px!important;overflow:hidden}
    [data-testid="stForm"] [data-baseweb="input"]::before {content:"";display:block;flex:0 0 16px;width:16px;height:16px;margin-left:12px;background:center/contain no-repeat url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23A78BFA' stroke-width='2'%3E%3Crect x='5' y='10' width='14' height='11' rx='2'/%3E%3Cpath d='M8 10V7a4 4 0 0 1 8 0v3M12 14v3'/%3E%3C/svg%3E")}
    [data-testid="stForm"] input {background:#0D0E13!important;color:#D0C5E5!important;font-size:18px!important}
    [data-testid="stForm"] input::placeholder {color:#A9A2BA!important}
    [data-testid="stForm"] [data-baseweb="input"] button, [data-testid="stForm"] [data-baseweb="input"] button svg {color:#A78BFA!important;background:#0D0E13!important;fill:currentColor}
    [data-testid="stFormSubmitButton"], [data-testid="stFormSubmitButton"] > div {width:100%!important}
    [data-testid="stFormSubmitButton"] button {width:100%!important;min-height:52px!important;border:1px solid #00CFFF!important;background:#151221!important;color:#00CFFF!important;border-radius:12px!important;font-weight:600!important}
    [data-testid="stFormSubmitButton"] button p {font-size:20px!important}
    [data-testid="stForm"] [data-testid="stVerticalBlock"] {gap:12px!important}
     
    [data-testid="stMainBlockContainer"]:has(.xrp-login-title) {position:relative!important;min-height:100dvh!important;display:grid!important;align-content:center!important;justify-items:stretch!important}
    [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .xrp-login-title):has(> [data-testid="stForm"]) {min-height:calc(100dvh - 48px)!important;display:flex!important;justify-content:center!important;gap:24px!important}
    [data-testid="stForm"] {margin:0 auto!important;max-width:382px!important}
    .xrp-login-title {margin:0 0 12px!important}
    [data-testid="stForm"] [data-testid="stTextInput"] [data-baseweb="input"], [data-testid="stForm"] [data-testid="stTextInput"] [data-baseweb="base-input"] {border-color:#A78BFA!important;background:#0D0E13!important}
    [data-testid="stForm"] [data-testid="stTextInput"] [data-baseweb="input"] {outline:1px solid #A78BFA!important;outline-offset:-1px!important}
    [data-testid="stForm"] [data-testid="stTextInput"] button, [data-testid="stForm"] [data-testid="stTextInput"] button svg {background:#0D0E13!important;color:#A78BFA!important}
    [data-testid="stForm"] [data-testid="stTextInput"] input {padding-left:36px!important;background:#0D0E13 url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23A78BFA' stroke-width='2'%3E%3Crect x='5' y='10' width='14' height='11' rx='2'/%3E%3Cpath d='M8 10V7a4 4 0 0 1 8 0v3M12 14v3'/%3E%3C/svg%3E") no-repeat 12px center / 16px!important}
    [data-testid="stForm"] [data-baseweb="input"]::before {display:none!important}
    
    [data-testid="stMainBlockContainer"]:has(.xrp-login-title) {width:100%!important;max-width:430px!important;justify-content:stretch!important;grid-template-columns:minmax(0,1fr)!important}
    [data-testid="stMainBlockContainer"]:has(.xrp-login-title) [data-testid="stVerticalBlock"]:has(.xrp-login-title) {width:100%!important;min-width:0!important}
    .xrp-login-title {margin-bottom:24px!important;font-weight:600!important}
    [data-testid="stForm"] {width:100%!important;max-width:none!important;padding:16px!important}
    [data-testid="stForm"] [data-testid="stTextInput"] {position:relative!important}
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child {position:relative!important;border:1px solid #A78BFA!important;border-radius:9px!important;background:#0D0E13!important;overflow:hidden!important}
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child::after {content:"";position:absolute;left:12px;top:50%;transform:translateY(-50%);width:16px;height:16px;pointer-events:none;background:center/contain no-repeat url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23A78BFA' stroke-width='2'%3E%3Crect x='5' y='10' width='14' height='11' rx='2'/%3E%3Cpath d='M8 10V7a4 4 0 0 1 8 0v3M12 14v3'/%3E%3C/svg%3E")}
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child div {background-color:#0D0E13!important;border-color:transparent!important;box-shadow:none!important}
    [data-testid="stForm"] [data-testid="stTextInput"] input {background:#0D0E13!important;padding-left:36px!important;font-size:17px!important}
    [data-testid="stForm"] [data-testid="stTextInput"] button {align-self:stretch!important;height:auto!important;background:#0D0E13!important}
    /* Keep BaseWeb's focus/error styling from coloring the login border red. */
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child {border-color:#A78BFA!important;outline:none!important;box-shadow:none!important}
    [data-testid="stForm"] [data-testid="stTextInput"] [data-baseweb="input"],
    [data-testid="stForm"] [data-testid="stTextInput"] [data-baseweb="base-input"],
    [data-testid="stForm"] [data-testid="stTextInput"] input {border-color:transparent!important;outline:none!important;box-shadow:none!important}
    [data-testid="stForm"]:has(.xrp-login-invalid) [data-testid="stTextInput"] > div:last-child {border-color:#FF7692!important}
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child,
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child:focus-within {border:1px solid #A78BFA!important;outline:0!important;box-shadow:none!important}
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child *,
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child *:focus,
    [data-testid="stForm"] [data-testid="stTextInput"] > div:last-child *:focus-within {border-color:transparent!important;outline:0!important;box-shadow:none!important}
    [data-testid="stForm"]:has(.xrp-login-invalid) [data-testid="stTextInput"] > div:last-child {border:1px solid #FF7692!important}
    .xrp-login-invalid {color:#FF7692;font-size:14px}
    </style><div class="xrp-login-title">Welcome back!</div>""", unsafe_allow_html=True)

    with st.form(
        "kalshi_owner_login",
        clear_on_submit=True,
    ):
        entered = st.text_input(
            "Password",
            type="password",
            placeholder="Enter your password",
        )

        submitted = st.form_submit_button(
            "Login", use_container_width=True
        )

        if submitted:
            now = time.monotonic()
            last_attempt = st.session_state.get(
                "owner_last_attempt", -100
            )

            if now - last_attempt < 5:
                st.error(
                    "Please wait before trying again."
                )
                return False

            st.session_state["owner_last_attempt"] = now

            if hmac.compare_digest(
                entered.encode("utf-8"),
                password.encode("utf-8"),
            ):
                st.session_state[
                    "owner_authenticated"
                ] = True

                st.session_state[
                    "owner_authenticated_at"
                ] = now

                st.rerun()

            else:
                st.markdown('<div class="xrp-login-invalid" role="alert">Incorrect password.</div>', unsafe_allow_html=True)

    return False


def private_kalshi_balance(is_owner):
    if not is_owner:
        return None

    response = paper_request(
        "GET",
        "/kalshi-balance",
    )

    balance = (
        response.get("balance_cents")
        if isinstance(response, dict)
        else None
    )

    return balance if type(balance) is int else None


def private_kalshi_portfolio(is_owner):
    if not is_owner:
        st.session_state.pop("kalshi_portfolio", None)
        return None

    now = time.monotonic()

    previous = st.session_state.get(
        "kalshi_portfolio"
    )

    if not previous or now - previous[0] >= 15:
        previous = (
            now,
            paper_request("GET", "/kalshi-summary"),
        )

        st.session_state["kalshi_portfolio"] = previous

    account = previous[1]
    if not isinstance(account, dict) or account.get("status") != "connected":
        return None
    as_of = account.get("as_of")
    return account if type(as_of) in (int, float) and 0 <= time.time()-as_of <= 180 else None


def request_history(event, is_owner):
    source = event.get("source")

    paths = {
        "paper": "/paper-history",
        "real": "/kalshi-history",
        "chart": "/paper-chart",
        "session": "/paper-session-report",
    }

    if (
        not isinstance(source, str)
        or source not in paths
        or (source in ("real", "session") and not is_owner)
    ):
        return None

    keys = (
        "account",
        "kind",
        "activity",
        "sort",
        "stamp",
        "seq",
        "record",
        "offset",
        "generation",
        "export",
    )

    params = {
        k: event[k]
        for k in keys
        if type(event.get(k)) in (str, int, float)
        and len(str(event[k])) <= 80
    }

    return paper_request(
        "GET",
        paths[source] + "?" + urlencode(params),
    )


@st.fragment(run_every=2)
def dashboard():
    is_owner = owner_account()
    if not is_owner:
        return

    now = time.monotonic()

    cached = st.session_state.get("worker_poll")

    if (
        cached
        and now - cached[0] < 6
        and cached[1].get("worker", {}).get("phase")
        == "standby"
    ):
        state = cached[1]

    else:
        state = paper_request("GET", "/state")

        st.session_state["worker_poll"] = (
            now,
            state or {},
        )

    reply = st.session_state.get("history_reply")
    if reply and reply.get("one_shot"):
        st.session_state.pop("history_reply", None)

    if (
        reply
        and reply.get("source") == "real"
        and not is_owner
    ):
        reply = None

    balance = private_kalshi_balance(is_owner)

    portfolio = private_kalshi_portfolio(is_owner)

    if is_owner and balance is None:
        st.caption(
            "Kalshi balance unavailable. "
            "Waiting for a valid production account response."
        )

    event = mobile(
        snapshot=market_snapshot(),
        paper=state,
        history_reply=reply,
        can_view_kalshi_balance=is_owner,
        kalshi_balance_cents=balance,
        kalshi_portfolio=portfolio,
        control_error=st.session_state.pop(
            "paper_control_error",
            False,
        ),
        key="xrp_mobile_dashboard",
        default=None,
    )

    if (
        isinstance(event, dict)
        and isinstance(event.get("id"), str)
        and event["id"] != st.session_state.get(
            "last_paper_event"
        )
    ):
        st.session_state["last_paper_event"] = event["id"]

        if event.get("action") == "logout":
            lock_owner_account()
            st.session_state.pop("worker_poll", None)
            st.rerun()
            return

        if event.get("read") == "markets":
            st.session_state["markets_visible"] = (
                event.get("visible") is True
            )

            st.rerun(scope="fragment")
            return

        if event.get("read") == "history":
            st.session_state["history_reply"] = {
                "id": event["id"],
                "source": event.get("source"),
                "one_shot": str(event.get("export")) == "1"
                or event.get("source") in ("chart", "session")
                or event.get("kind") in ("skips", "valuations"),
                "result": request_history(
                    event,
                    is_owner,
                ),
            }

            st.rerun(scope="fragment")
            return

        st.session_state.pop("worker_poll", None)

        result = None

        if state is not None:
            result = paper_request(
                "POST",
                "/control",
                {
                    key: event.get(key)
                    for key in (
                        "active",
                        "budget",
                        "limit",
                        "action",
                        "spent",
                        "minutes",
                        "reset_spending",
                    )
                    if key in event
                },
            )

        if result is None:
            st.session_state[
                "paper_control_error"
            ] = True

        elif (
            isinstance(result, dict)
            and isinstance(result.get("error"), str)
        ):
            st.session_state[
                "paper_control_error"
            ] = result["error"]

        st.rerun(scope="fragment")


st.navigation(
    [st.Page(dashboard, title="XRP Trading Bot")],
    position="hidden",
).run()
