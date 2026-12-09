
import streamlit as st

st.set_page_config(
    page_title="15 minute XRP",
    page_icon="👾",
    layout="centered"
)

st.markdown("""
<style>
.stApp {
    background: #030308;
    color: #00BFFF;
}
header {
    background: transparent !important;
}
footer, #MainMenu {
    visibility: hidden;
}
.block-container {
    max-width: 750px;
    padding-top: 2rem;
    text-align: center;
}
.stApp, .stApp p, .stApp label,
.stApp h1, .stApp h2, .stApp h3,
.stApp span, .stApp div {
    color: #00BFFF;
}
h1 {
    color: #00BFFF !important;
    text-align: center !important;
    font-size: 2.5rem !important;
    font-weight: 900 !important;
    text-shadow: 0 0 8px #008cff, 0 0 22px #0066ff;
}
h2, h3 {
    text-align: center !important;
    text-shadow: 0 0 8px #007bff;
}
[data-testid="stWidgetLabel"] {
    justify-content: center;
}
div[data-baseweb="input"] {
    position: relative;
    isolation: isolate;
    border-radius: 12px;
    background: #050508 !important;
    overflow: hidden;
}
div[data-baseweb="input"]::before {
    content: "";
    position: absolute;
    z-index: 0;
    inset: -150%;
    background: conic-gradient(
        from 0deg,
        transparent 0deg,
        transparent 255deg,
        #003cff 285deg,
        #00bfff 315deg,
        #ffffff 325deg,
        #00bfff 338deg,
        transparent 355deg
    );
    animation: blueChase 2.2s linear infinite;
}
div[data-baseweb="input"]::after {
    content: "";
    position: absolute;
    z-index: 0;
    inset: 2px;
    border-radius: 10px;
    background: #050508;
    pointer-events: none;
}
div[data-baseweb="input"] input {
    position: relative;
    z-index: 1;
    background: transparent !important;
    color: #00BFFF !important;
    text-align: center;
    border: none !important;
}
div[data-baseweb="input"]:focus-within {
    box-shadow: 0 0 12px #007bff;
}
.stButton button {
    position: relative;
    isolation: isolate;
    overflow: hidden;
    border: none !important;
    border-radius: 12px !important;
    background: #080514 !important;
    color: #bf7bff !important;
    padding: 12px 28px !important;
}
.stButton button::before {
    content: "";
    position: absolute;
    z-index: -2;
    inset: -150%;
    background: conic-gradient(
        from 0deg,
        transparent 0deg,
        transparent 255deg,
        #6500ff 285deg,
        #b000ff 315deg,
        #ffffff 325deg,
        #d000ff 338deg,
        transparent 355deg
    );
    animation: purpleChase 2.2s linear infinite;
}
.stButton button::after {
    content: "";
    position: absolute;
    z-index: -1;
    inset: 2px;
    border-radius: 10px;
    background: #080514;
}
.stButton button:hover {
    box-shadow: 0 0 15px #9b00ff;
    color: #ffffff !important;
}
@keyframes blueChase {
    to { transform: rotate(360deg); }
}
@keyframes purpleChase {
    to { transform: rotate(360deg); }
}
hr {
    border-color: #006dff !important;
    box-shadow: 0 0 6px #006dff;
}
div[data-testid="stAlert"] {
    background: #070b18;
    border: 1px solid #006dff;
    border-radius: 12px;
    text-align: center;
}
.stApp [data-testid="stMarkdownContainer"] {
    text-align: center;
}
div[data-testid="stMetric"] {
    background: #090914;
    border: 1px solid #29213D;
    border-radius: 12px;
    padding: 14px;
}
</style>
""", unsafe_allow_html=True)

st.markdown(
    "<h1>15 minute XRP !👾!</h1>",
    unsafe_allow_html=True
)
st.caption("KALSHI  •  XRP  •  TRADING COMMAND CENTER")
st.divider()

st.subheader("BOT CONTROL CENTER")
st.info("BOT STATUS: STANDBY")
st.warning(
    "LIVE TRADING IS DISABLED. "
    "Order execution, fill tracking, risk controls, "
    "and automatic exits still need verification."
)

st.divider()
st.subheader("TRADING SETTINGS")

trade_amount = st.number_input(
    "TRADE AMOUNT ($)",
    min_value=1.0,
    value=5.0,
    step=1.0
)
session_cap = st.number_input(
    "SESSION LIMIT ($)",
    min_value=1.0,
    value=5.0,
    step=1.0
)

col1, col2 = st.columns(2)
with col1:
    st.metric("TRADE SIZE", f"${trade_amount:.2f}")
with col2:
    st.metric("SESSION CAP", f"${session_cap:.2f}")

st.caption(
    "Settings are displayed here; they are not yet "
    "connected to live order execution."
)

st.divider()
st.subheader("ACCOUNT CONNECTION")

try:
    credentials_ready = (
        "KALSHI_API_KEY_ID" in st.secrets
        and "KALSHI_PRIVATE_KEY" in st.secrets
    )
except Exception:
    credentials_ready = False

if credentials_ready:
    st.success("KALSHI CREDENTIALS CONFIGURED")
else:
    st.warning("KALSHI CREDENTIALS NOT CONFIGURED")

st.divider()
st.subheader("MARKET CONNECTIONS")

try:
    from market_data import get_binance_data
    data = get_binance_data()
    st.success("BINANCE DATA CONNECTED")
    st.metric("XRP SPOT PRICE", f"${data['price']:.5f}")
except Exception:
    st.warning("BINANCE DATA CONNECTION UNAVAILABLE")

st.info("KALSHI MARKET CONNECTION: NOT YET VERIFIED")

st.divider()
st.subheader("APP NAVIGATION")
st.write("📊 LIVE TRADING — Chart, live P&L and trade activity")
st.write("⚖️ MARKET COMPARISON — Binance versus Kalshi")
st.caption("Use the menu in the upper-left corner to switch pages.")

st.divider()
if st.button("REFRESH COMMAND CENTER"):
    st.rerun()
