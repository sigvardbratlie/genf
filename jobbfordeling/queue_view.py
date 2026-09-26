"""Fane 3: skiftkøen – hvem står først for neste skift."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from allocator import ROLES
from data import queue_state
from db import Database
from ui import bump, fmt_date, gender_label, role_label


def render(db: Database, members: pd.DataFrame) -> None:
    st.caption(
        "Køen teller skift i **låste** planer. Færrest skift trekkes først; ved likt antall går de som "
        "har ventet lengst foran, og resten stokkes tilfeldig. Ingen får nytt skift før alle i rollen "
        "har hatt ett. «Justering» flytter en person frem (negativ) eller bak (positiv) i køen."
    )
    queue = queue_state(db, members)

    tabs = st.tabs([f"{role_label(r)} ({int((queue['group'] == r).sum())})" for r in ROLES])
    edits = []
    for tab, role in zip(tabs, ROLES):
        with tab:
            q = queue[queue["group"] == role].reset_index(drop=True)
            if q.empty:
                st.info("Ingen i køen.")
                continue
            round_min = int(q["count"].min())
            q["status"] = q["count"].map(lambda c: "🟢 venter" if c == round_min else "✅ har hatt")
            display = pd.DataFrame({
                "id": q["id"],
                "Plass": range(1, len(q) + 1),
                "Navn": q["name"],
                "Kjønn": q["gender"].map(gender_label),
                "Status": q["status"],
                "Skift (låste)": q["shifts"],
                "Sist": q["last_date"].map(fmt_date),
                "Justering": q["base_count"],
                "Køtall": q["count"],
            })
            waiting = int((q["count"] == round_min).sum())
            st.caption(f"{waiting} av {len(q)} venter fortsatt på skift i denne runden.")
            edited = st.data_editor(
                display,
                key=f"queue_{role}_{st.session_state.get('queue_ver', 0)}",
                hide_index=True,
                width="stretch",
                disabled=[c for c in display.columns if c != "Justering"],
                column_config={"id": None, "Justering": st.column_config.NumberColumn(step=1)},
            )
            edits.append(edited)

    c1, c2, _ = st.columns([1, 1, 2])
    if c1.button("💾 Lagre justeringer", type="primary", width="stretch") and edits:
        edited = pd.concat(edits)
        db.set_queue_bases({r.id: int(r.Justering) for r in edited.itertuples() if pd.notna(r.Justering)})
        bump("queue_ver")
        st.rerun()
    with c2.popover("♻️ Nullstill kø", width="stretch"):
        st.write("Setter alle til samme utgangspunkt (køtall 0). Historikken i låste planer beholdes.")
        if st.button("Nullstill", type="primary"):
            db.set_queue_bases({r.id: -int(r.shifts) for r in queue.itertuples()})
            bump("queue_ver")
            st.rerun()
