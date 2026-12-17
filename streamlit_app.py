"""Northwind Q&A web app: public chat, reviewer page and dashboard.

    streamlit run streamlit_app.py
"""

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

st.set_page_config(page_title="Northwind Q&A demo", page_icon="💬", layout="centered")

pages = st.navigation([
    st.Page("web/chat.py", title="Chat", icon="💬", default=True),
    st.Page("web/review.py", title="Review", icon="🧑‍💼"),
    st.Page("web/dashboard.py", title="Dashboard", icon="📊"),
])
pages.run()
