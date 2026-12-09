from pathlib import Path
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
components.html(Path(__file__).with_name("mobile_ui.html").read_text(encoding="utf-8"), height=850, scrolling=True)
