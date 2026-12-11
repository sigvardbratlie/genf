"""Scores: hvem jobber mest, hvem har størst fremgang, hvem er lite aktive, hvem melder seg raskest på."""
import logging
from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st

from components.database_module import active_profiles, get_supabase_api
from components.reviews import (
    GENDER_LABELS, ROLE_COLORS, ROLE_LABELS, _norm_name, add_gender, gender_lookup, active_person_keys, filter_roles, load_review_data, nok, person_stats,
)
from components.sidebar import SidebarComponent
from dashboard.utilities import ROLES, current_season, init, render_sync_status

logger = logging.getLogger(__name__)

init()
SidebarComponent().sidebar_setup(disable_seasonpicker=False, disable_datepicker=False, disable_custom_datepicker=True)
st.title("Scores")
render_sync_status()

METRICS = {
    "hours_worked": ("Timer", "%.1f"),
    "cost": ("Opptjent", "%.0f kr"),
    "saturdays": ("Lørdager", "%d"),
    "n": ("Registreringer", "%d"),
}
TABLE_CONFIG = {
    "name": "Navn", "role": "Rolle",
    "hours_worked": st.column_config.NumberColumn("Timer", format="%.1f"),
    "cost": st.column_config.NumberColumn("Opptjent", format="%.0f kr"),
    "saturdays": st.column_config.NumberColumn("Lørdager", help="Ulike lørdager med registrering"),
    "n": st.column_config.NumberColumn("Registreringer"),
    "last_date": st.column_config.DateColumn("Sist aktiv", format="DD.MM.YYYY"),
}


def _as_date(d) -> date:
    return date.fromisoformat(d) if isinstance(d, str) else d


def _shift_year(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29. februar
        return d.replace(year=d.year + years, day=28)


def _fmt_duration(td: pd.Timedelta) -> str:
    if pd.isna(td):
        return ""
    mins = td.total_seconds() / 60
    if mins < 60:
        return f"{mins:.0f} min"
    if mins < 60 * 48:
        return f"{mins / 60:.1f} t"
    return f"{mins / 1440:.1f} d"


@st.cache_data(ttl=600, show_spinner="Henter påmeldinger fra Buk.cash …")
def load_applications(from_date: date, to_date: date) -> pd.DataFrame:
    api = get_supabase_api()
    rows = []
    for wr in api.fetch_work_requests(from_date=from_date, to_date=to_date):
        if not wr.get("approved_at"):
            continue
        for a in api.fetch_job_applications(work_request_id=wr["id"]) or []:
            rows.append({"user_id": a.get("user_id"),
                         "name": f"{a.get('user_first_name') or ''} {a.get('user_last_name') or ''}".strip(),
                         "applied": a.get("created_at"), "approved_at": wr["approved_at"]})
    df = pd.DataFrame(rows, columns=["user_id", "name", "applied", "approved_at"])
    df["applied"] = pd.to_datetime(df["applied"], utc=True)
    df["approved_at"] = pd.to_datetime(df["approved_at"], utc=True)
    df["delay"] = df["applied"] - df["approved_at"]
    return df.loc[df["delay"] >= pd.Timedelta(0)]  # påmeldinger før godkjenning gir ikke mening å måle


# ───────────── data ─────────────
d0, d1 = (_as_date(d) for d in st.session_state.dates)
roles = [r for r in (st.session_state.get("role") or ROLES) if r in ROLES] or ROLES
all_df = add_gender(filter_roles(load_review_data()))

c = st.columns([3, 2, 2])
c[0].caption(f"Periode {d0:%d.%m.%Y} – {d1:%d.%m.%Y} · roller: {', '.join(ROLE_LABELS[r] for r in roles)} "
             "(dato og rolle velges i sidepanelet).")
genders = c[1].pills("Kjønn", list(GENDER_LABELS), format_func=GENDER_LABELS.get,
                     selection_mode="multi", default=[], key="scores_gender")
only_active = c[2].toggle("Kun aktive i Buk.cash", value=True, key="scores_only_active")
if genders:
    unknown = all_df.loc[all_df["gender"].isna(), "person"].nunique()
    all_df = all_df.loc[all_df["gender"].isin(genders)]
    if unknown:
        st.caption(f"{unknown} personer uten kjent kjønn (ikke funnet i members.all) er utelatt når kjønn er valgt.")
period = all_df.loc[(all_df["date"] >= d0) & (all_df["date"] <= d1)]
active = active_person_keys() if only_active else None


def keep(pp: pd.DataFrame) -> pd.DataFrame:
    return pp if active is None else pp.loc[pp["person"].astype(str).isin(active)]


stats = keep(person_stats(period))
stats["role"] = stats["role"].map(ROLE_LABELS)

tabs = st.tabs(["🏆 Toppliste", "📈 Fremgang", "💤 Lite aktive", "⚡ Påmelding"])

# ───────────── toppliste ─────────────
with tabs[0]:
    if stats.empty:
        st.info("Ingen registreringer i perioden.")
    else:
        metric = st.segmented_control("Ranger etter", list(METRICS), default="hours_worked",
                                      format_func=lambda m: METRICS[m][0], key="scores_metric") or "hours_worked"
        label = METRICS[metric][0]
        top = stats.sort_values([metric, "hours_worked"], ascending=False).reset_index(drop=True)
        cols = st.columns(3)
        for i, medal in enumerate(["🥇", "🥈", "🥉"][:len(top)]):
            r = top.iloc[i]
            val = nok(r[metric]) if metric == "cost" else (f"{r[metric]:.1f}" if metric == "hours_worked" else f"{int(r[metric])}")
            cols[i].metric(f"{medal} {r['name']}", val, help=f"{label} · {r['role']}", delta_color="off")

        n_show = st.slider("Antall i grafen", 5, 50, 15, key="scores_top_n")
        chart = top.head(n_show).iloc[::-1]
        fig = px.bar(chart, x=metric, y="name", orientation="h", color="role",
                     color_discrete_map={ROLE_LABELS[k]: v for k, v in ROLE_COLORS.items()},
                     labels={metric: label, "name": "", "role": "Rolle"}, text=metric)
        fig.update_traces(texttemplate="%{text:,.0f}", textposition="outside")
        fig.update_layout(height=max(320, 26 * len(chart)), yaxis={"categoryorder": "total ascending"},
                          legend={"orientation": "h", "y": 1.05}, margin={"t": 30})
        st.plotly_chart(fig, width="stretch", key="scores_top_chart")

        st.markdown("#### Topp 10 per rolle")
        role_cols = st.columns(len(roles))
        for col, r in zip(role_cols, roles):
            sub = top.loc[top["role"] == ROLE_LABELS[r]].head(10).reset_index(drop=True)
            col.markdown(f"**{ROLE_LABELS[r]}**")
            col.dataframe(sub.assign(rank=sub.index + 1)[["rank", "name", metric]], hide_index=True, width="stretch",
                          column_config={"rank": "#", "name": "Navn", metric: TABLE_CONFIG[metric]})

        st.markdown("#### Alle")
        q = st.text_input("Søk etter navn", key="scores_search")
        tbl = top if not q else top.loc[top["name"].str.contains(q, case=False, na=False)]
        tbl = tbl.assign(rank=tbl.index + 1)
        st.dataframe(tbl[["rank", "name", "role", "hours_worked", "cost", "saturdays", "n", "last_date"]],
                     width="stretch", hide_index=True, column_config={"rank": "#", **TABLE_CONFIG})

# ───────────── fremgang ─────────────
with tabs[1]:
    mode = st.segmented_control("Sammenlign", ["periode", "sesong", "år"], default="sesong",
                                format_func={"periode": "Sidepanel-periode mot året før", "sesong": "Sesong mot sesong",
                                             "år": "År mot år"}.get, key="scores_cmp_mode") or "sesong"
    if mode == "periode":
        a0, a1, b0, b1 = d0, d1, _shift_year(d0, -1), _shift_year(d1, -1)
        now_df = all_df.loc[(all_df["date"] >= a0) & (all_df["date"] <= a1)]
        then_df = all_df.loc[(all_df["date"] >= b0) & (all_df["date"] <= b1)]
        label_now, label_then = f"{a0:%d.%m.%Y}–{a1:%d.%m.%Y}", f"{b0:%d.%m.%Y}–{b1:%d.%m.%Y}"
        partial_note = ""
    else:
        col = "season" if mode == "sesong" else "year"
        opts = sorted(all_df[col].dropna().unique().tolist(), reverse=True)
        if len(opts) < 2:
            opts = opts * 2
        cc = st.columns(2)
        label_now = cc[0].selectbox("Periode", opts, index=0, key=f"scores_cmp_now_{mode}")
        label_then = cc[1].selectbox("Sammenlignet med", opts, index=1 if len(opts) > 1 else 0, key=f"scores_cmp_then_{mode}")
        # Dag i perioden: pågående sesong/år kuttes på samme dag, slik at sammenligningen er rettferdig
        day = (all_df["season_day"] if mode == "sesong" else all_df["date_completed"].dt.dayofyear)
        now_df = all_df.loc[all_df[col] == label_now]
        is_current = label_now == (current_season() if mode == "sesong" else date.today().year)
        cut = day[now_df.index].max() if is_current and not now_df.empty else 400
        then_df = all_df.loc[(all_df[col] == label_then) & (day <= cut)]
        partial_note = " (begge kuttet på samme dag i perioden, siden valgt periode pågår)" if is_current else ""
    st.caption(f"Sammenligner **{label_now}** med **{label_then}**{partial_note}.")
    cur_stats = keep(person_stats(now_df))
    cur_stats["role"] = cur_stats["role"].map(ROLE_LABELS)
    before = keep(person_stats(then_df))
    cmp = (cur_stats[["person", "name", "role", "hours_worked", "cost"]]
           .merge(before[["person", "name", "hours_worked", "cost"]], on="person", how="outer", suffixes=("", "_før")))
    cmp["name"] = cmp["name"].fillna(cmp["name_før"])
    cmp[["hours_worked", "hours_worked_før", "cost", "cost_før"]] = cmp[["hours_worked", "hours_worked_før", "cost", "cost_før"]].fillna(0)
    cmp["endring"] = cmp["hours_worked"] - cmp["hours_worked_før"]
    cmp["endring_pct"] = (cmp["endring"] / cmp["hours_worked_før"]).where(cmp["hours_worked_før"] > 0)
    if before.empty:
        st.info(f"Ingen registreringer i {label_then} – ingenting å sammenligne med.")
    else:
        min_h = st.slider("Minst antall timer i én av periodene for å være med", 0, 50, 5, key="scores_min_h")
        cmp = cmp.loc[cmp[["hours_worked", "hours_worked_før"]].max(axis=1) >= min_h]
        k = st.columns(3)
        k[0].metric(f"Flere timer enn i {label_then}", int((cmp["endring"] > 0).sum()))
        k[1].metric(f"Færre timer enn i {label_then}", int((cmp["endring"] < 0).sum()))
        k[2].metric(f"Nye i {label_now}", int(((cmp["hours_worked_før"] == 0) & (cmp["hours_worked"] > 0)).sum()))
        cfg = {"name": "Navn", "role": "Rolle",
               "hours_worked_før": st.column_config.NumberColumn(f"Timer {label_then}", format="%.1f"),
               "hours_worked": st.column_config.NumberColumn(f"Timer {label_now}", format="%.1f"),
               "endring": st.column_config.NumberColumn("Endring (t)", format="%+.1f"),
               "endring_pct": st.column_config.NumberColumn("Endring", format="percent")}
        show = ["name", "role", "hours_worked_før", "hours_worked", "endring", "endring_pct"]
        cols = st.columns(2)
        with cols[0]:
            st.markdown("#### 📈 Størst fremgang")
            st.dataframe(cmp.loc[cmp["endring"] > 0].nlargest(15, "endring")[show],
                         hide_index=True, width="stretch", column_config=cfg)
        with cols[1]:
            st.markdown("#### 📉 Størst nedgang")
            st.dataframe(cmp.loc[cmp["endring"] < 0].nsmallest(15, "endring")[show],
                         hide_index=True, width="stretch", column_config=cfg)
        with st.expander("Alle"):
            st.dataframe(cmp.sort_values("endring", ascending=False)[show], hide_index=True, width="stretch", column_config=cfg)

# ───────────── lite aktive ─────────────
with tabs[2]:
    st.caption("Aktive medlemmer i Buk.cash med få eller ingen timer i perioden – også de som ikke har registrert noe.")
    try:
        api = get_supabase_api()
        prof = active_profiles(api.fetch_profiles())
        prof["role"] = prof["date_of_birth"].apply(lambda x: api.apply_current_role(x) if pd.notna(x) else None)
        prof = prof.loc[prof["role"].isin(roles)].copy()
        if genders:
            gk, ge = gender_lookup()
            pg = prof["id"].astype(str).map(gk).fillna(prof["email"].astype(str).str.strip().str.lower().map(ge))
            prof = prof.loc[pg.isin(genders)].copy()
        prof["name"] = (prof["first_name"].fillna("") + " " + prof["last_name"].fillna("")).str.strip()
        prof["key_name"] = "navn:" + _norm_name(prof["name"])
        prof["id"] = prof["id"].astype(str)
        s = stats.set_index(stats["person"].astype(str))
        # Match på id, ellers navn (gamle rader uten id)
        hit = prof["id"].where(prof["id"].isin(s.index), prof["key_name"])
        for col in ["hours_worked", "saturdays", "n"]:
            prof[col] = hit.map(s[col]).fillna(0)
        last_seen = all_df.groupby(all_df["person"].astype(str))["date"].max()
        prof["last_date"] = hit.map(last_seen)
        prof["role"] = prof["role"].map(ROLE_LABELS)
        cutoff = st.slider("Maks timer i perioden", 0, 50, 5, key="scores_low_cutoff")
        low = prof.loc[prof["hours_worked"] <= cutoff].sort_values(["hours_worked", "last_date"], na_position="first")
        k = st.columns(3)
        k[0].metric("Aktive medlemmer", len(prof))
        k[1].metric(f"Med ≤ {cutoff} timer", len(low))
        k[2].metric("Ingen registreringer", int((prof["n"] == 0).sum()))
        st.dataframe(low[["name", "role", "hours_worked", "saturdays", "n", "last_date"]],
                     hide_index=True, width="stretch",
                     column_config={**TABLE_CONFIG, "last_date": st.column_config.DateColumn("Sist aktiv (noen gang)", format="DD.MM.YYYY")})
    except Exception as e:
        logger.error("Lite aktive feilet", exc_info=True)
        st.error(f"Kunne ikke hente medlemmer fra Buk.cash: {e}")

# ───────────── påmelding ─────────────
with tabs[3]:
    st.caption("Tid fra en jobb blir godkjent (publisert) til personen melder seg på. Jobber godkjent i valgt periode.")
    try:
        apps = load_applications(d0, d1)
    except Exception as e:
        logger.error("Påmeldinger feilet", exc_info=True)
        st.error(f"Kunne ikke hente påmeldinger fra Buk.cash: {e}")
        apps = pd.DataFrame()
    if apps.empty:
        st.info("Ingen påmeldinger på godkjente jobber i perioden.")
    else:
        if active is not None:
            apps = apps.loc[apps["user_id"].astype(str).isin(active)]
        if genders:
            apps = apps.loc[apps["user_id"].astype(str).map(gender_lookup()[0]).isin(genders)]
        g = (apps.groupby("user_id")
                 .agg(name=("name", "last"), antall=("delay", "size"), median=("delay", "median"),
                      innen_1t=("delay", lambda d: (d <= pd.Timedelta(hours=1)).mean()))
                 .reset_index())
        min_n = st.slider("Minst antall påmeldinger", 1, 20, 3, key="scores_min_apps")
        g = g.loc[g["antall"] >= min_n].sort_values("median")
        g["median_txt"] = g["median"].map(_fmt_duration)
        k = st.columns(3)
        k[0].metric("Påmeldinger", len(apps))
        k[1].metric("Median svartid", _fmt_duration(apps["delay"].median()))
        k[2].metric("Andel innen 1 time", f"{(apps['delay'] <= pd.Timedelta(hours=1)).mean():.0%}")
        cfg = {"name": "Navn", "antall": "Påmeldinger", "median_txt": "Median svartid",
               "innen_1t": st.column_config.ProgressColumn("Innen 1 time", format="percent", min_value=0, max_value=1)}
        cols = st.columns(2)
        with cols[0]:
            st.markdown("#### ⚡ Raskest")
            st.dataframe(g.head(15)[["name", "median_txt", "innen_1t", "antall"]], hide_index=True, width="stretch", column_config=cfg)
        with cols[1]:
            st.markdown("#### 🐢 Tregest")
            st.dataframe(g.iloc[::-1].head(15)[["name", "median_txt", "innen_1t", "antall"]], hide_index=True, width="stretch", column_config=cfg)
