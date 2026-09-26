"""Fane 1: fordel påmeldte på en lørdagsjobb til under-jobber."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from allocator import ROLES, allocate_saturday
from data import fetch_applications, fetch_upcoming_work_requests, to_people
from db import JOB_COLUMNS, Database, new_id
from ui import (
    NEEDS_COLUMNS, bump, clean_needs, composition_table, empty_table, fmt_date, gender_label, gender_split,
    role_label, to_slots, xlsx_download,
)

NOT_ASSIGNED = "— Ikke fordelt —"


def render(db: Database, members: pd.DataFrame) -> None:
    requests = fetch_upcoming_work_requests()
    if not requests:
        st.info("Fant ingen kommende jobber i buk.cash.")
        return

    by_id = {r["id"]: r for r in requests}
    today = date.today().isoformat()
    first_upcoming = next((i for i, r in enumerate(requests) if r["desired_start_date"] >= today), 0)
    wr_id = st.selectbox(
        "Velg jobb fra buk.cash",
        list(by_id),
        index=first_upcoming,
        format_func=lambda i: f"{fmt_date(by_id[i]['desired_start_date'])} – {by_id[i]['title']}",
    )
    wr = by_id[wr_id]

    apps = fetch_applications(wr_id)
    signed = members[members["id"].isin(apps["user_id"])]
    _render_signups(apps, signed)

    st.subheader("1. Definer jobber")
    jobs = _render_job_editor(db, wr_id, wr, signed)

    st.subheader("2. Fordeling")
    _render_assignments(db, wr_id, wr, signed, jobs)


def _render_signups(apps: pd.DataFrame, signed: pd.DataFrame) -> None:
    cols = st.columns([1, 2])
    cols[0].metric("Påmeldte", len(apps))
    cols[0].caption(gender_split(signed))
    cols[1].dataframe(composition_table(signed), width="stretch")

    outside = apps[~apps["user_id"].isin(signed["id"])]
    if not outside.empty:
        names = ", ".join((outside["user_first_name"] + " " + outside["user_last_name"].fillna("")).str.strip())
        st.warning(f"Påmeldt, men ikke aktivt medlem (forelder/deaktivert) – blir ikke fordelt: {names}")
    no_gender = signed[signed["gender"].isna()]
    if not no_gender.empty:
        st.warning(
            f"{len(no_gender)} påmeldte mangler kjønn (sett det under **Brukere**): "
            + ", ".join(no_gender["name"])
        )
    odd = signed[~signed["group"].isin(ROLES)]
    if not odd.empty:
        st.info(
            "Utenfor Gen-F/Hjelpementor/Mentor (blir kun fordelt via «overskudd»): "
            + ", ".join(f"{r.name} ({role_label(r.group)})" for r in odd.itertuples())
        )


def _render_job_editor(db: Database, wr_id: str, wr: dict, signed: pd.DataFrame) -> pd.DataFrame:
    ver_key = f"jobs_ver_{wr_id}"
    saved = db.get_sub_jobs(wr_id)

    previous = db.saturdays_with_jobs(exclude=wr_id)
    if not previous.empty:
        with st.expander("Kopier jobber fra en tidligere lørdag"):
            labels = {r.work_request_id: f"{fmt_date(r.date)} – {r.title}" for r in previous.itertuples()}
            src = st.selectbox("Kilde", list(labels), format_func=labels.get, key=f"copy_src_{wr_id}")
            if st.button("Kopier", key=f"copy_btn_{wr_id}"):
                copied = db.get_sub_jobs(src).assign(id=lambda d: [new_id() for _ in range(len(d))])
                db.save_sub_jobs(wr_id, wr["title"], wr["desired_start_date"], copied.to_dict("records"))
                bump(ver_key)
                st.rerun()

    edited = st.data_editor(
        saved if not saved.empty else empty_table(JOB_COLUMNS),
        key=f"jobs_{wr_id}_{st.session_state.get(ver_key, 0)}",
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={"id": None, "name": st.column_config.TextColumn("Jobb", required=True), **NEEDS_COLUMNS},
    )
    jobs = clean_needs(edited)
    jobs["id"] = [i if isinstance(i, str) and i else new_id() for i in jobs["id"]]

    planned = {role: int(jobs[f"n_{role}"].sum()) for role in ROLES}
    available = signed["group"].value_counts()
    st.caption(
        "Plasser / påmeldte: "
        + " · ".join(f"{role_label(r)} {planned[r]}/{int(available.get(r, 0))}" for r in ROLES)
        + f" · Totalt {sum(planned.values())}/{len(signed)}"
    )

    duplicates = jobs["name"][jobs["name"].duplicated()].unique()
    if len(duplicates):
        st.error(f"Jobbnavn må være unike: {', '.join(duplicates)}")

    c1, c2 = st.columns(2)
    allow_sub = c1.toggle(
        "Fyll tomme plasser med annen rolle", value=True, key=f"sub_{wr_id}",
        help="Mangler det f.eks. hjelpementorer, brukes mentorer (og motsatt).",
    )
    fill_rest = c2.toggle(
        "Fordel overskudd jevnt på jobbene", value=True, key=f"rest_{wr_id}",
        help="Påmeldte som ikke trengs for rollekravene legges der det er relativt færrest.",
    )

    has_assignment = bool(db.get_saturday_assignments(wr_id))
    b1, b2, _ = st.columns([1, 1, 2])
    if b1.button("💾 Lagre jobber", key=f"save_jobs_{wr_id}", disabled=len(duplicates) > 0, width="stretch"):
        db.save_sub_jobs(wr_id, wr["title"], wr["desired_start_date"], jobs.to_dict("records"))
        bump(ver_key)
        st.rerun()
    if b2.button(
        "🎲 Fordel på nytt" if has_assignment else "🎲 Fordel påmeldte",
        key=f"allocate_{wr_id}", type="primary", width="stretch",
        disabled=jobs.empty or signed.empty or len(duplicates) > 0,
        help="Overskriver nåværende fordeling" if has_assignment else None,
    ):
        db.save_sub_jobs(wr_id, wr["title"], wr["desired_start_date"], jobs.to_dict("records"))
        result = allocate_saturday(
            to_people(signed), to_slots(jobs), allow_substitutes=allow_sub, fill_remaining=fill_rest
        )
        mapping: dict[str, str | None] = {p.id: slot for slot, ps in result.assigned.items() for p in ps}
        mapping.update({p.id: None for p in result.unassigned})
        db.save_saturday_assignments(wr_id, mapping)
        bump(ver_key)
        bump(f"assign_ver_{wr_id}")
        st.rerun()
    return jobs


def _render_assignments(db: Database, wr_id: str, wr: dict, signed: pd.DataFrame, jobs_in_editor: pd.DataFrame) -> None:
    assignment = db.get_saturday_assignments(wr_id)
    if not assignment:
        st.info("Ingen fordeling ennå. Definer jobbene over og trykk **Fordel påmeldte**.")
        return

    jobs = db.get_sub_jobs(wr_id)
    if len(jobs_in_editor) != len(jobs) or set(jobs_in_editor["name"]) != set(jobs["name"]):
        st.caption("⚠️ Du har ulagrede endringer i jobbene over – fordelingen under bruker sist lagrede jobber.")
    name_by_id = dict(zip(jobs["id"], jobs["name"]))
    id_by_name = {v: k for k, v in name_by_id.items()}

    table = signed[["id", "name", "group", "gender", "phone"]].copy()
    table["job"] = table["id"].map(lambda u: name_by_id.get(assignment.get(u), NOT_ASSIGNED))

    new = table[~table["id"].isin(assignment)]
    if not new.empty:
        st.warning("Påmeldt etter fordelingen (står som ikke fordelt): " + ", ".join(new["name"]))
    left = [u for u in assignment if u not in set(signed["id"])]
    if left:
        st.caption(f"{len(left)} person(er) har meldt seg av siden fordelingen og er fjernet.")

    _render_overview(table, jobs)

    with st.expander("✏️ Flytt personer mellom jobber"):
        edited = st.data_editor(
            table.assign(role=table["group"].map(role_label), kjonn=table["gender"].map(gender_label))[
                ["id", "name", "role", "kjonn", "job"]
            ].sort_values(["job", "role", "name"]),
            key=f"assign_{wr_id}_{st.session_state.get(f'assign_ver_{wr_id}', 0)}",
            hide_index=True,
            width="stretch",
            disabled=["name", "role", "kjonn"],
            column_config={
                "id": None,
                "name": "Navn",
                "role": "Rolle",
                "kjonn": "Kjønn",
                "job": st.column_config.SelectboxColumn(
                    "Jobb", options=[NOT_ASSIGNED, *jobs["name"]], required=True
                ),
            },
        )
        if st.button("💾 Lagre endringer", key=f"save_assign_{wr_id}", type="primary"):
            db.save_saturday_assignments(
                wr_id, {r.id: id_by_name.get(r.job) for r in edited.itertuples()}
            )
            bump(f"assign_ver_{wr_id}")
            st.rerun()

    export = table.assign(
        Jobb=table["job"], Navn=table["name"], Rolle=table["group"].map(role_label),
        Kjønn=table["gender"].map(gender_label), Telefon=table["phone"],
    )[["Jobb", "Navn", "Rolle", "Kjønn", "Telefon"]].sort_values(["Jobb", "Rolle", "Navn"])
    with st.expander("📋 Tekst til chat / eksport"):
        st.code(_chat_text(wr, table, jobs), language=None)
        xlsx_download({"Fordeling": export}, f"fordeling_{wr['desired_start_date']}", key=f"xlsx_{wr_id}")


def _render_overview(table: pd.DataFrame, jobs: pd.DataFrame) -> None:
    cards = [(job, table[table["job"] == job["name"]]) for job in jobs.to_dict("records")]
    rest = table[table["job"] == NOT_ASSIGNED]
    if not rest.empty:
        cards.append(({"name": NOT_ASSIGNED}, rest))

    cols = st.columns(3)
    for i, (job, people) in enumerate(cards):
        with cols[i % 3].container(border=True):
            st.markdown(f"**{job['name']}** · {len(people)}")
            st.caption(gender_split(people) + (f" · krav: {job['gender_pref']}" if job.get("gender_pref", "likegyldig") != "likegyldig" else ""))
            for role in ROLES:
                need = job.get(f"n_{role}")
                have = int((people["group"] == role).sum())
                if need is not None and have < need:
                    st.error(f"Mangler {need - have} {role_label(role).lower()}")
            for p in people.sort_values(["group", "name"]).itertuples():
                st.markdown(f"- {p.name} <small>({role_label(p.group)}, {gender_label(p.gender)})</small>", unsafe_allow_html=True)


def _chat_text(wr: dict, table: pd.DataFrame, jobs: pd.DataFrame) -> str:
    lines = [f"{wr['title']} – {fmt_date(wr['desired_start_date'])}", ""]
    for name in [*jobs["name"], NOT_ASSIGNED]:
        people = table[table["job"] == name].sort_values("name")
        if people.empty:
            continue
        lines.append(f"*{name}* ({len(people)})")
        lines += [f"- {n}" for n in people["name"]]
        lines.append("")
    return "\n".join(lines).strip()
