"""ChronoIQ Agentic Incident Commander. Run: streamlit run app.py"""
import logging

import streamlit as st

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
st.set_page_config(page_title="ChronoIQ Incident Commander", page_icon="🚨", layout="wide")

nav = st.navigation([
    st.Page("ui/commander_page.py", title="Agentic Incident Commander", icon="🚨", default=True),
    st.Page("ui/knowledge_page.py", title="Knowledge Investigation (Week 2)", icon="⏱"),
    st.Page("ui/history_page.py", title="Incident History", icon="🗂"),
    st.Page("ui/evaluation_page.py", title="Agent Evaluation", icon="📊"),
])
nav.run()
