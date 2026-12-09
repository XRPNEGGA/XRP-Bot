
import streamlit as st

st.set_page_config(
    page_title="15 minute XRP",
    page_icon="👾",
    layout="wide"
)

pages = [
    st.Page(
        "pages/1_Command_Center.py",
        title="Command Center",
        icon="🎛️",
        default=True
    ),
    st.Page(
        "pages/2_Live_Trading.py",
        title="Live Trading",
        icon="📈"
    ),
    st.Page(
        "pages/3_Market_Comparison.py",
        title="Market Comparison",
        icon="⚖️"
    )
]

navigation = st.navigation(pages, position="top")
navigation.run()
