"""Jobbfordeling – fordel påmeldte på lørdagsjobber og lag skiftplaner fra en rettferdig kø.

Kjør fra repo-roten:  uv run streamlit run jobbfordeling/app.py
"""
import streamlit as st

import queue_view
import saturday_view
import shifts_view
import users_view
from data import load_members
from db import Database

st.set_page_config(page_title="Jobbfordeling", page_icon="🗂️", layout="wide")


@st.cache_resource
def get_db() -> Database:
    return Database()


db = get_db()
st.title("Jobbfordeling")

with st.sidebar:
    if st.button("🔄 Hent data på nytt fra buk.cash", width="stretch"):
        st.cache_data.clear()
        st.rerun()

try:
    members = load_members(db)
except Exception as e:
    st.error(f"Kunne ikke hente brukere fra buk.cash: {e}")
    st.stop()

with st.sidebar:
    st.metric("Aktive medlemmer", len(members))
    missing = int(members["gender"].isna().sum())
    if missing:
        st.warning(f"{missing} mangler kjønn – sett det under **Brukere**.")

tabs = st.tabs(["🛠️ Lørdagsjobb", "📅 Skiftplan", "🔁 Kø", "👥 Brukere"])
with tabs[0]:
    saturday_view.render(db, members)
with tabs[1]:
    shifts_view.render(db, members)
with tabs[2]:
    queue_view.render(db, members)
with tabs[3]:
    users_view.render(db, members)
