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

@st.fragment(run_every=5)
def dashboard():
    mobile(snapshot=market_snapshot(), key="xrp_mobile_dashboard", default=None)

dashboard()

