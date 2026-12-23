"""ChronoIQ War Room. Run: streamlit run app.py"""
import logging

import streamlit as st

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
st.set_page_config(page_title="ChronoIQ War Room", page_icon="🛰️", layout="wide")

nav = st.navigation([
    st.Page("ui/war_room_page.py", title="War Room", icon="🛰️", default=True),
    st.Page("ui/strategy_arena_page.py", title="Strategy Arena", icon="♟️"),
    st.Page("ui/knowledge_page.py", title="Evidence Explorer", icon="🔎"),
    st.Page("ui/history_page.py", title="Incident History", icon="🗂"),
    st.Page("ui/evaluation_page.py", title="Evaluation", icon="📊"),
])
nav.run()
