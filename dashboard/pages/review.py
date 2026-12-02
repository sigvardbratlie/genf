import logging
from datetime import date

import streamlit as st

from dashboard import init, render_sync_status
from components import (
    SidebarComponent, SeasonalReviewComponent, AnnualReviewComponent, IndividualReviewComponent,
)

logger = logging.getLogger(__name__)
init()
SidebarComponent().sidebar_setup(disable_seasonpicker=True, disable_datepicker=False, disable_custom_datepicker=True)

st.title("Review")
render_sync_status()


def _as_date(d) -> date:
    return date.fromisoformat(d) if isinstance(d, str) else d


def _safe(render, what: str):
    try:
        render()
    except Exception as e:
        st.error(f"Feil ved innlasting av {what}: {e}")
        logger.error(f"Feil ved innlasting av {what}", exc_info=True)


tabs = st.tabs(["Sesong", "År", "Individuell"])
with tabs[0]:
    _safe(lambda: SeasonalReviewComponent().render_page(), "sesonggjennomgangen")
with tabs[1]:
    _safe(lambda: AnnualReviewComponent().render_page(), "årsgjennomgangen")
with tabs[2]:
    d0, d1 = (_as_date(d) for d in st.session_state.dates)
    _safe(lambda: IndividualReviewComponent().render_page(d0, d1), "individuell gjennomgang")
