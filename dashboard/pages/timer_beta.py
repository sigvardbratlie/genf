"""Timer (Beta): samme data, sammenslåing og nedlasting som «Timer», med bedre oversikt, avvik og kontroll.

Datagrunnlaget (build_combined → filter_df_by_dates → filtre → apply_grouping) og nedlastingene er bevisst
identiske med pages/timer.py, fordi lønn betales ut fra dem. Alt annet her er presentasjon og kontroll.
"""
import calendar
import logging
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from components import DownloadComponent, SidebarComponent, get_bigquery_module, get_supabase_api
from components.job_log_control import render_job_log_control
from dashboard import change_dates_dialog, init

logger = logging.getLogger(__name__)

init()
if "rates" not in st.session_state or st.session_state.rates is None:
    st.session_state.rates = get_bigquery_module().load_rates().to_dict(orient="records")

SidebarComponent().sidebar_setup(disable_seasonpicker=True, disable_rolepicker=True)
st.title("Timer og lønn (Beta)")
st.caption("Samme data, sammenslåing og nedlasting som «Timer». Rollevalget i sidepanelet brukes ikke her, "
           "akkurat som på «Timer». Gi gjerne beskjed om noe ser annerledes ut enn der.")

api = get_supabase_api()
d0, d1 = (date.fromisoformat(x) if isinstance(x, str) else x for x in st.session_state.dates)
season = st.session_state.get("season", None)
rates = st.session_state.get("rates", [])

# ───────────── data (identisk med Timer) ─────────────
df_raw = api.build_combined(from_date=d0, to_date=d1, season=season, rates=rates)
st.session_state.show_date_dialog = df_raw.empty
if df_raw.empty:
    change_dates_dialog("Ingen timeregistreringer i valgt periode. Velg en annen periode.")
    st.stop()

df_raw["gruppe"] = df_raw["work_type"].apply(lambda wt: api.mk_gruppe(wt))
df_raw["prosjekt"] = df_raw["work_type"].apply(lambda wt: api.mk_prosjekt(wt))
df = api.filter_df_by_dates(df_raw.copy())

# ───────────── filtre ─────────────
with st.container(border=True):
    f = st.columns([3, 2, 2, 2])
    name = f[0].multiselect("Navn", options=sorted(df["worker_name"].dropna().unique().tolist()), default=[],
                            placeholder="Alle")
    gruppe_sel = f[1].multiselect("Gruppe", options=sorted(df["gruppe"].dropna().unique().tolist()), default=[],
                                  placeholder="Alle")
    prosjekt_sel = f[2].multiselect("Arbeidstype", options=sorted(df["prosjekt"].dropna().unique().tolist()), default=[],
                                    placeholder="Alle")
    every_sample = f[3].toggle("Skru av sammenslåing", value=False, key="tb_every_sample",
                               help="Av: én rad per person (summert). På: én rad per registrering.")

gruppe = gruppe_sel or df["gruppe"].unique().tolist()
prosjekt = prosjekt_sel or df["prosjekt"].unique().tolist()
df = df.loc[(df["gruppe"].isin(gruppe)) & (df["prosjekt"].isin(prosjekt)), :]
if name:
    df = df[df["worker_name"].isin(name)]


def _filtered_previous_period() -> pd.DataFrame:
    """Like lang periode rett før valgt periode, med samme filtre."""
    p1 = d0 - timedelta(days=1)
    p0 = p1 - (d1 - d0)
    prev = api.build_combined(from_date=p0, to_date=p1, season=season, rates=rates)
    if prev.empty:
        return prev
    prev["gruppe"] = prev["work_type"].apply(lambda wt: api.mk_gruppe(wt))
    prev["prosjekt"] = prev["work_type"].apply(lambda wt: api.mk_prosjekt(wt))
    if gruppe_sel:
        prev = prev.loc[prev["gruppe"].isin(gruppe_sel)]
    if prosjekt_sel:
        prev = prev.loc[prev["prosjekt"].isin(prosjekt_sel)]
    if name:
        prev = prev[prev["worker_name"].isin(name)]
    return prev


tab_pay, tab_dev, tab_trend, tab_ctrl = st.tabs(["💰 Timer og lønn", "⚠️ Avvik", "📊 Per dag og prosjekt", "🔎 Kontroll"])

# ───────────── timer og lønn ─────────────
with tab_pay:
    first = df["date_completed"].min()
    last = df["date_completed"].max()
    st.caption(f"Periode {d0:%d.%m.%Y} – {d1:%d.%m.%Y} · første registrering "
               f"{first:%d.%m.%Y} · siste registrering {last:%d.%m.%Y}" if not df.empty else
               f"Periode {d0:%d.%m.%Y} – {d1:%d.%m.%Y} · ingen registreringer med valgte filtre")
    try:
        prev = _filtered_previous_period()
    except Exception:
        logger.warning("Kunne ikke hente forrige periode", exc_info=True)
        prev = pd.DataFrame(columns=df.columns)

    def _delta(now, before, fmt):
        return None if prev.empty else fmt(now - before)

    k = st.columns(4)
    k[0].metric("Timer", f"{df['hours_worked'].sum():,.1f}".replace(",", " "),
                _delta(df["hours_worked"].sum(), prev["hours_worked"].sum() if not prev.empty else 0,
                       lambda v: f"{v:+,.1f}".replace(",", " ")),
                help="Endring mot like lang periode rett før.")
    k[1].metric("Kostnad", f"{df['cost'].sum():,.0f} kr".replace(",", " "),
                _delta(df["cost"].sum(), prev["cost"].sum() if not prev.empty else 0,
                       lambda v: f"{v:+,.0f} kr".replace(",", " ")),
                help="Endring mot like lang periode rett før.")
    k[2].metric("Personer", df["worker_name"].nunique(),
                _delta(df["worker_name"].nunique(), prev["worker_name"].nunique() if not prev.empty else 0,
                       lambda v: f"{v:+d}"))
    k[3].metric("Registreringer", len(df),
                _delta(len(df), len(prev), lambda v: f"{v:+d}"))

    # Samme tabell og samme nedlasting som «Timer»
    dfg = api.apply_grouping(df, every_sample=every_sample)
    st.dataframe(
        dfg, width="stretch", height=600, hide_index=True,
        column_config={
            "worker_name": "Navn", "email": "E-post", "bank_account_number": "Kontonummer", "role": "Rolle",
            "prosjekt": "Arbeidstype", "gruppe": "Gruppe", "work_type": "work_type", "comments": "Kommentar",
            "cost": st.column_config.NumberColumn("Kostnad", format="%.0f kr"),
            "hours_worked": st.column_config.NumberColumn("Timer", format="%.1f"),
            "units_completed": st.column_config.NumberColumn("Enheter", format="%.0f"),
            "date_completed": st.column_config.DatetimeColumn("Dato", format="DD.MM.YYYY"),
        },
    )
    st.caption(f"{len(dfg)} rader · " + ("én rad per registrering" if every_sample else "én rad per person"))
    cols = st.columns(2)
    with cols[0]:
        DownloadComponent().render_csv_download(dfg, filename=f"timer_og_lønn_{d0}_til_{d1}.csv",)
    with cols[1]:
        DownloadComponent().render_xlsx_download(dfg, filename=f"timer_og_lønn_{d0}_til_{d1}.xlsx", )

# ───────────── avvik ─────────────
WEEKDAYS_NO = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]
with tab_dev:
    st.caption("Registreringer der noen har ført mer enn de andre på samme arbeidstype samme dag. "
               "Sammenlignes med medianen i gruppen (samme dato og arbeidstype).")
    c = st.columns([2, 2, 3])
    threshold = c[0].slider("Flagg når over median med", 10, 200, 50, 10, format="%d%%", key="dev_thr") / 100
    min_n = c[1].number_input("Minst antall i gruppen", 2, 20, 2, key="dev_min_n")
    all_types = sorted(df["work_type"].dropna().unique().tolist())
    excluded = c[2].multiselect("Ta ikke med arbeidstype", all_types,
                                default=[t for t in ["annet_jobbhvit"] if t in all_types], key="dev_excl")

    d = df.loc[~df["work_type"].isin(excluded)].copy()
    d["dato"] = d["date_completed"].dt.date
    grp = d.groupby(["dato", "work_type"])["hours_worked"]
    d["median"] = grp.transform("median")
    d["antall_i_gruppen"] = grp.transform("size")
    d["over_median"] = d["hours_worked"] - d["median"]
    d["avvik"] = (d["hours_worked"] / d["median"] - 1).where(d["median"] > 0)
    flagged = d.loc[(d["antall_i_gruppen"] >= min_n) & (d["hours_worked"] > d["median"] * (1 + threshold))].copy()
    flagged["ukedag"] = pd.to_datetime(flagged["dato"]).dt.dayofweek.map(dict(enumerate(WEEKDAYS_NO)))

    m = st.columns(4)
    m[0].metric("Avvik", len(flagged))
    m[1].metric("Grupper med avvik", flagged[["dato", "work_type"]].drop_duplicates().shape[0])
    m[2].metric("Personer", flagged["worker_name"].nunique())
    m[3].metric("Timer over median", f"{flagged['over_median'].sum():,.1f}".replace(",", " "))

    if flagged.empty:
        st.success("Ingen avvik med valgte innstillinger.")
    else:
        flagged = flagged.sort_values(["over_median"], ascending=False)
        st.dataframe(
            flagged[["dato", "ukedag", "work_type", "worker_name", "hours_worked", "median", "over_median",
                     "avvik", "antall_i_gruppen", "comments"]],
            hide_index=True, width="stretch",
            column_config={
                "dato": st.column_config.DateColumn("Dato", format="DD.MM.YYYY"), "ukedag": "Ukedag",
                "work_type": "Arbeidstype", "worker_name": "Navn",
                "hours_worked": st.column_config.NumberColumn("Timer", format="%.1f"),
                "median": st.column_config.NumberColumn("Median i gruppen", format="%.1f"),
                "over_median": st.column_config.NumberColumn("Over median (t)", format="%+.1f"),
                "avvik": st.column_config.NumberColumn("Avvik", format="percent"),
                "antall_i_gruppen": st.column_config.NumberColumn("Antall i gruppen"),
                "comments": "Kommentar",
            },
        )
        groups = flagged[["dato", "work_type"]].drop_duplicates().itertuples(index=False)
        options = [(g.dato, g.work_type) for g in groups]
        pick = st.selectbox("Se hele gruppen", options, key="dev_group",
                            format_func=lambda o: f"{o[0]:%d.%m.%Y} · {o[1]}")
        if pick:
            g = d.loc[(d["dato"] == pick[0]) & (d["work_type"] == pick[1])].sort_values("hours_worked", ascending=False)
            g["flagget"] = g.index.isin(flagged.index)
            st.dataframe(g[["worker_name", "role", "hours_worked", "over_median", "flagget", "comments"]],
                         hide_index=True, width="stretch",
                         column_config={"worker_name": "Navn", "role": "Rolle",
                                        "hours_worked": st.column_config.NumberColumn("Timer", format="%.1f"),
                                        "over_median": st.column_config.NumberColumn("Mot median (t)", format="%+.1f"),
                                        "flagget": st.column_config.CheckboxColumn("Avvik"), "comments": "Kommentar"})
        with st.expander("Hvem flagges oftest"):
            who = (flagged.groupby("worker_name")
                          .agg(avvik=("hours_worked", "size"), timer_over_median=("over_median", "sum"))
                          .sort_values("avvik", ascending=False).reset_index())
            st.dataframe(who, hide_index=True, width="stretch",
                         column_config={"worker_name": "Navn", "avvik": "Antall avvik",
                                        "timer_over_median": st.column_config.NumberColumn("Timer over median", format="%.1f")})

    with st.expander("Regel for maks timer (GEN-F)"):
        st.caption("GEN-F skal normalt ikke føre mer enn 2,5 timer på hverdager og 4,5 timer i helgen.")
        r = df.loc[df["role"] == "genf"].copy()
        weekend = r["date_completed"].dt.dayofweek >= 5
        r["grense"] = weekend.map({True: 4.5, False: 2.5})
        over = r.loc[r["hours_worked"] > r["grense"]].copy()
        over["ukedag"] = over["date_completed"].dt.dayofweek.map(dict(enumerate(WEEKDAYS_NO)))
        if over.empty:
            st.success("Ingen over grensen.")
        else:
            st.dataframe(over.sort_values("date_completed")[["date_completed", "ukedag", "worker_name", "work_type",
                                                              "hours_worked", "grense", "comments"]],
                         hide_index=True, width="stretch",
                         column_config={"date_completed": st.column_config.DatetimeColumn("Dato", format="DD.MM.YYYY"),
                                        "ukedag": "Ukedag", "worker_name": "Navn", "work_type": "Arbeidstype",
                                        "hours_worked": st.column_config.NumberColumn("Timer", format="%.1f"),
                                        "grense": st.column_config.NumberColumn("Grense", format="%.1f"),
                                        "comments": "Kommentar"})

# ───────────── per dag og prosjekt ─────────────
with tab_trend:
    metric = st.segmented_control("Vis", ["hours_worked", "cost"], default="hours_worked", key="trend_metric",
                                  format_func={"hours_worked": "Timer", "cost": "Kostnad"}.get) or "hours_worked"
    label = {"hours_worked": "Timer", "cost": "Kostnad (kr)"}[metric]
    daily = (df.assign(dato=df["date_completed"].dt.date)
               .groupby(["dato", "gruppe"])[metric].sum().reset_index())
    fig = px.bar(daily, x="dato", y=metric, color="gruppe", labels={"dato": "", metric: label, "gruppe": "Gruppe"})
    fig.update_layout(legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None},
                      margin={"t": 50}, bargap=0.15)
    st.plotly_chart(fig, width="stretch", key="timer_beta_daily")
    per_proj = (df.groupby(["gruppe", "prosjekt"])
                  .agg(timer=("hours_worked", "sum"), kostnad=("cost", "sum"),
                       personer=("worker_name", "nunique"), registreringer=("hours_worked", "size"))
                  .reset_index().sort_values("kostnad", ascending=False))
    st.dataframe(per_proj, hide_index=True, width="stretch",
                 column_config={"gruppe": "Gruppe", "prosjekt": "Arbeidstype",
                                "timer": st.column_config.NumberColumn("Timer", format="%.1f"),
                                "kostnad": st.column_config.NumberColumn("Kostnad", format="%.0f kr"),
                                "personer": "Personer", "registreringer": "Registreringer"})

# ───────────── kontroll ─────────────
with tab_ctrl:
    try:
        render_job_log_control(api, get_bigquery_module(), d0, d1)
    except Exception as e:
        logger.error("Kontroll feilet", exc_info=True)
        st.error(f"Kontrollen kunne ikke kjøres: {e}")
