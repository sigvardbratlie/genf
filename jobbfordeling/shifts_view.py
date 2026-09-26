"""Fane 2: skiftplan for noen uker, fordelt fra en rettferdig kø."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from allocator import GENDER_PREFS, ROLES, allocate_shifts
from data import queue_state, to_people
from db import SHIFT_COLUMNS, Database, new_id
from ui import (
    NEEDS_COLUMNS, WEEKDAYS, bump, clean_needs, empty_table, fmt_date, gender_label, gender_split,
    role_label, to_slots, xlsx_download,
)


def render(db: Database, members: pd.DataFrame) -> None:
    plan_id = _select_plan(db)
    if plan_id is None:
        return
    plan = db.list_plans().set_index("id").loc[plan_id]
    locked = bool(plan["locked"])
    if locked:
        st.info("🔒 Planen er låst og teller i køen. Lås opp for å endre.")

    st.subheader("1. Skift")
    shifts = _render_shift_editor(db, plan_id, locked)

    st.subheader("2. Fordel")
    _render_allocate(db, plan_id, members, shifts, locked)

    st.subheader("3. Resultat")
    _render_result(db, plan_id, plan, members, locked)


def _select_plan(db: Database) -> str | None:
    plans = db.list_plans()
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    with c2.popover("➕ Ny skiftplan", width="stretch"):
        name = st.text_input("Navn", value=f"Skift fra {date.today():%d.%m}")
        if st.button("Opprett", type="primary", disabled=not name.strip()):
            st.session_state["plan_select"] = db.create_plan(name.strip())
            st.rerun()
    if plans.empty:
        c1.info("Ingen skiftplaner ennå – opprett en for å komme i gang.")
        return None

    labels = {
        r.id: f"{'🔒 ' if r.locked else ''}{r.name}"
        + (f"  ({fmt_date(r.first_date)} – {fmt_date(r.last_date)})" if r.first_date else "")
        for r in plans.itertuples()
    }
    if st.session_state.get("plan_select") not in labels:
        st.session_state["plan_select"] = plans["id"].iloc[0]
    return c1.selectbox("Skiftplan", list(labels), format_func=labels.get, key="plan_select")


def _render_shift_editor(db: Database, plan_id: str, locked: bool) -> pd.DataFrame:
    ver_key = f"shifts_ver_{plan_id}"
    saved = db.get_shifts(plan_id)
    if saved.empty:
        saved = empty_table(SHIFT_COLUMNS)
    saved["date"] = pd.to_datetime(saved["date"]).dt.date

    edited = st.data_editor(
        saved,
        key=f"shifts_{plan_id}_{st.session_state.get(ver_key, 0)}",
        num_rows="fixed" if locked else "dynamic",
        disabled=locked,
        hide_index=True,
        width="stretch",
        column_config={
            "id": None,
            "date": st.column_config.DateColumn("Dato", format="ddd DD.MM.YYYY", required=True),
            "name": st.column_config.TextColumn("Skift", required=True),
            "time": st.column_config.TextColumn("Tid", help="F.eks. 17–21"),
            **NEEDS_COLUMNS,
        },
    )
    shifts = clean_needs(edited)
    shifts = shifts[shifts["date"].notna()].copy()
    shifts["date"] = pd.to_datetime(shifts["date"]).dt.date.astype(str)
    shifts["time"] = shifts["time"].fillna("").astype(str)
    shifts["id"] = [i if isinstance(i, str) and i else new_id() for i in shifts["id"]]

    if locked:
        return shifts

    with st.expander("⚡ Generer skift for flere uker"):
        c = st.columns(3)
        start = c[0].date_input("Fra dato", value=date.today(), format="DD.MM.YYYY")
        weeks = c[1].number_input("Antall uker", 1, 8, 4)
        days = c[2].multiselect("Ukedager", range(7), default=[start.weekday()], format_func=lambda d: WEEKDAYS[d])
        c = st.columns(6)
        name = c[0].text_input("Skift", value="Skift")
        time = c[1].text_input("Tid", value="")
        n_genf = c[2].number_input("Gen-F", 0, 50, 2)
        n_hm = c[3].number_input("Hjelpementor", 0, 50, 1)
        n_mentor = c[4].number_input("Mentor", 0, 50, 1)
        pref = c[5].selectbox("Kjønn", GENDER_PREFS)
        if st.button("Legg til skift", disabled=not days):
            new = [
                {"id": new_id(), "date": d.isoformat(), "name": name, "time": time, "n_genf": n_genf,
                 "n_hjelpementor": n_hm, "n_mentor": n_mentor, "gender_pref": pref}
                for d in (start + timedelta(days=i) for i in range(weeks * 7))
                if d.weekday() in days
            ]
            db.save_shifts(plan_id, shifts.to_dict("records") + new)
            bump(ver_key)
            st.rerun()

    if st.button("💾 Lagre skift", key=f"save_shifts_{plan_id}"):
        db.save_shifts(plan_id, shifts.to_dict("records"))
        bump(ver_key)
        st.rerun()
    return shifts


def _render_allocate(db: Database, plan_id: str, members: pd.DataFrame, shifts: pd.DataFrame, locked: bool) -> None:
    queue = queue_state(db, members)
    saved_unavailable = db.get_unavailable(plan_id)
    names = dict(zip(queue["id"], queue["name"] + " (" + queue["group"].map(role_label) + ")"))
    unavailable = st.multiselect(
        "Ikke tilgjengelig i denne perioden",
        list(names), default=[u for u in saved_unavailable if u in names], format_func=names.get,
        disabled=locked, key=f"unavail_{plan_id}",
    )
    if set(unavailable) != set(saved_unavailable) and not locked:
        db.set_unavailable(plan_id, unavailable)

    pool = queue[~queue["id"].isin(unavailable)]
    needed = {role: int(shifts[f"n_{role}"].sum()) for role in ROLES}
    have = pool["group"].value_counts()
    st.caption(
        "Plasser / tilgjengelige i køen: "
        + " · ".join(f"{role_label(r)} {needed[r]}/{int(have.get(r, 0))}" for r in ROLES)
        + ". Flere plasser enn personer betyr at noen får mer enn ett skift."
    )

    has_result = not db.get_shift_assignments(plan_id).empty
    if st.button(
        "🎲 Fordel på nytt" if has_result else "🎲 Fordel skift", type="primary",
        disabled=locked or shifts.empty, key=f"allocate_shifts_{plan_id}",
        help="Overskriver nåværende fordeling i denne planen" if has_result else None,
    ):
        db.save_shifts(plan_id, shifts.to_dict("records"))
        result = allocate_shifts(
            to_people(pool), to_slots(shifts),
            {r.id: (int(r.count), r.last_date) for r in pool.itertuples()},
        )
        db.save_shift_assignments(plan_id, [(s, p.id) for s, ps in result.assigned.items() for p in ps])
        bump(f"shifts_ver_{plan_id}")
        bump(f"shift_assign_ver_{plan_id}")
        st.rerun()


def _render_result(db: Database, plan_id: str, plan: pd.Series, members: pd.DataFrame, locked: bool) -> None:
    shifts = db.get_shifts(plan_id)
    assignments = db.get_shift_assignments(plan_id)
    if assignments.empty:
        st.info("Ingen fordeling ennå.")
        _render_plan_actions(db, plan_id, locked)
        return

    shifts["label"] = [
        f"{fmt_date(r.date)} {r.time or ''} – {r.name}".replace("  ", " ") for r in shifts.itertuples()
    ]
    shifts.loc[shifts["label"].duplicated(keep=False), "label"] += " #" + shifts["id"].str[:4]
    table = (
        assignments.merge(members, left_on="user_id", right_on="id", how="left")
        .merge(shifts.rename(columns={"id": "shift_id", "name": "shift_name"}), on="shift_id")
        .sort_values(["date", "time", "shift_name", "group", "name"])
    )
    table["name"] = table["name"].fillna("(ukjent bruker)")

    for day, day_shifts in shifts.groupby("date", sort=True):
        st.markdown(f"**{fmt_date(day)}**")
        cols = st.columns(max(3, len(day_shifts)))
        for col, shift in zip(cols, day_shifts.itertuples()):
            people = table[table["shift_id"] == shift.id]
            with col.container(border=True):
                st.markdown(f"**{shift.name}** {shift.time or ''}")
                st.caption(gender_split(people) + (f" · krav: {shift.gender_pref}" if shift.gender_pref != "likegyldig" else ""))
                for role in ROLES:
                    missing = getattr(shift, f"n_{role}") - int((people["group"] == role).sum())
                    if missing > 0:
                        st.error(f"Mangler {missing} {role_label(role).lower()}")
                for p in people.itertuples():
                    st.markdown(f"- {p.name} <small>({role_label(p.group)})</small>", unsafe_allow_html=True)

    _render_manual_edit(db, plan_id, shifts, table, members, locked)

    export = table.assign(
        Dato=table["date"], Tid=table["time"], Skift=table["shift_name"], Navn=table["name"],
        Rolle=table["group"].map(role_label), Kjønn=table["gender"].map(gender_label), Telefon=table["phone"],
    )[["Dato", "Tid", "Skift", "Navn", "Rolle", "Kjønn", "Telefon"]]
    with st.expander("📋 Tekst til chat / eksport"):
        lines = [plan["name"], ""]
        for label, group in table.groupby("label", sort=False):
            lines += [f"*{label}*", *[f"- {n}" for n in group["name"]], ""]
        st.code("\n".join(lines).strip(), language=None)
        xlsx_download({"Skiftplan": export}, f"skiftplan_{plan['name']}", key=f"xlsx_plan_{plan_id}")

    _render_plan_actions(db, plan_id, locked)


def _render_manual_edit(db, plan_id, shifts, table, members, locked) -> None:
    pool = members[members["group"].isin(ROLES)]
    person_labels = pool["name"] + " (" + pool["group"].map(role_label) + ")"
    person_labels[person_labels.duplicated(keep=False)] += " #" + pool["id"].str[:4]
    label_by_id = dict(zip(pool["id"], person_labels))
    id_by_label = {v: k for k, v in label_by_id.items()}
    shift_by_label = dict(zip(shifts["label"], shifts["id"]))

    with st.expander("✏️ Endre fordeling manuelt"):
        edited = st.data_editor(
            pd.DataFrame({"Skift": table["label"], "Person": table["user_id"].map(label_by_id)}),
            key=f"shift_assign_{plan_id}_{st.session_state.get(f'shift_assign_ver_{plan_id}', 0)}",
            num_rows="fixed" if locked else "dynamic",
            disabled=locked,
            hide_index=True,
            width="stretch",
            column_config={
                "Skift": st.column_config.SelectboxColumn(options=list(shifts["label"]), required=True),
                "Person": st.column_config.SelectboxColumn(options=sorted(id_by_label), required=True),
            },
        )
        if not locked and st.button("💾 Lagre endringer", key=f"save_shift_assign_{plan_id}", type="primary"):
            pairs = [
                (shift_by_label[r.Skift], id_by_label[r.Person])
                for r in edited.dropna().itertuples()
                if r.Skift in shift_by_label and r.Person in id_by_label
            ]
            db.save_shift_assignments(plan_id, pairs)
            bump(f"shift_assign_ver_{plan_id}")
            st.rerun()


def _render_plan_actions(db: Database, plan_id: str, locked: bool) -> None:
    st.divider()
    c1, c2, _ = st.columns([1, 1, 2])
    if locked:
        if c1.button("🔓 Lås opp", width="stretch", help="Skiftene i planen teller da ikke lenger i køen"):
            db.set_plan_locked(plan_id, False)
            st.rerun()
    elif c1.button(
        "🔒 Lås og oppdater kø", type="primary", width="stretch",
        help="Når planen er låst teller skiftene i køen, så de som fikk skift nå havner bakerst.",
    ):
        db.set_plan_locked(plan_id, True)
        st.rerun()
    with c2.popover("🗑️ Slett plan", width="stretch"):
        st.write("Sletter planen og alle skift i den. Låste skift fjernes også fra køen.")
        if st.button("Slett for godt", type="primary"):
            db.delete_plan(plan_id)
            st.session_state.pop("plan_select", None)
            st.rerun()
