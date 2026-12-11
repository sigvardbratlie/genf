import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta, date
from io import BytesIO
import logging

from dashboard import init, change_dates_dialog
from components import SidebarComponent, get_supabase_api, active_profiles, DownloadComponent, get_bigquery_module

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


init()
#ensure_max_date_range()
api = get_supabase_api()
bq_module = get_bigquery_module()
SidebarComponent().sidebar_setup(disable_datepicker=False, disable_custom_datepicker=False)   
st.title("Buk.cash API")


t_timer, t_beta, t_members, t_incomplete, t_jobs = st.tabs(
    ["Timer", "Timer (Beta)", "Medlemmer", "Ufullstendige profiler", "Jobber"])

#Timer
with t_timer:
    if "show_date_dialog" not in st.session_state:
        st.session_state.show_date_dialog = False
    st.info(f"Viser for periode {st.session_state.dates[0]} til {st.session_state.dates[1]}")
    # ==== DATA CLEANING =====
    df = api.fetch_job_logs(from_date=st.session_state.dates[0], to_date=st.session_state.dates[1])
    # Dialogen vises bare når perioden faktisk er tom (flagget ble tidligere aldri nullstilt
    # hvis datoene ble endret i sidepanelet, så dialogen dukket opp igjen ved hver rerun).
    st.session_state.show_date_dialog = df.empty
    if df.empty:
        change_dates_dialog("No registrations found for the selected period. Please select a different date range.")

    if not df.empty:
        st.markdown(f"First registation : {df['date_completed'].min()} - Last registration: {df['date_completed'].max()}")
        st.dataframe(df, width="stretch")
        
        
        cols  = st.columns(2)
        with cols[0]:
            DownloadComponent().render_csv_download(df, filename="buk_cash")
        with cols[1]:
            DownloadComponent().render_xlsx_download(df, filename="buk_cash")
        
#Timer (Beta)
@st.cache_data(ttl=300, show_spinner=False)
def _bq_job_logs(from_date: date, to_date: date) -> pd.DataFrame:
    """Speilet i BigQuery (raw.job_logs) for samme periode. date_completed er epoch-sekunder (UTC midnatt)."""
    q = f"""SELECT id, worker_id, hours_worked, units_completed, reviewed
            FROM `raw.job_logs`
            WHERE date_completed BETWEEN UNIX_SECONDS(TIMESTAMP('{from_date.isoformat()}'))
                                     AND UNIX_SECONDS(TIMESTAMP('{to_date.isoformat()}'))"""
    return bq_module.client.query(q).result().to_dataframe()


def _d(x) -> date:
    return date.fromisoformat(x) if isinstance(x, str) else x


with t_beta:
    st.caption("Beta: samme rådata som «Timer» (direkte fra Supabase), med kontroll av at alt er hentet, "
               "sammenligning mot BigQuery og oppsummering per person. «Timer» er uendret og er fortsatt fasiten.")
    b0, b1 = _d(st.session_state.dates[0]), _d(st.session_state.dates[1])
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
            bq = _bq_job_logs(b0, b1)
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
        status_pick = f[0].pills("Status", statuses, selection_mode="multi", default=[], key="beta_status")
        q = f[1].text_input("Søk etter navn", key="beta_search")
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

#Medlemmer
ROLE_LABELS_BC = {"genf": "GEN-F", "hjelpementor": "Hjelpementor", "mentor": "Mentor",
                  "u13": "Under 13", "unknown": "Ukjent alder"}
with t_members:
    m = active_profiles(pd.DataFrame(api.fetch_profiles()))
    m["date_of_birth"] = pd.to_datetime(m["date_of_birth"], errors="coerce", format="%Y-%m-%d")
    m["role"] = m["date_of_birth"].apply(lambda x: api.apply_current_role(x) if pd.notnull(x) else "unknown").fillna("unknown")
    m["birth_year"] = m["date_of_birth"].dt.year.astype("Int64")
    m["name"] = (m["first_name"].fillna("") + " " + m["last_name"].fillna("")).str.strip()

    st.caption("Aktive medlemmer i Buk.cash (deaktiverte og foreldre er utelatt). "
               "Rolle regnes ut fra fødselsdato for inneværende sesong.")

    # Nøkkeltall for alle aktive, før filtrering
    counts = m["role"].value_counts()
    k = st.columns(4)
    k[0].metric("Aktive medlemmer", len(m))
    k[1].metric("GEN-F", int(counts.get("genf", 0)))
    k[2].metric("Hjelpementorer", int(counts.get("hjelpementor", 0)))
    k[3].metric("Mentorer", int(counts.get("mentor", 0)))
    n_u13, n_unknown = int(counts.get("u13", 0)), int(counts.get("unknown", 0))
    if n_u13 or n_unknown:
        st.caption(f"I tillegg: {n_u13} under 13 år (kostnad settes til 0) og {n_unknown} med ukjent alder. "
                   "Se fanen «Ufullstendige profiler» for oppfølging.")

    st.divider()
    f = st.columns([2, 3, 3])
    q = f[0].text_input("Søk etter navn eller e-post", key="bc_member_search")
    role_pick = f[1].pills("Rolle", list(ROLE_LABELS_BC), format_func=ROLE_LABELS_BC.get,
                           selection_mode="multi", default=[], key="bc_member_roles")
    years = sorted(m["birth_year"].dropna().unique().tolist())
    year_pick = f[2].multiselect("Årskull", years, default=[], key="bc_member_years")

    view = m
    if q:
        view = view.loc[view["name"].str.contains(q, case=False, na=False)
                        | view["email"].astype(str).str.contains(q, case=False, na=False)]
    if role_pick:
        view = view.loc[view["role"].isin(role_pick)]
    if year_pick:
        view = view.loc[view["birth_year"].isin(year_pick)]

    cols = [c for c in ["name", "role", "date_of_birth", "email", "phone", "custom_id", "bank_account_number",
                        "created_at", "id"] if c in view]
    out = view.assign(role=view["role"].map(ROLE_LABELS_BC)).sort_values(["role", "last_name", "first_name"])[cols]
    out["created_at"] = pd.to_datetime(out["created_at"], errors="coerce", utc=True).dt.tz_convert("Europe/Oslo").dt.date
    st.markdown(f"**{len(out)}** av {len(m)} medlemmer vises")
    st.dataframe(
        out, width="stretch", hide_index=True,
        column_config={
            "name": "Navn", "role": "Rolle",
            "date_of_birth": st.column_config.DateColumn("Født", format="DD.MM.YYYY"),
            "email": "E-post", "phone": "Telefon", "custom_id": st.column_config.NumberColumn("Person-ID (BCC)", format="%d"),
            "bank_account_number": "Kontonummer",
            "created_at": st.column_config.DateColumn("Registrert", format="DD.MM.YYYY"),
            "id": "Buk.cash-ID",
        },
    )
    d = st.columns(2)
    with d[0]:
        DownloadComponent().render_csv_download(out, filename="medlemmer")
    with d[1]:
        DownloadComponent().render_xlsx_download(out, filename="medlemmer")

#Ufullstendige profiler
REQUIRED_FIELDS = {"date_of_birth": "Fødselsdato", "bank_account_number": "Kontonummer",
                   "email": "E-post", "phone": "Telefon"}
with t_incomplete:
    st.caption("Aktive medlemmer som mangler informasjon i Buk.cash-profilen. Uten fødselsdato får de rollen "
               "«ukjent» og kostnad 0 i statistikken. Uten kontonummer kan de ikke få utbetaling.")
    fields = {c: label for c, label in REQUIRED_FIELDS.items() if c in m}
    blank = pd.DataFrame({c: m[c].isna() | m[c].astype(str).str.strip().isin(["", "None", "nan", "NaT"])
                          for c in fields})
    inc = m.loc[blank.any(axis=1)].copy()
    inc["mangler"] = blank.loc[inc.index].apply(lambda r: ", ".join(fields[c] for c in fields if r[c]), axis=1)
    inc["antall_mangler"] = blank.loc[inc.index].sum(axis=1)

    k = st.columns(len(fields) + 1)
    k[0].metric("Ufullstendige profiler", len(inc), help=f"av {len(m)} aktive")
    for col, (c, label) in zip(k[1:], fields.items()):
        col.metric(f"Mangler {label.lower()}", int(blank[c].sum()))

    pick = st.pills("Vis de som mangler", list(fields), format_func=fields.get, selection_mode="multi",
                    default=[], key="bc_inc_fields")
    if pick:
        inc = inc.loc[blank.loc[inc.index, pick].any(axis=1)]
    inc = inc.assign(role=inc["role"].map(ROLE_LABELS_BC)).sort_values(["antall_mangler", "last_name"], ascending=[False, True])
    cols = [c for c in ["name", "mangler", "role", "email", "phone", "date_of_birth", "bank_account_number", "created_at"] if c in inc]
    inc["created_at"] = pd.to_datetime(inc["created_at"], errors="coerce", utc=True).dt.tz_convert("Europe/Oslo").dt.date
    st.markdown(f"**{len(inc)}** vises")
    st.dataframe(
        inc[cols], width="stretch", hide_index=True,
        column_config={
            "name": "Navn", "mangler": "Mangler", "role": "Rolle", "email": "E-post", "phone": "Telefon",
            "date_of_birth": st.column_config.DateColumn("Født", format="DD.MM.YYYY"),
            "bank_account_number": "Kontonummer",
            "created_at": st.column_config.DateColumn("Registrert", format="DD.MM.YYYY"),
        },
    )
    d = st.columns(2)
    with d[0]:
        DownloadComponent().render_csv_download(inc[cols], filename="ufullstendige_profiler")
    with d[1]:
        DownloadComponent().render_xlsx_download(inc[cols], filename="ufullstendige_profiler")

#Jobber
with t_jobs:
    st.markdown("## Jobber")
    data = api.fetch_work_requests(from_date = (date.today() - timedelta(days=30)),)
    #st.dataframe(data, width="stretch")
    for i in data:
        if (i.get("desired_start_date") or "") >= str(date.today()):
            if st.button(f"{i.get('desired_start_date')}: \
                         \t {i.get('title')} - {i.get('location')} - \
                         {i.get('estimated_hours')} timer", key=i['id']):
                with st.container(border=True,):
                    job_data = api.fetch_job_applications(work_request_id=i['id'])
                    df_r = pd.DataFrame(job_data).loc[:,["user_id","user_first_name", "user_last_name", "user_email"]]
                    df = pd.merge(df_r, m[["id", "date_of_birth", "role"]], left_on="user_id", right_on="id", how="left", suffixes=("", "_profile"))
                    df["role"] = df["role"].fillna("unknown")
                    df.drop(columns=["id"], inplace=True, errors='ignore')
                    st.dataframe(df, width="stretch")
                    cols  = st.columns(3)
                    with cols[0]:
                        DownloadComponent().render_csv_download(df, filename="work_requests")
                    
                    with cols[1]:
                        DownloadComponent().render_xlsx_download(df, filename="work_requests")
                    with cols[2]:
                        DownloadComponent().render_bigquery_update(df, bq_module=bq_module, target_table="raw.work_requests", write_type="replace")
        