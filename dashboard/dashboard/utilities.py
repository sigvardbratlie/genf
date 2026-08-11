import streamlit as st
from datetime import date, datetime, timedelta
import logging
#from components import get_bigquery_module

logger = logging.getLogger(__name__)

def pick_start_dates():
    today = datetime.today().date()
    month = today.month
    year = today.year
    start_date = datetime(year=year, month=month-1, day=1).date()
    end_date = datetime(year=year, month=month, day=1).date()
    return start_date, end_date

def init():
    start_date, end_date = pick_start_dates()
    st.session_state.setdefault("dates", (start_date, end_date))
    st.session_state.setdefault("role", ["GEN-F", "Hjelpementor", "Mentor"])
    st.session_state.setdefault("season", "25/26")
    #st.session_state.setdefault("rates", get_bigquery_module().load_rates().to_dict(orient="records"))

def ensure_max_date_range():
    if st.session_state.dates:
        to_date = date.fromisoformat(st.session_state.dates[1]) if isinstance(st.session_state.dates[1], str) else st.session_state.dates[1]
        from_date = date.fromisoformat(st.session_state.dates[0]) if isinstance(st.session_state.dates[0], str) else st.session_state.dates[0]
        if to_date - from_date > timedelta(days=90):
                st.warning("Du har valgt en periode på mer enn 90 dager. Vennligst velg en kortere periode for å unngå ytelsesproblemer. ")
                #st.session_state.dates = (from_date, (from_date + timedelta(days=89)).isoformat())
                #st.rerun()

@st.dialog("Change dates")
def change_dates_dialog(msg : str):
    st.write(msg)
    dates = st.date_input("Select Date Range",
                                        value=st.session_state.dates if isinstance(st.session_state.dates, tuple) and all(st.session_state.dates) else (None, None),
                                        min_value="2022-01-01",
                                        max_value=datetime.today().date()+timedelta(days=30),
                                        )
    if len(dates) == 2 and dates[1]>=dates[0]:
            submit = st.button("Submit")
            if submit:
                st.session_state.dates = dates
                st.success(f"Dates updated to: {dates[0]} - {dates[1]}")
                st.session_state.show_date_dialog = False
                st.rerun()
    else:
        if len(dates) != 2:
            st.error("Please select both start and end dates.")
        elif dates[1]<dates[0]:
            st.error("End date must be after start date.")
        else:
            st.error("Invalid date selection.")



