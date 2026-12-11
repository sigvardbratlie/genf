"""Kontroll av timeregistreringer: fullstendighet, avvik mot BigQuery og oppsummering per person (beta)."""
from __future__ import annotations

import logging
from datetime import date

import pandas as pd
import streamlit as st

from components.other_components import DownloadComponent

logger = logging.getLogger(__name__)


@st.cache_data(ttl=300, show_spinner=False)
def _bq_job_logs(_bq_module, from_date: date, to_date: date) -> pd.DataFrame:
    """Speilet i BigQuery (raw.job_logs) for samme periode. date_completed er epoch-sekunder (UTC midnatt)."""
    q = f"""SELECT id, worker_id, hours_worked, units_completed, reviewed
            FROM `raw.job_logs`
            WHERE date_completed BETWEEN UNIX_SECONDS(TIMESTAMP('{from_date.isoformat()}'))
                                     AND UNIX_SECONDS(TIMESTAMP('{to_date.isoformat()}'))"""
    return _bq_module.client.query(q).result().to_dataframe()


def render_job_log_control(api, bq_module, b0: date, b1: date) -> None:
    st.caption("Beta: samme rådata fra Supabase som «Timer og lønn», med kontroll av at alt er hentet, "
               "sammenligning mot BigQuery og oppsummering per person. Fanen «Timer og lønn» er fortsatt fasiten for lønn.")
    logs = api.fetch_job_logs(from_date=b0, to_date=b1)
    if logs.empty:
        st.info(f"Ingen registreringer i Supabase for {b0:%d.%m.%Y}–{b1:%d.%m.%Y}.")
    else:
        logs = logs.copy()
        logs["dato"] = pd.to_datetime(logs["date_completed"], errors="coerce").dt.date
        logs["navn"] = (logs["worker_first_name"].fillna("") + " " + logs["worker_last_name"].fillna("")).str.strip()
        for c in ["hours_worked", "units_completed", "hourly_rate", "unit_rate"]:
            if c in logs:
                logs[c] = pd.to_numeric(logs[c], errors="coerce").fillna(0)
        logs["beløp"] = logs["hours_worked"] * logs.get("hourly_rate", 0) + logs["units_completed"] * logs.get("unit_rate", 0)

        # 1) Fullstendighet
        st.markdown("#### Kontroll")
        k = st.columns(4)
        k[0].metric("Registreringer", len(logs))
        k[1].metric("Timer", f"{logs['hours_worked'].sum():,.1f}".replace(",", " "))
        k[2].metric("Personer", logs["worker_id"].nunique())
        k[3].metric("Beregnet beløp", f"{logs['beløp'].sum():,.0f} kr".replace(",", " "),
                    help="Timer × timesats + enheter × enhetssats per rad. Kontrollsum, ikke lønnsgrunnlag.")
        outside = logs.loc[(logs["dato"] < b0) | (logs["dato"] > b1)]
        first, last = logs["dato"].min(), logs["dato"].max()
        st.markdown(f"- Hentet **alle sider** fra Supabase (paginert til tom side, ingen duplikate id-er).\n"
                    f"- Første/siste registrering: **{first:%d.%m.%Y}** / **{last:%d.%m.%Y}**.")
        if not outside.empty:
            st.warning(f"{len(outside)} rader har dato utenfor valgt periode – sjekk datofilteret i Supabase-funksjonen.")

        # 2) Mot BigQuery
        try:
            bq = _bq_job_logs(bq_module, b0, b1)
            sb_ids, bq_ids = set(logs["id"].astype(str)), set(bq["id"].astype(str))
            only_sb, only_bq = sb_ids - bq_ids, bq_ids - sb_ids
            both = logs.assign(id=logs["id"].astype(str)).merge(
                bq.assign(id=bq["id"].astype(str)), on="id", suffixes=("", "_bq"))
            diff_h = both.loc[(both["hours_worked"] - pd.to_numeric(both["hours_worked_bq"], errors="coerce").fillna(0)).abs() > 1e-6]
            if not (only_sb or only_bq or len(diff_h)):
                st.success(f"Supabase og BigQuery (raw.job_logs) er like for perioden: {len(sb_ids)} rader.")
            else:
                st.warning(f"Avvik mot BigQuery: {len(only_sb)} rader bare i Supabase (typisk nye siden siste synk), "
                           f"{len(only_bq)} bare i BigQuery (slettet i Buk.cash siden synk), "
                           f"{len(diff_h)} med ulike timer.")
                with st.expander("Vis avvik"):
                    show = ["id", "navn", "dato", "work_type", "hours_worked", "reviewed"]
                    if only_sb:
                        st.markdown("**Bare i Supabase**")
                        st.dataframe(logs.loc[logs["id"].astype(str).isin(only_sb), show], hide_index=True, width="stretch")
                    if only_bq:
                        st.markdown("**Bare i BigQuery**")
                        st.dataframe(bq.loc[bq["id"].astype(str).isin(only_bq)], hide_index=True, width="stretch")
                    if len(diff_h):
                        st.markdown("**Ulike timer**")
                        st.dataframe(diff_h[["id", "navn", "dato", "hours_worked", "hours_worked_bq"]], hide_index=True, width="stretch")
        except Exception as e:
            logger.warning("BigQuery-sammenligning feilet", exc_info=True)
            st.info(f"Kunne ikke sammenligne mot BigQuery: {e}")

        st.divider()
        # 3) Filtre og oppsummering
        f = st.columns([3, 3])
        statuses = sorted(logs["reviewed"].dropna().unique().tolist()) if "reviewed" in logs else []
        status_pick = f[0].pills("Status", statuses, selection_mode="multi", default=[], key="ctrl_status")
        q = f[1].text_input("Søk etter navn", key="ctrl_search")
        view = logs
        if status_pick:
            view = view.loc[view["reviewed"].isin(status_pick)]
        if q:
            view = view.loc[view["navn"].str.contains(q, case=False, na=False)]

        st.markdown("#### Per person")
        per = (view.groupby(["worker_id", "navn"])
                   .agg(timer=("hours_worked", "sum"), enheter=("units_completed", "sum"),
                        registreringer=("id", "count"), beløp=("beløp", "sum"),
                        første=("dato", "min"), siste=("dato", "max"))
                   .reset_index().sort_values("timer", ascending=False))
        if "reviewed" in view:
            st_counts = view.pivot_table(index="worker_id", columns="reviewed", values="id", aggfunc="count", fill_value=0)
            per = per.merge(st_counts, left_on="worker_id", right_index=True, how="left")
        st.dataframe(per.drop(columns="worker_id"), hide_index=True, width="stretch",
                     column_config={"navn": "Navn",
                                    "timer": st.column_config.NumberColumn("Timer", format="%.1f"),
                                    "beløp": st.column_config.NumberColumn("Beregnet beløp", format="%.0f kr"),
                                    "første": st.column_config.DateColumn("Første", format="DD.MM.YYYY"),
                                    "siste": st.column_config.DateColumn("Siste", format="DD.MM.YYYY")})
        with st.expander(f"Alle rader ({len(view)})"):
            st.dataframe(view, hide_index=True, width="stretch")
        st.caption("Last ned: per person (Excel) · alle rader (CSV / Excel)")
        d = st.columns(3)
        with d[0]:
            DownloadComponent().render_xlsx_download(per.drop(columns="worker_id"), filename="timer_per_person")
        with d[1]:
            DownloadComponent().render_csv_download(view, filename="timer_rader")
        with d[2]:
            DownloadComponent().render_xlsx_download(view, filename="timer_rader")
