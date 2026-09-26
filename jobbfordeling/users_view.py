"""Fane 4: lokal info per bruker som ikke finnes i buk.cash (skiftkø, notat)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from allocator import ROLES
from db import Database
from ui import bump, role_label


def render(db: Database, members: pd.DataFrame) -> None:
    st.caption("Brukere hentes fra buk.cash. Skiftkø og notater lagres lokalt i denne appen.")

    roles = st.pills(
        "Rolle", [*ROLES, "u13", "unknown"], default=list(ROLES), selection_mode="multi", format_func=role_label
    )

    df = members[members["group"].isin(roles or [])]

    display = pd.DataFrame({
        "id": df["id"],
        "Navn": df["name"],
        "Rolle": df["group"].map(role_label),
        "Alder": df["age"],
        "I skiftkø": ~df["excluded"],
        "Notat": df["note"],
    })
    edited = st.data_editor(
        display,
        key=f"users_{st.session_state.get('users_ver', 0)}",
        hide_index=True,
        width="stretch",
        height=600,
        disabled=["Navn", "Rolle", "Alder"],
        column_config={
            "id": None,
            "I skiftkø": st.column_config.CheckboxColumn(help="Fjern haken for de som ikke skal trekkes til skift"),
        },
    )
    if st.button("💾 Lagre", type="primary"):
        db.upsert_user_meta([
            {
                "user_id": r["id"],
                "excluded": int(not r["I skiftkø"]),
                "note": r["Notat"] or None,
            }
            for r in edited.to_dict("records")
        ])
        bump("users_ver")
        st.rerun()
