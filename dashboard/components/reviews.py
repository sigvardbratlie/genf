"""Review-sider: sesong, år og individ.

Personidentitet: før 2026 mangler worker_id (gammelt system). `person` er worker_id når den finnes,
ellers id slått opp via navn (helt navn, så fornavn+etternavn hvis entydig), ellers normalisert navn.
Det fjerner de fleste duplikatene i overgangssesongen 25/26, men ikke navn som er skrevet helt ulikt.
"""
from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.database_module import active_profiles, get_bigquery_module, get_supabase_api
from dashboard.utilities import ROLES, current_season, season_of

logger = logging.getLogger(__name__)

ROLE_LABELS = {"genf": "GEN-F", "hjelpementor": "Hjelpementor", "mentor": "Mentor"}
ROLE_COLORS = {"genf": "#5DADE2", "hjelpementor": "#58D68D", "mentor": "#F5B041"}
MONTHS_NO = ["aug", "sep", "okt", "nov", "des", "jan", "feb", "mar", "apr", "mai", "jun", "jul"]
METRIC_LABELS = {"cost": "Opptjent (NOK)", "hours_worked": "Timer"}


# ───────────────────────── data ─────────────────────────
def _norm_name(s: pd.Series) -> pd.Series:
    return s.fillna("").str.normalize("NFC").str.lower().str.replace(r"\s+", " ", regex=True).str.strip()


def _first_last(nk: pd.Series) -> pd.Series:
    parts = nk.str.split(" ")
    return parts.str[0] + " " + parts.str[-1]


def add_person_key(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    nk = _norm_name(df["worker_name"])
    fl = _first_last(nk)
    has_id = df["worker_id"].notna()
    by_name = pd.Series(df.loc[has_id, "worker_id"].values, index=nk[has_id]).groupby(level=0).first()
    fl_ids = pd.DataFrame({"fl": fl[has_id], "id": df.loc[has_id, "worker_id"]}).groupby("fl")["id"]
    by_fl = fl_ids.first()[fl_ids.nunique() == 1]
    df["person"] = df["worker_id"].fillna(nk.map(by_name)).fillna(fl.map(by_fl)).fillna("navn:" + nk)
    # Vis det nyeste navnet per person (Buk.cash-navn foretrekkes over gamle varianter)
    latest = df.sort_values("date_completed").groupby("person")["worker_name"].last()
    df["name"] = df["person"].map(latest)
    return df


@st.cache_data(ttl=3600, show_spinner="Laster registreringer …")
def load_review_data() -> pd.DataFrame:
    bq = get_bigquery_module()
    df = bq.load_registrations()
    df = df.loc[df["role"].isin(ROLES)].copy()
    df["date_completed"] = pd.to_datetime(df["date_completed"], utc=True).dt.tz_convert("Europe/Oslo")
    df["date"] = df["date_completed"].dt.date
    df["season"] = df["date"].map(season_of)
    season_start = pd.to_datetime("20" + df["season"].str[:2] + "-08-01").dt.date
    df["season_day"] = (pd.to_datetime(df["date"]) - pd.to_datetime(season_start)).dt.days
    df["season_month"] = (df["date_completed"].dt.month - 8) % 12  # 0 = august
    df["year"] = df["date_completed"].dt.year
    df["gruppe"] = df["work_type"].apply(bq.mk_gruppe)
    df["prosjekt"] = df["work_type"].apply(bq.mk_prosjekt)
    df["units_completed"] = pd.to_numeric(df["units_completed"], errors="coerce").fillna(0)
    return add_person_key(df)


@st.cache_data(ttl=3600, show_spinner=False)
def registered_per_season() -> pd.DataFrame:
    r = get_bigquery_module().get_season_count()
    return r.loc[r["role"].isin(ROLES)]


@st.cache_data(ttl=600, show_spinner=False)
def active_person_keys() -> set[str]:
    """`person`-nøkler for aktive Buk.cash-medlemmer: profil-id + normalisert navn (for gamle rader uten id)."""
    prof = active_profiles(get_supabase_api().fetch_profiles())
    if prof.empty:
        return set()
    names = _norm_name(prof["first_name"].fillna("") + " " + prof["last_name"].fillna(""))
    return set(prof["id"].astype(str)) | set("navn:" + names)


@st.cache_data(ttl=600, show_spinner=False)
def active_members() -> pd.DataFrame:
    """Aktive Buk.cash-medlemmer med rolle regnet ut på samme måte som Buk.cash → Medlemmer."""
    api = get_supabase_api()
    prof = active_profiles(api.fetch_profiles())
    if prof.empty:
        return pd.DataFrame(columns=["id", "name", "role", "email", "key_name"])
    out = pd.DataFrame({
        "id": prof["id"].astype(str),
        "name": (prof["first_name"].fillna("") + " " + prof["last_name"].fillna("")).str.strip(),
        "role": prof["date_of_birth"].apply(lambda x: api.apply_current_role(x) if pd.notna(x) else None).fillna("unknown"),
        "email": prof.get("email"),
    })
    out["key_name"] = "navn:" + _norm_name(out["name"])
    return out.reset_index(drop=True)


def member_stats(period: pd.DataFrame, history: pd.DataFrame, roles: list[str]) -> pd.DataFrame:
    """Alle aktive medlemmer med valgte roller, også de uten registreringer i perioden (0).

    Registreringer kobles på Buk.cash-id og i tillegg på navn (gamle rader uten id); begge summeres.
    """
    m = active_members()
    m = m.loc[m["role"].isin(roles)].copy()
    s = person_stats(period).assign(person=lambda d: d["person"].astype(str)).set_index("person")
    for col in ["hours_worked", "cost", "saturdays", "n"]:
        m[col] = m["id"].map(s[col]).fillna(0) + m["key_name"].map(s[col]).fillna(0)
    last = history.groupby(history["person"].astype(str))["date"].max()
    last_dt = pd.concat([pd.to_datetime(m["id"].map(last)), pd.to_datetime(m["key_name"].map(last))], axis=1).max(axis=1)
    m["last_date"] = last_dt.dt.date.where(last_dt.notna(), None)
    m["person"] = m["id"]
    m[["saturdays", "n"]] = m[["saturdays", "n"]].astype(int)
    return m


GENDER_LABELS = {"male": "Gutter", "female": "Jenter"}


@st.cache_data(ttl=3600, show_spinner=False)
def gender_lookup() -> tuple[dict, dict]:
    """Kjønn fra members.all. Returnerer (person-nøkkel -> kjønn, e-post -> kjønn).

    Buk.cash-profil kobles til members.all via custom_id = person_id, ellers e-post, ellers navn.
    Verdier: 'male' / 'female'.
    """
    m = get_bigquery_module().run_query(
        "SELECT person_id, email, first_name, last_name, display_name, gender FROM `members.all`")
    m["g"] = m["gender"].astype(str).str.strip().str.lower().map(
        {"male": "male", "m": "male", "mann": "male", "gutt": "male",
         "female": "female", "f": "female", "kvinne": "female", "jente": "female"})
    m = m.loc[m["g"].notna()]
    by_pid = dict(zip(m["person_id"].astype(str), m["g"]))
    by_email = dict(zip(m["email"].astype(str).str.strip().str.lower(), m["g"]))
    by_name = {}
    for col in (_norm_name(m["first_name"].fillna("") + " " + m["last_name"].fillna("")), _norm_name(m["display_name"])):
        by_name.update(dict(zip("navn:" + col, m["g"])))
    keys = dict(by_name)
    try:
        prof = get_supabase_api().fetch_profiles()
    except Exception:
        logger.warning("Kunne ikke hente Buk.cash-profiler for kjønnsoppslag", exc_info=True)
        prof = pd.DataFrame()
    for p in prof.to_dict("records"):
        name_key = "navn:" + _norm_name(pd.Series([f"{p.get('first_name') or ''} {p.get('last_name') or ''}"])).iloc[0]
        g = (by_pid.get(str(p.get("custom_id")).removesuffix(".0")) if p.get("custom_id") is not None else None) \
            or by_email.get(str(p.get("email") or "").strip().lower()) or by_name.get(name_key)
        if g:
            keys[str(p["id"])] = g
    return keys, by_email


def add_gender(df: pd.DataFrame) -> pd.DataFrame:
    """Legger til kolonnen `gender` ('male'/'female'/NaN) per rad."""
    try:
        keys, by_email = gender_lookup()
    except Exception:
        logger.warning("Kjønnsoppslag feilet", exc_info=True)
        return df.assign(gender=np.nan)
    g = df["person"].astype(str).map(keys)
    if "email" in df:
        g = g.fillna(df["email"].astype(str).str.strip().str.lower().map(by_email))
    return df.assign(gender=g)


def filter_roles(df: pd.DataFrame) -> pd.DataFrame:
    roles = [r for r in st.session_state.get("role", ROLES) if r in ROLES] or ROLES
    return df.loc[df["role"].isin(roles)]


def per_person(df: pd.DataFrame, period_col: str) -> pd.DataFrame:
    return (df.groupby([period_col, "person"])
              .agg(name=("name", "last"), role=("role", "last"), cost=("cost", "sum"),
                   hours_worked=("hours_worked", "sum"), n=("id", "count"), last_date=("date", "max"))
              .reset_index())


def person_stats(df: pd.DataFrame) -> pd.DataFrame:
    """Én rad per person for hele df: timer, opptjent, lørdager, registreringer, sist aktiv."""
    if df.empty:
        return pd.DataFrame(columns=["person", "name", "role", "cost", "hours_worked", "n", "last_date", "saturdays"])
    pp = per_person(df.assign(period="p"), "period").drop(columns="period")
    sat = df.loc[pd.to_datetime(df["date"]).dt.dayofweek == 5].groupby("person")["date"].nunique()
    pp["saturdays"] = pp["person"].map(sat).fillna(0).astype(int)
    return pp


def pct_delta(now: float, before: float) -> str | None:
    if not before:
        return None
    return f"{(now - before) / before:+.0%}"


def nok(x: float) -> str:
    return f"{x:,.0f} kr".replace(",", " ")


def inactive_filter_ui(key: str) -> int:
    with st.expander("Filter for inaktive", expanded=False):
        on = st.toggle("Skjul inaktive medlemmer", key=f"{key}_inactive")
        cutoff = st.slider("Minstebeløp for å regnes som aktiv (NOK per periode)", 0, 3000, 500, 100,
                           key=f"{key}_cutoff", disabled=not on)
    return cutoff if on else 0


def keep_active(df: pd.DataFrame, period_col: str, cutoff: int) -> pd.DataFrame:
    if not cutoff:
        return df
    pp = per_person(df, period_col)
    active = pp.loc[pp["cost"] >= cutoff, [period_col, "person"]]
    return df.merge(active, on=[period_col, "person"], how="inner")


# ───────────────────────── sesong ─────────────────────────
class SeasonalReviewComponent:
    def __init__(self):
        self.bq = get_bigquery_module()
        self.df_all = load_review_data()
        self.camp_rates = self.bq.load_camp_rates()

    # -- nøkkeltall og innsikt --
    def _period_slices(self, df: pd.DataFrame, season: str):
        """Valgt sesong og forrige sesong, kuttet på samme dag i sesongen (rettferdig sammenligning)."""
        seasons = sorted(df["season"].unique())
        prev = seasons[seasons.index(season) - 1] if season in seasons and seasons.index(season) > 0 else None
        cur = df.loc[df["season"] == season]
        cutoff_day = cur["season_day"].max() if season == current_season() else 365
        cur = cur.loc[cur["season_day"] <= cutoff_day]
        before = df.loc[(df["season"] == prev) & (df["season_day"] <= cutoff_day)] if prev else df.iloc[0:0]
        return cur, before, prev, cutoff_day

    @staticmethod
    def render_kpis(cur: pd.DataFrame, before: pd.DataFrame, prev: str | None, partial: bool):
        label = f"vs samme periode {prev}" if prev and partial else (f"vs {prev}" if prev else "")
        n_now, n_before = cur["person"].nunique(), before["person"].nunique()
        c = st.columns(4)
        c[0].metric("Opptjent", nok(cur["cost"].sum()), pct_delta(cur["cost"].sum(), before["cost"].sum()), help=label)
        c[1].metric("Timer", f"{cur['hours_worked'].sum():,.0f}".replace(",", " "),
                    pct_delta(cur["hours_worked"].sum(), before["hours_worked"].sum()), help=label)
        c[2].metric("Aktive personer", n_now, pct_delta(n_now, n_before), help=label)
        avg_now = cur["cost"].sum() / n_now if n_now else 0
        avg_before = before["cost"].sum() / n_before if n_before else 0
        c[3].metric("Snitt per aktiv", nok(avg_now), pct_delta(avg_now, avg_before), help=label)
        if label:
            st.caption(f"Endring {label}.")

    @staticmethod
    def render_role_table(cur: pd.DataFrame, before: pd.DataFrame):
        def agg(d):
            return d.groupby("role").agg(personer=("person", "nunique"), timer=("hours_worked", "sum"),
                                         opptjent=("cost", "sum"))
        a, b = agg(cur), agg(before)
        t = a.join(b, rsuffix="_fjor", how="outer").fillna(0).reindex([r for r in ROLES if r in a.index or r in b.index])
        t["snitt_per_person"] = (t["opptjent"] / t["personer"].replace(0, np.nan)).fillna(0)
        t["endring_opptjent"] = np.where(t["opptjent_fjor"] > 0, t["opptjent"] / t["opptjent_fjor"] - 1, np.nan)
        t.index = t.index.map(ROLE_LABELS)
        st.dataframe(
            t[["personer", "personer_fjor", "timer", "opptjent", "opptjent_fjor", "endring_opptjent", "snitt_per_person"]],
            width="stretch",
            column_config={
                "personer": "Personer", "personer_fjor": "Personer i fjor",
                "timer": st.column_config.NumberColumn("Timer", format="%.0f"),
                "opptjent": st.column_config.NumberColumn("Opptjent", format="%.0f kr"),
                "opptjent_fjor": st.column_config.NumberColumn("Opptjent i fjor", format="%.0f kr"),
                "endring_opptjent": st.column_config.NumberColumn("Endring", format="percent"),
                "snitt_per_person": st.column_config.NumberColumn("Snitt per person", format="%.0f kr"),
            },
        )

    @staticmethod
    def render_insights(cur: pd.DataFrame, before: pd.DataFrame, prev: str | None,
                        is_current: bool, unit: str = "sesongen"):
        notes: list[str] = []
        if prev and not before.empty:
            # Prosjekter med størst endring
            p = pd.concat([cur.groupby("prosjekt")["cost"].sum().rename("na"),
                           before.groupby("prosjekt")["cost"].sum().rename("før")], axis=1).fillna(0)
            p["diff"] = p["na"] - p["før"]
            if not p.empty:
                up, down = p["diff"].idxmax(), p["diff"].idxmin()
                if p.loc[up, "diff"] > 0:
                    notes.append(f"Størst vekst: **{up}** ({nok(p.loc[up, 'før'])} → {nok(p.loc[up, 'na'])}).")
                if p.loc[down, "diff"] < 0:
                    notes.append(f"Størst nedgang: **{down}** ({nok(p.loc[down, 'før'])} → {nok(p.loc[down, 'na'])}).")
            # Frafall og nye. Kun personer koblet til en Buk.cash-id kan følges over sesonger.
            ids_now = set(cur.loc[~cur["person"].str.startswith("navn:"), "person"])
            ids_before = set(before.loc[~before["person"].str.startswith("navn:"), "person"])
            if ids_before:
                gone = ids_before - ids_now
                unmatched = before["person"].str.startswith("navn:").mean()
                notes.append(f"**{len(gone)}** av {len(ids_before)} som var aktive på samme tid i {prev} har ikke "
                             f"registrert noe ennå i {unit}; **{len(ids_now - ids_before)}** er nye."
                             + (f" ({unmatched:.0%} av fjorårets rader kunne ikke kobles til en person-id.)"
                                if unmatched > 0.05 else ""))
        if not cur.empty:
            # Konsentrasjon: hvor få står for halvparten av timene
            h = cur.groupby("person")["hours_worked"].sum().sort_values(ascending=False)
            n_half = int((h.cumsum() < h.sum() / 2).sum()) + 1
            notes.append(f"**{n_half}** av {len(h)} aktive ({n_half / len(h):.0%}) står for halvparten av timene.")
            top = cur.groupby("prosjekt")["cost"].sum().sort_values(ascending=False)
            notes.append(f"Største prosjekt: **{top.index[0]}** ({top.iloc[0] / top.sum():.0%} av opptjeningen).")
            # Siste registrering, for å avsløre at data ikke er synket
            last = cur["date"].max()
            days = (date.today() - last).days
            if is_current and days > 10:
                notes.append(f"⚠️ Siste registrering er {last:%d.%m.%Y} ({days} dager siden). Sjekk at synken går.")
        if notes:
            st.markdown("\n".join(f"- {n}" for n in notes))

    def render_cumulative(self, df: pd.DataFrame, metric: str, highlight: str):
        st.markdown("### Opptjening gjennom sesongen")
        st.caption("Kumulativt per sesong, dag for dag fra 1. august. Viser om vi ligger foran eller bak tidligere år.")
        d = (df.groupby(["season", "season_day"])[metric].sum().groupby(level=0).cumsum().reset_index())
        fig = go.Figure()
        for s in sorted(d["season"].unique()):
            x = d.loc[d["season"] == s]
            is_hi = s == highlight
            fig.add_trace(go.Scatter(
                x=x["season_day"], y=x[metric], name=s, mode="lines",
                line={"width": 3.5 if is_hi else 1.5}, opacity=1 if is_hi else 0.55,
                hovertemplate=f"{s}: %{{y:,.0f}}<extra></extra>",
            ))
        month_starts = [0, 31, 61, 92, 122, 153, 184, 212, 243, 273, 304, 334]
        fig.update_layout(xaxis={"tickvals": month_starts, "ticktext": MONTHS_NO, "title": None},
                          yaxis={"title": METRIC_LABELS[metric]}, hovermode="x unified",
                          legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None}, margin={"t": 50})
        st.plotly_chart(fig, width="stretch", key="season_cumulative")

    # -- camp-mål --
    def _registered_per_season(self) -> pd.DataFrame:
        return registered_per_season()

    def render_camp_goal(self, df: pd.DataFrame, season: str):
        st.markdown("### GEN-F: opptjent vs camp-kostnad")
        st.caption("Mål = registrerte GEN-F i sesongen × 3 camper × camp-pris for sesongens sluttår (admin.camp_rates).")
        g = df.loc[df["role"] == "genf"].groupby("season")["cost"].sum().rename("opptjent").reset_index()
        reg = self._registered_per_season()
        reg = reg.loc[reg["role"] == "genf", ["season", "count"]]
        g = g.merge(reg, on="season", how="left")
        rates = self.camp_rates.set_index("year")["u16"]
        g["camp_pris"] = g["season"].map(lambda s: rates.get(int("20" + s[3:]), np.nan) * 3)
        g["mal"] = g["count"] * g["camp_pris"]
        g["dekning"] = g["opptjent"] / g["mal"]
        fig = go.Figure([
            go.Bar(x=g["season"], y=g["mal"], name="Camp-kostnad (mål)", marker_color="#E6B0AA"),
            go.Bar(x=g["season"], y=g["opptjent"], name="Opptjent", marker_color="#C0392B",
                   text=g["dekning"].map(lambda v: f"{v:.0%}" if pd.notna(v) else ""), textposition="outside"),
        ])
        fig.update_layout(barmode="group", yaxis_title="NOK", legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None}, margin={"t": 50})
        st.plotly_chart(fig, width="stretch", key="season_camp_goal")
        row = g.loc[g["season"] == season]
        if not row.empty and pd.notna(row["dekning"].iloc[0]):
            r = row.iloc[0]
            st.markdown(f"**{season}:** {nok(r['opptjent'])} av {nok(r['mal'])} "
                        f"({r['dekning']:.0%}) for {int(r['count'])} registrerte GEN-F.")

    # -- fordeling --
    def render_project_breakdown(self, df: pd.DataFrame, season: str, metric: str):
        st.markdown(f"### Hva jobbes det med – {season}")
        d = df.loc[df["season"] == season]
        by = st.segmented_control("Gruppér etter", ["gruppe", "prosjekt"], default="prosjekt",
                                  format_func=str.capitalize, key="season_breakdown_by") or "prosjekt"
        agg = d.groupby([by, "role"])[metric].sum().reset_index()
        order = agg.groupby(by)[metric].sum().sort_values().index.tolist()
        fig = px.bar(agg, y=by, x=metric, color="role", orientation="h",
                     category_orders={by: order, "role": ROLES}, color_discrete_map=ROLE_COLORS,
                     labels={metric: METRIC_LABELS[metric], by: "", "role": "Rolle"})
        fig.update_layout(height=max(300, 28 * len(order)), legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None}, margin={"t": 50})
        st.plotly_chart(fig, width="stretch", key="season_breakdown")

    def render_project_trend(self, df: pd.DataFrame, metric: str):
        st.markdown("### Prosjekter per sesong")
        agg = df.groupby(["season", "prosjekt"])[metric].sum().reset_index()
        fig = px.bar(agg, x="season", y=metric, color="prosjekt",
                     labels={metric: METRIC_LABELS[metric], "season": "", "prosjekt": "Prosjekt"})
        st.plotly_chart(fig, width="stretch", key="season_project_trend")

    def render_active_vs_registered(self, df: pd.DataFrame, threshold: int):
        st.markdown("### Aktive vs registrerte per rolle")
        st.caption(f"Aktiv = opptjent minst {nok(threshold)} i sesongen. Registrerte er beregnet fra fødselsår (members.all).")
        pp = per_person(df, "season")
        active = pp.loc[pp["cost"] >= threshold].groupby(["season", "role"])["person"].nunique().rename("aktive")
        reg = self._registered_per_season().set_index(["season", "role"])["count"].rename("registrerte")
        t = pd.concat([active, reg], axis=1).fillna(0).reset_index()
        t = t.loc[t["season"].isin(df["season"].unique())]
        t["andel"] = np.where(t["registrerte"] > 0, t["aktive"] / t["registrerte"], np.nan)
        fig = go.Figure()
        for role in ROLES:
            x = t.loc[t["role"] == role]
            if x.empty:
                continue
            fig.add_trace(go.Bar(x=x["season"], y=x["registrerte"], name=f"{ROLE_LABELS[role]} registrert",
                                 marker_color=ROLE_COLORS[role], opacity=0.35, offsetgroup=role))
            fig.add_trace(go.Bar(x=x["season"], y=x["aktive"], name=f"{ROLE_LABELS[role]} aktiv",
                                 marker_color=ROLE_COLORS[role], offsetgroup=role, base=0,
                                 text=x["andel"].map(lambda v: f"{v:.0%}" if pd.notna(v) else ""),
                                 textposition="outside"))
        fig.update_layout(barmode="group", legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None}, margin={"t": 50})
        st.plotly_chart(fig, width="stretch", key="season_active_vs_registered")

    def render_distribution(self, df: pd.DataFrame, season: str, metric: str):
        st.markdown(f"### Fordeling per person – {season}")
        pp = per_person(df.loc[df["season"] == season], "season")
        if pp.empty:
            st.info("Ingen data.")
            return
        c = st.columns(3)
        c[0].metric("Personer", len(pp))
        c[1].metric("Median", nok(pp[metric].median()) if metric == "cost" else f"{pp[metric].median():.1f} t")
        c[2].metric("Snitt", nok(pp[metric].mean()) if metric == "cost" else f"{pp[metric].mean():.1f} t")
        fig = px.histogram(pp, x=metric, color="role", nbins=40, barmode="overlay", opacity=0.65,
                           color_discrete_map=ROLE_COLORS, category_orders={"role": ROLES},
                           labels={metric: METRIC_LABELS[metric], "role": "Rolle"})
        st.plotly_chart(fig, width="stretch", key="season_distribution")

    def render_page(self):
        df = filter_roles(self.df_all)
        if df.empty:
            st.warning("Ingen data for valgte roller.")
            return
        seasons = sorted(df["season"].unique(), reverse=True)
        c = st.columns([2, 2, 3])
        season = c[0].selectbox("Sesong", seasons, index=0, key="season_pick")
        metric = c[1].segmented_control("Mål", ["cost", "hours_worked"], default="cost",
                                        format_func=METRIC_LABELS.get, key="season_metric") or "cost"
        with c[2]:
            cutoff = inactive_filter_ui("season")
        df = keep_active(df, "season", cutoff)

        cur, before, prev, cutoff_day = self._period_slices(df, season)
        partial = season == current_season()
        st.subheader(f"Sesong {season}" + (f" – hittil (t.o.m. dag {cutoff_day} av sesongen)" if partial else ""))
        self.render_kpis(cur, before, prev, partial)
        self.render_insights(cur, before, prev, partial)
        with st.expander("Per rolle", expanded=False):
            self.render_role_table(cur, before)
        st.divider()
        self.render_cumulative(df, metric, season)
        st.divider()
        self.render_camp_goal(filter_roles(self.df_all), season)
        st.divider()
        self.render_project_breakdown(df, season, metric)
        self.render_project_trend(df, metric)
        st.divider()
        if set(st.session_state.get("role", ROLES)) >= set(ROLES):
            self.render_active_vs_registered(filter_roles(self.df_all), max(cutoff, 500))
            st.divider()
        self.render_distribution(df, season, metric)


# ───────────────────────── år ─────────────────────────
class AnnualReviewComponent:
    def __init__(self):
        self.df_all = load_review_data()

    def render_page(self):
        df = filter_roles(self.df_all)
        c = st.columns([2, 3])
        metric = c[0].segmented_control("Mål", ["cost", "hours_worked"], default="cost",
                                        format_func=METRIC_LABELS.get, key="year_metric") or "cost"
        with c[1]:
            cutoff = inactive_filter_ui("year")
        df = keep_active(df, "year", cutoff)
        this_year = date.today().year

        years = sorted(df["year"].unique(), reverse=True)
        if years:
            year = st.selectbox("År", years, index=0, key="year_pick")
            partial = year == this_year
            doy = df["date_completed"].dt.dayofyear
            cutoff_doy = doy[df["year"] == year].max() if partial else 366
            cur = df.loc[(df["year"] == year) & (doy <= cutoff_doy)]
            prev = year - 1 if (year - 1) in years else None
            before = df.loc[(df["year"] == prev) & (doy <= cutoff_doy)] if prev else df.iloc[0:0]
            st.subheader(f"År {year}" + (f" – hittil (t.o.m. {cur['date'].max():%d.%m})" if partial else ""))
            SeasonalReviewComponent.render_kpis(cur, before, str(prev) if prev else None, partial)
            SeasonalReviewComponent.render_insights(cur, before, str(prev) if prev else None, partial, unit="år")
            with st.expander("Per rolle", expanded=False):
                SeasonalReviewComponent.render_role_table(cur, before)
            st.divider()

        st.markdown("### Totalt per år")
        tot = df.groupby(["year", "role"])[metric].sum().reset_index()
        fig = px.bar(tot, x=tot["year"].astype(str), y=metric, color="role", color_discrete_map=ROLE_COLORS,
                     category_orders={"role": ROLES}, labels={metric: METRIC_LABELS[metric], "x": "", "role": "Rolle"})
        st.plotly_chart(fig, width="stretch", key="year_totals")

        st.markdown("### Snitt per person per år")
        pp = per_person(df, "year")
        avg = pp.groupby(["year", "role"]).agg(snitt=(metric, "mean"), personer=("person", "nunique")).reset_index()
        fig = px.bar(avg, x=avg["year"].astype(str), y="snitt", color="role", barmode="group",
                     color_discrete_map=ROLE_COLORS, category_orders={"role": ROLES},
                     text=avg["snitt"].round(0).astype(int), hover_data=["personer"],
                     labels={"snitt": f"Snitt {METRIC_LABELS[metric].lower()}", "x": "", "role": "Rolle"})
        fig.update_traces(textposition="outside")
        st.plotly_chart(fig, width="stretch", key="year_avg")

        st.markdown("### Kumulativt gjennom året")
        m = df.assign(month=df["date_completed"].dt.month).groupby(["year", "month"])[metric].sum()
        m = m.groupby(level=0).cumsum().reset_index()
        fig = go.Figure()
        for y in sorted(m["year"].unique()):
            x = m.loc[m["year"] == y]
            fig.add_trace(go.Scatter(x=x["month"], y=x[metric], name=str(y), mode="lines+markers",
                                     line={"width": 3.5 if y == this_year else 1.5}))
        fig.update_layout(xaxis={"tickvals": list(range(1, 13)),
                                 "ticktext": ["jan", "feb", "mar", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "des"]},
                          yaxis_title=METRIC_LABELS[metric], hovermode="x unified")
        st.plotly_chart(fig, width="stretch", key="year_cumulative")

        st.markdown("### Prosjekter per år")
        agg = df.groupby(["year", "prosjekt"])[metric].sum().reset_index()
        fig = px.bar(agg, x=agg["year"].astype(str), y=metric, color="prosjekt",
                     labels={metric: METRIC_LABELS[metric], "x": "", "prosjekt": "Prosjekt"})
        st.plotly_chart(fig, width="stretch", key="year_projects")


# ───────────────────────── individ ─────────────────────────
class IndividualReviewComponent:
    def __init__(self):
        self.df_all = load_review_data()

    def render_page(self, from_date: date, to_date: date):
        roles = [r for r in st.session_state.get("role", ROLES) if r in ROLES] or ROLES
        df = self.df_all.loc[(self.df_all["date"] >= from_date) & (self.df_all["date"] <= to_date)]
        st.caption(f"Periode {from_date:%d.%m.%Y} – {to_date:%d.%m.%Y} (velg i sidepanelet). "
                   "Viser alle aktive medlemmer i Buk.cash, også de uten registreringer i perioden. "
                   "Rolle er dagens rolle, samme som i Buk.cash → Medlemmer.")
        pp = member_stats(df, self.df_all, roles)
        c = st.columns(4)
        c[0].metric("Aktive medlemmer", len(pp))
        c[1].metric("Har jobbet", int((pp["n"] > 0).sum()))
        c[2].metric("Ikke jobbet", int((pp["n"] == 0).sum()))
        c[3].metric("Opptjent", nok(pp["cost"].sum()))
        f = st.columns([3, 2, 2])
        show = f[0].segmented_control("Vis", ["alle", "jobbet", "ikke"], default="alle", key="ind_show",
                                      format_func={"alle": "Alle", "jobbet": "Har jobbet",
                                                   "ikke": "Ikke jobbet"}.get) or "alle"
        max_h = f[1].number_input("Maks timer (0 = ingen grense)", 0, 1000, 0, step=5, key="ind_max_h")
        q = f[2].text_input("Søk etter navn", key="ind_search")
        if show == "jobbet":
            pp = pp.loc[pp["n"] > 0]
        elif show == "ikke":
            pp = pp.loc[pp["n"] == 0]
        if max_h:
            pp = pp.loc[pp["hours_worked"] <= max_h]
        if q:
            pp = pp.loc[pp["name"].str.contains(q, case=False, na=False)]
        st.markdown(f"**{len(pp)}** vises")
        pp["role"] = pp["role"].map(ROLE_LABELS)
        pp = pp.sort_values(["cost", "name"], ascending=[False, True])
        st.dataframe(
            pp[["name", "role", "hours_worked", "cost", "saturdays", "n", "last_date"]],
            width="stretch", hide_index=True,
            column_config={
                "name": "Navn", "role": "Rolle",
                "hours_worked": st.column_config.NumberColumn("Timer", format="%.1f"),
                "cost": st.column_config.NumberColumn("Opptjent", format="%.0f kr"),
                "saturdays": st.column_config.NumberColumn("Lørdager", help="Antall ulike lørdager med registrering i perioden"),
                "n": "Registreringer",
                "last_date": st.column_config.DateColumn("Sist registrert", format="DD.MM.YYYY",
                                                         help="Siste registrering noensinne"),
            },
        )
