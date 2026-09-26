"""Fane 4: lokal info per bruker som ikke finnes i buk.cash (kjønn, skiftkø)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from allocator import ROLES
from db import Database
from ui import GENDER_LABELS, bump, role_label

_GENDER_FROM_LABEL = {v: k for k, v in GENDER_LABELS.items()}


def render(db: Database, members: pd.DataFrame) -> None:
    st.caption("Brukere hentes fra buk.cash. Kjønn og skiftkø lagres lokalt i denne appen.")

    c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
    roles = c1.pills(
        "Rolle", [*ROLES, "u13", "unknown"], default=list(ROLES), selection_mode="multi", format_func=role_label
    )
    only_missing = c2.toggle("Vis kun de som mangler kjønn")

    df = members[members["group"].isin(roles or [])]
    if only_missing:
        df = df[df["gender"].isna()]

    display = pd.DataFrame({
        "id": df["id"],
        "Navn": df["name"],
        "Rolle": df["group"].map(role_label),
        "Alder": df["age"],
        "Kjønn": df["gender"].map(GENDER_LABELS),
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
            "Kjønn": st.column_config.SelectboxColumn(options=list(GENDER_LABELS.values())),
            "I skiftkø": st.column_config.CheckboxColumn(help="Fjern haken for de som ikke skal trekkes til skift"),
        },
    )
    if st.button("💾 Lagre", type="primary"):
        db.upsert_user_meta([
            {
                "user_id": r["id"],
                "gender": _GENDER_FROM_LABEL.get(r["Kjønn"]),
                "excluded": int(not r["I skiftkø"]),
                "note": r["Notat"] or None,
            }
            for r in edited.to_dict("records")
        ])
        bump("users_ver")
        st.rerun()
