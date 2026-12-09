import math
from datetime import datetime, timezone
import requests
import streamlit as st
import plotly.graph_objects as go
from market_data import get_chart_data

st.set_page_config(page_title="XRP Trading Bot", page_icon="⚡", layout="centered")
st.markdown("""<style>
.stApp {background:#030308;color:#f2f4ff}
.block-container {max-width:760px;padding-top:1.5rem;padding-bottom:2rem}
h1,h2,h3 {color:#f2f4ff}
[data-testid="stMetric"] {background:#090914;border:1px solid #29213D;border-radius:16px;padding:14px}
[data-testid="stVerticalBlockBorderWrapper"] {border-color:#29213D;border-radius:16px}
.stButton button[kind="primary"] {background:linear-gradient(120deg,#006caa,#123b86);border:1px solid #00BFFF;color:white;border-radius:14px;min-height:48px}
.stTabs [data-baseweb="tab-list"] {gap:8px}
.stTabs [aria-selected="true"] {color:#00BFFF}
header[data-testid="stHeader"]{display:none} #MainMenu,footer{visibility:hidden}
.block-container{max-width:460px;padding:24px 18px 110px}
.stApp{background:radial-gradient(ellipse at top,#101328,#030308 55%)}
h1{font-size:26px!important} h2{font-size:23px!important}
[data-testid="stMetric"]{background:linear-gradient(145deg,#111323,#080910);border-radius:18px;padding:18px}
.stButton button[kind="primary"]{background:linear-gradient(110deg,#007edc,#00bfff);box-shadow:0 0 22px #00bfff44;min-height:58px;font-weight:700}
.st-key-bottom_nav{position:fixed;bottom:0;left:50%;transform:translateX(-50%);width:min(100%,460px);z-index:999;background:#080912;border-top:1px solid #29213D;padding:10px 8px max(14px,env(safe-area-inset-bottom))}
.st-key-bottom_nav [data-testid="stHorizontalBlock"]{gap:4px;flex-wrap:nowrap}
.st-key-bottom_nav [data-testid="stColumn"]{min-width:0!important;flex:1 1 0!important;width:25%!important}
.st-key-bottom_nav button{min-height:52px;font-size:12px;padding:4px;border:0;background:transparent;color:#a7a8bd}
.st-key-bottom_nav button[kind="primary"]{background:#102337;color:#00BFFF;box-shadow:none;min-height:52px}
</style>""",unsafe_allow_html=True)
for key, value in {"research_active":False,"trade_amount":5.0,"spending_limit":5.0}.items():
    if key not in st.session_state:
        st.session_state[key]=value

@st.cache_data(ttl=10,show_spinner=False)
def markets():
    response=requests.get("https://external-api.kalshi.com/trade-api/v2/markets",params={"series_ticker":"KXXRP15M","status":"open","limit":100},timeout=10)
    response.raise_for_status()
    return response.json().get("markets",[])

def number(value):
    try:
        x=float(value)
        return x if math.isfinite(x) else None
    except (ValueError,TypeError):
        return None

def midpoint(market):
    bid=number(market.get("yes_bid_dollars"))
    ask=number(market.get("yes_ask_dollars"))
    return (bid+ask)/2 if bid is not None and ask is not None and 0<=bid<=ask<=1 else None

def current_market():
    now=datetime.now(timezone.utc)
    candidates=[]
    for market in markets():
        try:
            start=datetime.fromisoformat(market["open_time"].replace("Z","+00:00"))
            end=datetime.fromisoformat(market["close_time"].replace("Z","+00:00"))
            if start<=now<end:
                candidates.append((end,market))
        except (KeyError,ValueError,TypeError):
            continue
    return min(candidates,key=lambda item:item[0]) if candidates else (None,None)

@st.cache_data(ttl=15,show_spinner=False)
def chart_data():
    return get_chart_data("15 Minutes")

def price_chart(points):
    fig=go.Figure(go.Scatter(x=[p["time"] for p in points],y=[p["price"] for p in points],line={"color":"#00BFFF","width":3},fill="tozeroy",fillcolor="rgba(0,191,255,0.12)"))
    values=[p["price"] for p in points]
    if values:
        pad=max((max(values)-min(values))*.15,0.00001)
        fig.update_yaxes(range=[min(values)-pad,max(values)+pad])
    fig.update_layout(height=280,paper_bgcolor="#090914",plot_bgcolor="#090914",font_color="#d8ccff",margin=dict(l=10,r=10,t=10,b=10),showlegend=False)
    fig.update_yaxes(gridcolor="#29213D")
    st.plotly_chart(fig,use_container_width=True,config={"displayModeBar":False})

@st.fragment(run_every=10)
def contract_panel():
    try:
        end,market=current_market()
        if market is None:
            st.info("No active XRP contract found.")
            return
        seconds=max(0,int((end-datetime.now(timezone.utc)).total_seconds()))
        st.caption(market.get("title",market.get("ticker","XRP contract")))
        st.metric("Time remaining",f"{seconds//60:02d}:{seconds%60:02d}")
        p=midpoint(market)
        st.markdown("**Outcome probabilities**")
        a,b=st.columns(2)
        a.metric("YES",f"{p:.1%}" if p is not None else "Unavailable")
        b.metric("NO",f"{1-p:.1%}" if p is not None else "Unavailable")
        st.caption("Market-implied midpoint, not a validated bot forecast.")
    except Exception:
        st.warning("Kalshi feed unavailable. No probability displayed.")

def control():
    st.header("Control Panel")
    st.caption("Configure your research session.")
    a,b=st.columns(2)
    a.number_input("Trade amount ($)",min_value=1.0,step=1.0,key="trade_amount",disabled=st.session_state.research_active)
    b.number_input("Spending limit ($)",min_value=1.0,step=1.0,key="spending_limit",disabled=st.session_state.research_active)
    with st.container(border=True):
        contract_panel()
    valid=st.session_state.trade_amount<=st.session_state.spending_limit
    if not valid:
        st.warning("Trade amount must not exceed spending limit.")
    if st.session_state.research_active:
        if st.button("Stop monitoring",use_container_width=True):
            st.session_state.research_active=False
            st.rerun()
    elif st.button("Activate demo monitor",type="primary",use_container_width=True,disabled=not valid):
        st.session_state.research_active=True
        st.rerun()
    st.caption("Session-only monitoring control. Does not start or stop the separate worker or place trades.")

@st.fragment(run_every=15)
def market_view():
    st.header("Markets")
    st.caption("View only • Binance XRP/USDT proxy")
    try:
        points=chart_data()
        if points:
            st.metric("Latest candle price",f"${points[-1]['price']:.5f}")
            price_chart(points)
        else:
            st.info("Waiting for price history.")
    except Exception:
        st.warning("Binance price feed unavailable.")
    with st.container(border=True):
        contract_panel()

def performance():
    st.header("Performance")
    st.caption("Demo position monitoring")
    st.info("No verified positions connected.")
    with st.expander("Current trade details"):
        st.write("No active position.")
        st.caption("Entry price, contract chart, current value and P&L will appear when a verified demo position feed is connected.")
    st.subheader("Trade activity")
    st.caption("No recorded trades. P&L and win rate unavailable.")

def modes():
    st.header("Modes")
    with st.container(border=True):
        st.subheader("Demo Mode")
        st.caption("Practice with virtual trades using live market data. No real money is used. Currently monitoring only; simulated execution is not connected.")
        st.success("Selected")
    with st.container(border=True):
        st.subheader("Real Mode")
        st.caption("Places real trades using real money on Kalshi. You can lose money.")
        st.button("Real Mode — locked",disabled=True,use_container_width=True)
        st.caption("Unavailable until execution and safety verification are complete.")

st.title("XRP Trading Bot")
st.caption("Kalshi 15-minute markets • Demo mode • Real trading disabled")
if "active_page" not in st.session_state:
    st.session_state.active_page="Control"
views={"Control":control,"Markets":market_view,"Performance":performance,"Modes":modes}
views[st.session_state.active_page]()
with st.container(key="bottom_nav"):
    columns=st.columns(4)
    for column,(name,symbol) in zip(columns,[("Control","⌂"),("Markets","↗"),("Performance","◫"),("Modes","⚙")]):
        if column.button(f"{symbol} {name}",key="nav_"+name,type="primary" if st.session_state.active_page==name else "secondary",use_container_width=True):
            st.session_state.active_page=name
            st.rerun()
