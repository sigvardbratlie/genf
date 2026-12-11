from pathlib import Path
import os
import logging
import streamlit as st
import pandas as pd
import numpy as np
logger = logging.getLogger(__name__)

#st.info(Path(".").resolve().name)
def set_cwd():
    if Path(".").resolve().name != "dashboard":
        logger.warning(f'Unexpected working directory: {Path(".").resolve()}. Expected to be in "dashboard" directory.')
        try:
            os.chdir("./dashboard")
        except Exception as e:
            logger.error(f"Failed to change directory to 'dashboard': {e}")
            st.error("Feil ved oppstart: Kunne ikke sette arbeidskatalog til 'dashboard'. Vennligst start applikasjonen fra riktig katalog.")
            st.stop()
set_cwd()

import plotly.graph_objects as go

from dashboard.utilities import init, current_season, render_sync_status
from components import SidebarComponent
from components.reviews import ROLE_LABELS, SeasonalReviewComponent, load_review_data

init()
SidebarComponent().sidebar_setup()

# ───────────── topp ─────────────
st.title("GENF Dashboard")
st.markdown("Timer, opptjening og aktivitet for GEN-F, hjelpementorer og mentorer – "
            "hentet fra Buk.cash og historikk fra det gamle systemet.")
render_sync_status()


# ───────────── sesongen så langt ─────────────
def season_snapshot():
    df = load_review_data()
    season = current_season()
    seasons = sorted(df["season"].unique())
    prev = seasons[seasons.index(season) - 1] if season in seasons and seasons.index(season) > 0 else None
    cur = df.loc[df["season"] == season]
    cutoff = cur["season_day"].max() if not cur.empty else 0
    before = df.loc[(df["season"] == prev) & (df["season_day"] <= cutoff)] if prev else df.iloc[0:0]

    st.subheader(f"Sesong {season} så langt")
    if cur.empty:
        st.info("Ingen registreringer i sesongen ennå.")
        return
    SeasonalReviewComponent.render_kpis(cur, before, prev, partial=True)

    left, right = st.columns([3, 2])
    with left:
        # Kumulativ opptjening, denne mot forrige sesong
        fig = go.Figure()
        for s_, d_, width, name in [(prev, df.loc[df["season"] == prev], 1.5, prev), (season, cur, 3.5, season)]:
            if s_ is None or d_.empty:
                continue
            c = d_.groupby("season_day")["cost"].sum().cumsum()
            fig.add_trace(go.Scatter(x=c.index, y=c.values, name=name, mode="lines", line={"width": width},
                                     hovertemplate=f"{name}: %{{y:,.0f}} kr<extra></extra>"))
        month_starts = [0, 31, 61, 92, 122, 153, 184, 212, 243, 273, 304, 334]
        fig.update_layout(height=280, margin={"t": 40, "b": 10, "l": 10, "r": 10}, hovermode="x unified",
                          title={"text": "Opptjent gjennom sesongen", "font": {"size": 14}},
                          xaxis={"tickvals": month_starts,
                                 "ticktext": ["aug", "sep", "okt", "nov", "des", "jan", "feb", "mar", "apr", "mai", "jun", "jul"]},
                          yaxis={"title": None}, legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 1, "xanchor": "right"})
        st.plotly_chart(fig, width="stretch", key="home_cumulative")
    with right:
        st.markdown("**Per rolle**")
        by = (cur.groupby("role").agg(personer=("person", "nunique"), timer=("hours_worked", "sum"), opptjent=("cost", "sum"))
                 .reindex([r for r in ROLE_LABELS if r in cur["role"].unique()]))
        by.index = by.index.map(ROLE_LABELS)
        st.dataframe(by, width="stretch",
                     column_config={"personer": "Personer",
                                    "timer": st.column_config.NumberColumn("Timer", format="%.0f"),
                                    "opptjent": st.column_config.NumberColumn("Opptjent", format="%.0f kr")})
        last = cur["date"].max()
        top = cur.groupby("prosjekt")["cost"].sum().sort_values(ascending=False)
        st.caption(f"Siste registrering {last:%d.%m.%Y} · største prosjekt: {top.index[0]} "
                   f"({top.iloc[0] / top.sum():.0%}).")


try:
    season_snapshot()
except Exception as e:
    logger.error("Kunne ikke laste sesongoversikt", exc_info=True)
    st.info(f"Kunne ikke laste sesongoversikten akkurat nå ({e}). Sidene under fungerer uavhengig av dette.")

# ───────────── sider ─────────────
st.divider()
st.subheader("Sider")
PAGES = [
    ("pages/timer.py", "Timer og lønn", "⏰",
     "Timer, lønn og kostnader per periode fra BigQuery. Filtrer på navn og rolle, og se utviklingen gjennom sesongen."),
    ("pages/timer_beta.py", "Timer (Beta)", "🧪",
     "Samme timer, sammenslåing og nedlasting som Timer, med bedre oversikt, avvik i gruppen og kontroll mot BigQuery."),
    ("pages/review.py", "Review", "📊",
     "Sesong- og årsgjennomgang med nøkkeltall mot i fjor, camp-mål, prosjekter og individuell oversikt over alle aktive medlemmer."),
    ("pages/buk_cash.py", "Buk.cash", "💰",
     "Direkte mot Buk.cash: rå timeregistreringer for lønn, medlemsliste, ufullstendige profiler og kommende jobber."),
    ("pages/scores.py", "Scores", "📈",
     "Topplister, fremgang mot tidligere perioder, lite aktive medlemmer og hvem som melder seg raskest på jobber."),
]
for row in (PAGES[0:2], PAGES[2:4], PAGES[4:]):
    cols = st.columns(2)
    for col, (path, label, icon, text) in zip(cols, row):
        with col.container(border=True):
            st.page_link(path, label=f"**{label}**", icon=icon)
            st.caption(text)
