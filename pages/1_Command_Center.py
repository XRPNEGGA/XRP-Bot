
import streamlit as st

st.markdown("""
<style>
.stApp {
    background: #030308;
    color: #00BFFF;
}
.block-container {
    max-width: 850px;
    padding-top: 2rem;
    text-align: center;
}
h1, h2, h3, p, label {
    color: #00BFFF;
}
h1 {
    text-shadow: 0 0 8px #008cff, 0 0 22px #0066ff;
    font-weight: 900;
}
div[data-testid="stMetric"] {
    background: #090914;
    border: 1px solid #29213D;
    border-radius: 12px;
    padding: 14px;
}
div[data-testid="stAlert"] {
    background: #070b18;
    border: 1px solid #006dff;
    border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)

st.markdown(
    "<h1>15 minute XRP !👾!</h1>",
    unsafe_allow_html=True
)
st.caption("KALSHI • XRP • TRADING COMMAND CENTER")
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

st.caption("Settings are not yet connected to live order execution.")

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
except Exception as error:
    st.warning(f"BINANCE DATA UNAVAILABLE: {error}")

st.info("KALSHI MARKET CONNECTION: NOT YET VERIFIED")

st.divider()
st.caption("Select a page using the navigation buttons above.")
