
import streamlit as st

st.set_page_config(
    page_title="15 minute XRP",
    page_icon="👾",
    layout="centered"
)

st.markdown("""
<style>
/* BLACK BACKGROUND */
.stApp {
    background: #030308;
    color: #00BFFF;
}

header, footer, #MainMenu {
    visibility: hidden;
}

/* CENTER THE APP */
.block-container {
    max-width: 650px;
    padding-top: 3rem;
    text-align: center;
}

/* ALL TEXT NEON BLUE */
.stApp, .stApp p, .stApp label,
.stApp h1, .stApp h2, .stApp h3,
.stApp span, .stApp div {
    color: #00BFFF;
}

/* MAIN TITLE */
h1 {
    color: #00BFFF !important;
    text-align: center !important;
    font-size: 2.5rem !important;
    font-weight: 900 !important;
    text-shadow: 0 0 8px #008cff, 0 0 22px #0066ff;
}

/* SECTION HEADINGS */
h2, h3 {
    text-align: center !important;
    text-shadow: 0 0 8px #007bff;
}

/* CENTER LABELS */
[data-testid="stWidgetLabel"] {
    justify-content: center;
}

/* INPUT BOXES - ANIMATED BLUE CHASING BORDER */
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

/* KEEP INPUT TEXT ABOVE THE BORDER LAYER */
div[data-baseweb="input"] input {
    position: relative;
    z-index: 1;
    background: transparent !important;
    color: #00BFFF !important;
    text-align: center;
    border: none !important;
}

/* INPUT GLOW */
div[data-baseweb="input"]:focus-within {
    box-shadow: 0 0 12px #007bff;
}

/* PURPLE ANIMATED BUTTON BORDER */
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

/* ANIMATIONS */
@keyframes blueChase {
    to { transform: rotate(360deg); }
}

@keyframes purpleChase {
    to { transform: rotate(360deg); }
}

/* DIVIDERS */
hr {
    border-color: #006dff !important;
    box-shadow: 0 0 6px #006dff;
}

/* STATUS BOXES */
div[data-testid="stAlert"] {
    background: #070b18;
    border: 1px solid #006dff;
    border-radius: 12px;
    text-align: center;
}

/* REDUCE EXTRA STREAMLIT COLOR ACCENTS */
.stApp [data-testid="stMarkdownContainer"] {
    text-align: center;
}
</style>
""", unsafe_allow_html=True)

st.markdown(
    "<h1>15 minute XRP !👾!</h1>",
    unsafe_allow_html=True
)

st.caption("KALSHI  •  XRP  •  15-MINUTE MARKETS")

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

st.write(f"TRADE AMOUNT: ${trade_amount:.2f}")
st.write(f"SESSION LIMIT: ${session_cap:.2f}")

st.divider()

st.subheader("ACCOUNT CONNECTION")

if (
    "KALSHI_API_KEY_ID" in st.secrets
    and "KALSHI_PRIVATE_KEY" in st.secrets
):
    st.info("KALSHI CREDENTIALS CONFIGURED")
else:
    st.warning("KALSHI CREDENTIALS NOT CONFIGURED")

st.divider()

st.subheader("BOT STATUS")

st.info("WAITING FOR MARKET-DATA CONNECTION")

st.warning(
    "LIVE TRADING IS DISABLED UNTIL ORDER EXECUTION, "
    "FILL TRACKING, AND AUTOMATIC EXITS ARE VERIFIED."
)

if st.button("REFRESH DASHBOARD"):
    st.rerun()

st.divider()
st.subheader("Live XRP Market Data")

if st.button("Refresh XRP Data"):
    try:
        from market_data import get_binance_data

        data = get_binance_data()

        st.success("Binance data connected.")

        st.metric("XRP Price", f"${data['price']:.4f}")
        st.metric("24-Hour Change", f"{data['change_24h']:.2f}%")
        st.metric("1-Minute Change", f"{data['change_1m']:.4f}%")
        st.metric("5-Minute Change", f"{data['change_5m']:.4f}%")

        st.write(
            f"24-hour volume: {data['volume_24h_xrp']:,.0f} XRP"
        )

        st.write(
            f"1-minute volume: {data['volume_1m_xrp']:,.0f} XRP"
        )

    except Exception as e:
        st.error(f"Binance connection failed: {e}")
