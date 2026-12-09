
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

@st.fragment(run_every=5)
def render_xrp_chart():
    import plotly.graph_objects as go
    from market_data import get_binance_data, get_chart_data

    st.divider()
    st.subheader("XRP Live Price Chart")

    timeframe = st.radio(
        "Chart timeframe",
        [
            "1 Month",
            "1 Week",
            "1 Day",
            "4 Hours",
            "1 Hour",
            "15 Minutes",
            "5 Minutes",
            "1 Minute",
            "Live"
        ],
        index=8,
        horizontal=True,
        key="xrp_chart_timeframe"
    )

    try:
        market = get_binance_data()
        history = get_chart_data(timeframe)

        if not history:
            st.warning("No chart data available.")
            return

        prices = [point["price"] for point in history]
        current_price = market["price"]
        high_price = max(prices)
        low_price = min(prices)
        change = ((prices[-1] / prices[0]) - 1) * 100

        col1, col2, col3 = st.columns(3)

        col1.metric("Current XRP", f"${current_price:.5f}")
        col2.metric("Range High", f"${high_price:.5f}")
        col3.metric(
            "Range Change",
            f"{change:+.2f}%"
        )

        fig = go.Figure()

        # Soft purple glow behind the main price line
        fig.add_trace(go.Scatter(
            x=[point["time"] for point in history],
            y=prices,
            mode="lines",
            line=dict(
                color="rgba(139,92,246,0.20)",
                width=9
            ),
            hoverinfo="skip",
            showlegend=False
        ))

        # Main lavender-purple price line
        fig.add_trace(go.Scatter(
            x=[point["time"] for point in history],
            y=prices,
            mode="lines",
            name="XRP Price",
            line=dict(
                color="#8B5CF6",
                width=2.5
            ),
            fill="tozeroy",
            fillcolor="rgba(139,92,246,0.07)"
        ))

        fig.update_layout(
            height=430,
            paper_bgcolor="#050508",
            plot_bgcolor="#050508",
            font=dict(color="#8B5CF6"),
            margin=dict(l=10, r=10, t=25, b=10),
            hovermode="x unified",
            showlegend=False,
            xaxis=dict(
                showgrid=True,
                gridcolor="#242033",
                title=None
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor="#242033",
                title="Price (USDT)",
                tickprefix="$"
            )
        )

        st.plotly_chart(
            fig,
            use_container_width=True,
            config={"displayModeBar": False}
        )

        st.caption(
            f"Source: Binance XRPUSDT • "
            f"Selected range: {timeframe} • "
            f"Refreshes every 5 seconds while open"
        )

    except Exception as e:
        st.error(f"Chart data error: {e}")


render_xrp_chart()
