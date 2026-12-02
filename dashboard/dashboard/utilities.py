import streamlit as st
from datetime import date, datetime, timedelta
import logging
#from components import get_bigquery_module

logger = logging.getLogger(__name__)

ROLES = ["genf", "hjelpementor", "mentor"]
FIRST_SEASON_START_YEAR = 2022


def season_of(d: date) -> str:
    """Sesong går 1. august – 31. juli, f.eks. '26/27'."""
    y = d.year if d.month >= 8 else d.year - 1
    return f"{y % 100:02d}/{(y + 1) % 100:02d}"


def current_season() -> str:
    return season_of(date.today())


def season_options() -> list[str]:
    """Alle sesonger fra 22/23 til nåværende, nyeste først."""
    start_year = int("20" + current_season()[:2])
    return [f"{y % 100:02d}/{(y + 1) % 100:02d}" for y in range(start_year, FIRST_SEASON_START_YEAR - 1, -1)]


def season_dates(season: str) -> tuple[date, date]:
    y1 = int("20" + season[:2])
    start, end = date(y1, 8, 1), date(y1 + 1, 7, 31)
    return start, min(end, date.today())


def pick_start_dates():
    """Forrige hele måned (fungerer også i januar)."""
    first_this_month = date.today().replace(day=1)
    start_date = (first_this_month - timedelta(days=1)).replace(day=1)
    return start_date, first_this_month

def init():
    start_date, end_date = pick_start_dates()
    st.session_state.setdefault("dates", (start_date, end_date))
    st.session_state.setdefault("role", list(ROLES))
    st.session_state.setdefault("season", current_season())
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


@st.cache_data(ttl=300, show_spinner=False)
def _last_sync() -> dict | None:
    from components import get_bigquery_module
    try:
        rows = get_bigquery_module().client.query(
            "SELECT run_at, status, hours_inserted, hours_deleted, message "
            "FROM `genf-446213.admin.sync_log` ORDER BY run_at DESC LIMIT 1"
        ).result()
        rows = [dict(r.items()) for r in rows]
        return rows[0] if rows else None
    except Exception as e:
        logger.warning(f"Kunne ikke lese sync_log: {e}")
        return None


def render_sync_status():
    """Viser når data sist ble synket fra Buk.cash, og lar brukeren tømme cachen."""
    last = _last_sync()
    cols = st.columns([4, 1])
    with cols[0]:
        if last is None:
            st.caption("Ingen synk-logg funnet ennå.")
        else:
            ts = last["run_at"].astimezone().strftime("%d.%m.%Y kl. %H:%M")
            if last["status"] == "ok":
                st.caption(f"✅ Data synket fra Buk.cash {ts} · synkes automatisk hver natt "
                           f"([kjør manuelt](https://github.com/sigvardbratlie/genf/actions/workflows/sync-bukcash.yml))")
            else:
                st.error(f"Siste synk {ts} feilet: {last.get('message') or 'ukjent feil'}")
    with cols[1]:
        if st.button("Last inn på nytt", icon="🔄", help="Tømmer cache og henter ferske data fra BigQuery"):
            st.cache_data.clear()
            st.rerun()

