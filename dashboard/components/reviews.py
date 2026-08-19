import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from typing import Literal
import uuid

from components import get_bigquery_module

import logging

logger = logging.getLogger(__name__)


class SeasonBase:
    def __init__(self):
        self.bq = get_bigquery_module()
        self.df = self._load_registrations()

        self.camp_rates = self.bq.load_camp_rates()
        self.rates = self._prepare_rates()

        self.filter_inactive_bool = False
        self.filter_value = 500

    def _load_registrations(self) -> pd.DataFrame:
        df = self.bq.load_registrations()
        df["gruppe"] = df["work_type"].apply(self.bq.mk_gruppe)
        df["prosjekt"] = df["work_type"].apply(self.bq.mk_prosjekt)
        return df

    def _get_camp_price_season(self, sesong: str, u18: bool = True) -> float:
        prefix = "u" if u18 else "o"
        try:
            y1, y2 = [int("20" + p) for p in sesong.split("/")]
        except Exception:
            return 0.0
        y1_price = self.camp_rates.loc[self.camp_rates["year"] == y1, f"{prefix}18_nc"].sum()
        y2_price = self.camp_rates.loc[
            self.camp_rates["year"] == y2, [f"{prefix}18_pc", f"{prefix}18_sc"]
        ].sum().sum()
        return float(y1_price + y2_price)

    def _calc_camp_cost(self, role : str, season : str | None= None) -> int:
        if not season:
            season = self.bq.get_current_season()

        year = int("20" + season.split("/")[1])

        if year not in self.camp_rates["year"].values:
            logger.warning(f"Camp rates for year {year} not found in camp_rates DataFrame.")
            return None

        n_camps = 3

        if role == "genf":
            return self.camp_rates.loc[self.camp_rates["year"] == year, "u16"].values[0] * n_camps
        elif role == "hjelpementor":
            return self.camp_rates.loc[self.camp_rates["year"] == year, "u18"].values[0] * n_camps
        elif role == "mentor":
            return self.camp_rates.loc[self.camp_rates["year"] == year, "o18"].values[0] * n_camps
        else:
            logger.warning(f"Unknown role '{role}' for camp cost calculation.")
            return None

    def _prepare_rates(self) -> pd.DataFrame:
        raw = st.session_state.get("rates")
        if not raw:
            return pd.DataFrame()
        df = pd.DataFrame(raw) if isinstance(raw, list) else raw.copy()
        if "season" in df.columns and "sesong" not in df.columns:
            df = df.rename(columns={"season": "sesong"})
        df["camp_u16"] = df["sesong"].apply(lambda x: self._calc_camp_cost("u16", x))
        df["camp_u18"] = df["sesong"].apply(lambda x: self._calc_camp_cost("u18", x))
        df["camp_o18"] = df["sesong"].apply(lambda x: self._calc_camp_cost("o18", x))
        return df

    def _filter_by_role(self, df: pd.DataFrame) -> pd.DataFrame:
        roles = st.session_state.get("role", [])
        return df.loc[df["role"].isin(roles)].copy() if roles else df.copy()

    def _filter_inactive(self):
        prefix = self.__class__.__name__
        self.filter_inactive_bool = st.toggle(
            "Filter Inactive Members",
            key=f"{prefix}_filter_inactive",
        )
        if self.filter_inactive_bool:
            self.filter_value = st.slider(
                "Cut-off for Inactive Members (NOK)",
                min_value=0, max_value=3000, value=500, step=100,
                key=f"{prefix}_filter_value",
            )
            st.markdown(
                f"Medlemmer som har jobbet for mindre enn {self.filter_value} kr "
                "i løpet av en sesong regnes som inaktive."
            )
        else:
            self.filter_value = 0

    def _apply_inactive_filter(self, data: pd.DataFrame) -> pd.DataFrame:
        if self.filter_inactive_bool and self.filter_value > 0:
            return data.loc[data["cost"] > self.filter_value].copy()
        return data.copy()

    def render_individual_distributions(self, data: pd.DataFrame, color_by: str = "season"):
        type = st.radio(
            "Vis fordeling av:",
            options=["cost", "hours_worked"],
            format_func=lambda x: "Opptjent beløp (NOK)" if x == "cost" else "Arbeidede timer",
            key=f"{self.__class__.__name__}_dist_type"
        )
        period_label = "sesong" if color_by == "season" else "år"
        label = "opptjente beløp" if type == "cost" else "arbeidede timer"
        st.markdown(f"## Fordeling av individuelle {label} per {period_label}")
        # cols = st.columns(2)
        # cols[0].metric(f"Antall individer", data["worker_name"].nunique())
        # cols[1].metric(f"Gjennomsnittlig {label}", f"{int(data[type].mean()):,} NOK")
        fig = px.histogram(data, x=type, nbins=50, color=color_by, barmode="overlay", opacity=0.6)
        st.plotly_chart(fig, use_container_width=True, key=f"{self.__class__.__name__}_dist_{type}")

    def _build_stacked_cost_fig(self, df: pd.DataFrame, x_col: str, group_col: str) -> go.Figure:
        df_agg = df.groupby([x_col, group_col]).agg({"cost": "sum"}).reset_index()
        x_order = [str(x) for x in sorted(df_agg[x_col].dropna().unique(), key=str)]
        fig = go.Figure()
        for group in sorted(df_agg[group_col].dropna().unique()):
            d = df_agg[df_agg[group_col] == group]
            fig.add_trace(go.Bar(x=d[x_col].astype(str), y=d["cost"], name=group, offsetgroup="earned"))
        fig.update_layout(
            barmode="stack", yaxis_title="NOK",
            xaxis={"categoryorder": "array", "categoryarray": x_order},
        )
        return fig

    def _render_cost_vs_goal(self, summary_df: pd.DataFrame, x_col: str, key: str):
        fig = go.Figure()
        fig.add_trace(go.Bar(x=summary_df[x_col].astype(str), y=summary_df["goal"], name="Mål", marker_color="indianred"))
        fig.add_trace(go.Bar(x=summary_df[x_col].astype(str), y=summary_df["cost"], name="Opptjent", marker_color="lightsalmon"))
        st.plotly_chart(fig, use_container_width=True, key=key)

    def render_avg_per_period_per_role(self, data: pd.DataFrame, period_col: str):
        period_label = "År" if period_col == "year" else "Sesong"
        st.markdown(f"## Gjennomsnitt per {period_label} per Rolle")
        st.markdown(f"Gjennomsnittlig opptjent beløp og arbeidede timer per person, fordelt på {period_label.lower()} og rolle.")

        metric = st.selectbox(
            "Vis gjennomsnitt av:",
            options=["cost", "hours_worked"],
            format_func=lambda x: "Opptjent beløp (NOK)" if x == "cost" else "Arbeidede timer",
            key=f"{self.__class__.__name__}_avg_metric",
        )

        avg_data = (
            data.groupby([period_col, "role"])
            .agg(avg=(metric, "mean"), count=("worker_name", "count"))
            .reset_index()
            .rename(columns={"avg": f"avg_{metric}"})
            .sort_values(period_col, key=lambda s: s.astype(str))
        )

        fig = px.bar(
            avg_data,
            x=avg_data[period_col].astype(str),
            y=f"avg_{metric}",
            color="role",
            barmode="group",
            text=avg_data[f"avg_{metric}"].round(0).astype(int),
            labels={
                f"avg_{metric}": "Gjennomsnitt opptjent (NOK)" if metric == "cost" else "Gjennomsnitt timer",
                "x": period_label,
                "role": "Rolle",
            },
        )
        fig.update_traces(textposition="outside")
        st.plotly_chart(fig, use_container_width=True, key=f"{self.__class__.__name__}_avg_per_{period_col}_role")

        with st.expander("Vis talldata"):
            display = avg_data.copy()
            display[f"avg_{metric}"] = display[f"avg_{metric}"].round(1)
            display.columns = [period_label, "Rolle", f"Snitt {'NOK' if metric == 'cost' else 'timer'}", "Antall"]
            st.dataframe(display, use_container_width=True, hide_index=True)

    def create_season_data(self,df :  pd.DataFrame):
        r = self.bq.get_season_count()
        
        avg_data = df.groupby(["season","role"]).agg({"cost" : "sum"}).reset_index()
        comb = pd.merge(avg_data, r, on=["season","role"], how="left").fillna(0)
        comb = comb.loc[comb["role"].isin(["genf"]), :]
        comb["avg_cost_per_person"] = comb["cost"] / comb["count"]
        comb["camp_cost"] = comb.apply(lambda row: self._calc_camp_cost(row["role"], row["season"]), axis=1)
        comb["total_camp_cost"] = comb["count"] * comb["camp_cost"]
        return comb
    
    
    def render_avg_per_period_genf_only(self, data: pd.DataFrame):
        comb = self.create_season_data(data)
        
        st.markdown(f"## Gjennomsnitt per Sesong for Genf og Hjelpementorer")
        
        fig = px.bar(
            comb,
            x=comb["season"].astype(str),
            y="avg_cost_per_person",
            color="role",
            barmode="group",
            text=comb["avg_cost_per_person"].round(0).astype(int),
            labels={
                "avg_cost_per_person": "Gjennomsnitt opptjent (NOK)",
                "x": "Sesong",
                "role": "Rolle",
            },
        )
        fig.update_traces(textposition="outside")
        st.plotly_chart(fig, use_container_width=True, key=f"{self.__class__.__name__}_avg_per_season_role")



class SeasonalReviewComponent(SeasonBase):
    def __init__(self):
        super().__init__()

    def _prepare_bar_data(self, data: pd.DataFrame) -> pd.DataFrame:
        bar_data = self._apply_inactive_filter(data)
        bar_data["goal"] = 0.0
        if self.rates.empty:
            return bar_data
        for season in self.rates["sesong"].unique():
            row = self.rates.loc[self.rates["sesong"] == season]
            if row.empty:
                continue
            u18_mask = bar_data["role"].isin(["genf", "hjelpementor"]) & (bar_data["season"] == season)
            o18_mask = (bar_data["role"] == "mentor") & (bar_data["season"] == season)
            #bar_data.loc[u18_mask, "goal"] = row["camp_u18"].values[0]
            #bar_data.loc[o18_mask, "goal"] = row["camp_o18"].values[0]
        return bar_data

    def render_active_members(self, bar_data: pd.DataFrame):
        st.markdown("## Opptjent vs Mål per Sesong")
        st.markdown("Sammenligning av opptjent beløp mot målbeløp per sesong")
        bar_season = bar_data.groupby("season").agg({"cost": "sum", "goal": "sum"}).reset_index()
        self._render_cost_vs_goal(bar_season, "season", "seasonal_active_members")
        st.markdown("Viser kun oppnåelse av camp-kostnader for de som har jobbet i løpet av sesongen, ikke faktiske camp-deltakere.")
        st.info("**NB**: Husk å huk av for roller i sidebar. Viser alle roller 'by default'", icon="⚙️")

    def render_gruppe_stack(self, df: pd.DataFrame):
        st.markdown("## Kostnadsfordeling per Gruppe per Sesong")
        st.markdown("Totale kostnader per sesong, fordelt på arbeidsgruppe.")
        fig = self._build_stacked_cost_fig(df, "season", "gruppe")
        st.plotly_chart(fig, use_container_width=True, key="seasonal_gruppe_stack")

    def render_prosjekt_stack(self, df: pd.DataFrame):
        st.markdown("## Kostnadsfordeling per Prosjekt per Sesong")
        st.markdown("Totale kostnader per sesong, fordelt på prosjekt.")
        fig = self._build_stacked_cost_fig(df, "season", "prosjekt")
        st.plotly_chart(fig, use_container_width=True, key="seasonal_prosjekt_stack")

    def render_goal(self, bar_data: pd.DataFrame):
        if "goal" not in bar_data.columns:
            st.warning("Mangler 'goal'-kolonne — kjør render_page for å beregne mål.")
            return
        data = bar_data.copy()
        data["difference"] = data["goal"] - data["cost"]
        st.markdown("## Histogram av Avvik fra Mål per Individ")
        st.markdown("Viser fordelingen av hvor mye hvert individ har tjent i forhold til sitt målbeløp.")
        hue = st.selectbox("Farge etter:", options=["role", "season"], index=0)
        fig = px.histogram(data, x="difference", nbins=50, color=hue, barmode="overlay", opacity=0.6)
        st.plotly_chart(fig, use_container_width=True, key="seasonal_goal_hist")

    def render_active_per_role(self, data: pd.DataFrame, active_threshold: int = 1000):
        st.markdown("## Aktive vs Registrerte Medlemmer per Rolle")
        if len(st.session_state.get("role", [])) < 3:
            st.warning("Velg alle roller i sidepanelet for å se denne visualiseringen.")
            return

        n_members = self.bq.run_query(
            "SELECT season, genf AS n_genf, hjelpementor AS n_hjelpementor, mentor AS n_mentor "
            "FROM members.seasonal_count"
        )
        active = (
            data.loc[data["cost"] > active_threshold, ["worker_name", "season", "role"]]
            .groupby(["role", "season"])
            .agg({"worker_name": "count"})
            .reset_index()
            .rename(columns={"worker_name": "active_members"})
        )
        registered_long = n_members.melt(
            id_vars="season",
            value_vars=["n_genf", "n_hjelpementor", "n_mentor"],
            var_name="role",
            value_name="registered_members",
        )
        registered_long["role"] = registered_long["role"].str.replace("n_", "", regex=False)
        result = registered_long.merge(active, on=["role", "season"], how="left").sort_values("season")

        season_order = sorted(result["season"].dropna().unique(), key=str)
        active_pivot = active.pivot(index="season", columns="role", values="active_members").fillna(0).reindex(season_order).reset_index()
        registered_pivot = result.pivot(index="season", columns="role", values="registered_members").fillna(0).reindex(season_order).reset_index()

        colors = {"genf": "#5DADE2", "hjelpementor": "#58D68D", "mentor": "#F8B739"}
        fig = go.Figure()
        for role in ["genf", "hjelpementor", "mentor"]:
            if role in active_pivot.columns:
                fig.add_trace(go.Bar(
                    x=active_pivot["season"], y=active_pivot[role],
                    name=f"Aktiv {role}", offsetgroup="active",
                    marker_color=colors[role], opacity=0.6,
                ))
            if role in registered_pivot.columns:
                fig.add_trace(go.Bar(
                    x=registered_pivot["season"], y=registered_pivot[role],
                    name=f"Registrert {role}", offsetgroup="registered",
                    marker_color=colors[role], opacity=1.0,
                ))
        fig.update_layout(barmode="stack")
        st.plotly_chart(fig, use_container_width=True, key="seasonal_active_per_role")

    def render_genf_goal_comparison(self, data: pd.DataFrame):
        st.markdown("## Opptjent vs Mål for Genf og Hjelpementorer")
        current_season = self.bq.get_current_season()

        comb = self.create_season_data(data)
        st.dataframe(comb)
        cost_current_season = comb.loc[comb["season"] == self.bq.get_current_season(), "avg_cost_per_person"].values[0] if not comb.loc[comb["season"] == self.bq.get_current_season(), "avg_cost_per_person"].empty else 0
        total_camp_cost_current_season = comb.loc[comb["season"] == self.bq.get_current_season(), "total_camp_cost"].values[0] if not comb.loc[comb["season"] == self.bq.get_current_season(), "total_camp_cost"].empty else 0
        st.write(cost_current_season, total_camp_cost_current_season, current_season)
        st.metric(label="Total Opptjent vs Mål Ratio", 
                  value=f"{cost_current_season / total_camp_cost_current_season:.2%}" if total_camp_cost_current_season > 0 else "N/A", 
                 # delta=f"{cost_current_season:,.0f} NOK / {total_camp_cost_current_season:,.0f} NOK"
                  )
        key = f"{self.__class__.__name__}_genf_goal_comparison"
        fig = go.Figure()
        fig.add_trace(go.Bar(x=comb["season"].astype(str), y=comb["total_camp_cost"], name="Mål", marker_color="indianred"))
        fig.add_trace(go.Bar(x=comb["season"].astype(str), y=comb["cost"], name="Opptjent", marker_color="lightsalmon"))
        st.plotly_chart(fig, use_container_width=True, key=key)

    def render_page(self):
        if self.rates.empty:
            st.error("Rater ikke tilgjengelige (st.session_state.rates mangler).")
            return

        df = self._filter_by_role(self.df)
        data = (
            df.groupby(["worker_name", "season", "role"])
            .agg({"cost": "sum", "hours_worked": "sum"})
            .reset_index()
        )

        self._filter_inactive()
        bar_data = self._prepare_bar_data(data)

        active_workers = bar_data[["worker_name", "season"]].drop_duplicates()
        df_active = df.merge(active_workers, on=["worker_name", "season"], how="inner")

        #self.render_avg_per_period_per_role(bar_data, "season")
        self.render_avg_per_period_genf_only(df)
        st.divider()
        #self.render_active_members(bar_data)
        self.render_genf_goal_comparison(df)
        st.divider()
        self.render_gruppe_stack(df_active)
        st.divider()
        self.render_prosjekt_stack(df_active)
        st.divider()
        #self.render_individual_distributions(bar_data, "cost")
        #st.divider()
        self.render_individual_distributions(bar_data,)
        st.divider()
        self.render_goal(bar_data)
        st.divider()
        self.render_active_per_role(bar_data)

        df["month"] = df["date_completed"].dt.month_name()
        month_order = {"August" : 1, "September" : 2, "October" : 3, "November" : 4, "December" : 5, "January" : 6, "February" : 7, "March" : 8, "April" : 9, "May" : 10, "June" : 11, "July" : 12}
        df_month = df.groupby(["month","season"]).agg({"hours_worked": "sum", "cost": "sum"}).reset_index()
        df_month["month"] = pd.Categorical(df_month["month"], categories=month_order.keys(), ordered=True)
        df_month = df_month.sort_values("month")
        df_month = df_month.loc[df_month["month"] != "July", :]
        fig_month = px.line(df_month, x="month", y="cost" , markers=True, color="season", labels={"cost": "Opptjent Beløp (NOK)", "hours_worked": "Arbeidede Timer"})
        st.plotly_chart(fig_month, use_container_width=True)

        #st.dataframe(df)

        season = st.selectbox("Velg sesong", options=sorted(df["season"].dropna().unique(), key=str,reverse = True), index=0)
        
        if season:
            df_season = df.loc[df["season"] == season, :].copy()
            st.markdown(f"## Detaljert Oversikt for Sesong {season}")

            # ===== bar per gruppe
            show_hours = st.toggle("Vis arbeidede timer", key="show_hours_toggle")
            fig = px.bar(
                df_season,
                x="gruppe",
                y="cost" if not show_hours else "hours_worked",
                color="prosjekt",
                #barmode="group",
            )
            st.plotly_chart(fig, use_container_width=True)


            dfg = df_season.groupby(["worker_name","role"]).agg({"cost": "sum", "hours_worked": "sum"}).reset_index()
            # ====== 
            type = st.radio(
                "Vis fordeling av:",
                options=["cost", "hours_worked"],
                format_func=lambda x: "Opptjent beløp (NOK)" if x == "cost" else "Arbeidede timer",
                key=f"{self.__class__.__name__}_dist_type_{season}_{str(uuid.uuid4())}"
            )
            label = "opptjente beløp" if type == "cost" else "arbeidede timer"
            st.markdown(f"## Fordeling av individuelle {label} per sesong {season}")
            cols = st.columns(2)
            cols[0].metric(f"Antall individer", dfg["worker_name"].nunique())
            cols[1].metric(f"Gjennomsnittlig {label}", f"{int(dfg[type].mean()):,} NOK")
            fig = px.histogram(dfg, x=type, nbins=50, color="role", barmode="overlay", opacity=0.6)
            st.plotly_chart(fig, use_container_width=True, key=f"{self.__class__.__name__}_dist_{type}_{season}_{str(uuid.uuid4())}")
            
            


class AnnualReviewComponent(SeasonBase):
    def __init__(self):
        super().__init__()
        self.members_count = self.bq.run_query("SELECT * FROM members.yearly_count")

    @staticmethod
    def _calc_year_ranges(year: int) -> tuple:
        return [year - 16, year - 14], [year - 18, year - 17]

    def _calc_n(self, year_range: list) -> int:
        return int(self.members_count.loc[
            (self.members_count["year"] >= year_range[0]) &
            (self.members_count["year"] <= year_range[1]),
            "members",
        ].sum())

    def _calc_cost_u18(self, year: int, year_range: list) -> int:
        n = self._calc_n(year_range)
        paske_sommer = n * self.camp_rates.loc[
            self.camp_rates["year"] == year, ["u18_pc", "u18_sc"]
        ].sum().sum()
        nyttaar = self._calc_n([i + 1 for i in year_range]) * self.camp_rates.loc[
            self.camp_rates["year"] == year, "u18_nc"
        ].sum()
        return int(paske_sommer + nyttaar)

    def _calc_cost_mentor(self, year: int, n: int = 50) -> int:
        return int(
            self.camp_rates.loc[
                self.camp_rates["year"] == year, ["o18_nc", "o18_sc", "o18_pc"]
            ].sum().sum() * n
        )

    def _build_camp_costs_df(self, year_from: int = 2023, year_to: int = 2026) -> pd.DataFrame:
        rows = {}
        for year in range(year_from, year_to):
            genf_range, hm_range = self._calc_year_ranges(year)
            genf = self._calc_cost_u18(year, genf_range)
            hm = self._calc_cost_u18(year, hm_range)
            mentor = self._calc_cost_mentor(year)
            rows[year] = {"genf": genf, "hjelpementor": hm, "mentor": mentor, "total": genf + hm + mentor}
        return pd.DataFrame.from_dict(rows, orient="index")

    def render_yearly_costs(self, df: pd.DataFrame):
        st.markdown("## Kostnadsfordeling per Gruppe per År")
        st.markdown(
            "Totale kostnader per år, fordelt på arbeidsgruppe, sammenlignet med beregnede camp-kostnader. "
            "Camp-kostnader kan skjules for å se fordelingen blant grupper mer tydelig."
        )
        hide_camp = st.toggle("Skjul Camp kostnader", key="yearly_hide_camp")

        df_year = df[df["year"] >= 2023]
        fig = self._build_stacked_cost_fig(df_year, "year", "gruppe")

        if not hide_camp:
            df_costs = self._build_camp_costs_df()
            roles = [r for r in ["genf", "hjelpementor", "mentor"] if r in df_costs.columns]
            fig.add_trace(go.Bar(
                x=df_costs.index.astype(str),
                y=df_costs[roles].sum(axis=1),
                name="Camp Costs", opacity=0.7, offsetgroup="camp",
            ))

        st.plotly_chart(fig, use_container_width=True, key="yearly_costs")
        st.markdown("NB: Viser kostnader som om alle registrerte medlemmer deltok på camp, uavhengig av faktisk deltakelse.")
        st.info("**NB**: Husk å huk av for roller i sidebar. Viser alle roller 'by default'", icon="⚙️")

    def render_prosjekt_stack(self, df: pd.DataFrame):
        st.markdown("## Kostnadsfordeling per Prosjekt per År")
        st.markdown("Totale kostnader per år, fordelt på prosjekt.")
        fig = self._build_stacked_cost_fig(df[df["year"] >= 2023], "year", "prosjekt")
        st.plotly_chart(fig, use_container_width=True, key="yearly_prosjekt_stack")

    def render_cost_vs_goal_yearly(self, df: pd.DataFrame):
        st.markdown("## Opptjent vs Mål per År")
        earned = df[df["year"] >= 2023].groupby("year").agg({"cost": "sum"}).reset_index()
        camp = self._build_camp_costs_df()
        camp.index.name = "year"
        camp_summary = camp[["total"]].rename(columns={"total": "goal"}).reset_index()
        summary = earned.merge(camp_summary, on="year", how="left")
        self._render_cost_vs_goal(summary, "year", "yearly_cost_vs_goal")
        st.markdown("NB: Camp-kostnader beregnet som om alle registrerte medlemmer deltok på camp.")
        st.info("**NB**: Husk å huk av for roller i sidebar. Viser alle roller 'by default'", icon="⚙️")

    def render_cumulative_costs(self, df: pd.DataFrame):
        st.markdown("## Kumulativ lønn")
        st.markdown("Viser medlemmene har jobbet måned for måned per år")
        df = df.copy()
        df["month"] = df["date_completed"].dt.month
        df["year"] = df["date_completed"].dt.year
        df_month = df.groupby(["year", "month"]).agg({"hours_worked": "sum", "cost": "sum"}).reset_index()
        df_month["cost"] = df_month.groupby("year")["cost"].cumsum()
        fig = go.Figure()
        for year in df_month["year"].unique():
            d = df_month[df_month["year"] == year]
            fig.add_trace(go.Scatter(x=d["month"], y=d["cost"], name=str(year), mode="lines"))
        st.plotly_chart(fig, use_container_width=True, key="yearly_cumulative")

    def render_page(self):
        self._filter_inactive()

        df = self._filter_by_role(self.df)
        df = df.copy()
        df["year"] = df["date_completed"].dt.year

        # Aggregate per person+year+role for per-person metrics
        data_per_year = (
            df.groupby(["worker_name", "year", "role"])
            .agg({"cost": "sum", "hours_worked": "sum"})
            .reset_index()
        )
        data_per_year = self._apply_inactive_filter(data_per_year)

        # Re-join to original df for date-based charts (filter out inactive workers)
        active_workers = data_per_year[["worker_name", "year"]].drop_duplicates()
        df_active = df.merge(active_workers, on=["worker_name", "year"], how="inner")

        self.render_avg_per_period_per_role(data_per_year, "year")
        st.divider()
        #self.render_cost_vs_goal_yearly(df_active)
        st.divider()
        #self.render_yearly_costs(df_active)
        st.divider()
        self.render_prosjekt_stack(df_active)
        st.divider()
        self.render_individual_distributions(data_per_year, "cost", color_by="year")
        st.divider()
        self.render_individual_distributions(data_per_year, "hours_worked", color_by="year")
        st.divider()
        self.render_cumulative_costs(df_active)


class IndividualReviewComponent:
    pass