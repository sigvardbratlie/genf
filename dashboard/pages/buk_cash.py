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


t_timer, t_members, t_incomplete, t_jobs = st.tabs(["Timer", "Medlemmer", "Ufullstendige profiler", "Jobber"])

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
        