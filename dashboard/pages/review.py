import streamlit as st
from dashboard import init
from components import SeasonalReviewComponent,SidebarComponent, AnnualReviewComponent
from components import get_bigquery_module
import logging
logger = logging.getLogger(__name__)
init()

SidebarComponent().sidebar_setup(disable_seasonpicker=True,disable_datepicker=False, disable_custom_datepicker=True)

if "rates" not in st.session_state or st.session_state.rates is None:
    st.session_state.rates = get_bigquery_module().load_rates().to_dict(orient="records")

sync_data = st.button("Synkroniser data", icon="🔄")
if sync_data:
    bq = get_bigquery_module()
    try:
        bq.transfer_to_hours()
        st.success("Data synkronisert!")
    except Exception as e:
        st.error(f"Det skjedde en feil under synkronisering av data: {e}")
        logger.error(f"Feil under synkronisering av data: {e}", exc_info=True)

tabs = st.tabs(["Sesong", "År","Individuell"])
with tabs[0]:
    st.title("Sesonggjennomgang")
    try:
        SeasonalReviewComponent().render_page()
    except Exception as e:
        st.error(f"Det skjedde en feil under innlastning av sesonggjennomgangen: {e}")
        logger.error(f"Feil under innlastning av sesonggjennomgangen: {e}", exc_info=True)

    

with tabs[1]:
    st.title("Årsgjennomgang")
    try:
        AnnualReviewComponent().render_page()
    except Exception as e:
        st.error(f"Det skjedde en feil under innlastning av årsgjennomgangen: {e}")
        logger.error(f"Feil under innlastning av årsgjennomgangen: {e}", exc_info=True)

with tabs[2]:

    st.title("Individuell gjennomgang")
    bq = get_bigquery_module()
    #st.info(f'{st.session_state.dates}')
    df = bq.load_registrations(from_date=st.session_state.dates[0].isoformat(), to_date=st.session_state.dates[1].isoformat())
    roles = st.session_state.get("role", [])
    df = df.loc[df["role"].isin(roles)].copy() if roles else df.copy()
    dfg = df.groupby(['worker_id', 'worker_name']).agg({'hours_worked': 'sum',
                                                        'cost': 'sum'}).reset_index().sort_values(by="hours_worked", ascending=True)
    
    st.dataframe(dfg.loc[:,["worker_name","hours_worked","cost"]], use_container_width=True)
    