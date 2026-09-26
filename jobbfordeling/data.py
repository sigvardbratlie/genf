"""Henting av brukere og påmeldinger fra buk.cash (Supabase RPC), samme API som dashboardet."""
from __future__ import annotations

import tomllib
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
from supabase import create_client

from allocator import ROLES, Person
from db import Database

DASHBOARD_SECRETS = Path(__file__).resolve().parent.parent / "dashboard" / ".streamlit" / "secrets.toml"


def _supabase_secrets() -> dict:
    try:
        return dict(st.secrets["supabase"])
    except Exception:
        # Faller tilbake på dashboardets secrets, så man slipper å kopiere nøklene
        if DASHBOARD_SECRETS.exists():
            with DASHBOARD_SECRETS.open("rb") as f:
                return tomllib.load(f)["supabase"]
        raise RuntimeError("Fant ikke [supabase] i .streamlit/secrets.toml")


@st.cache_resource(show_spinner=False)
def _client():
    secrets = _supabase_secrets()
    return create_client(secrets["SUPABASE_URL"], secrets["SUPABASE_ANON_KEY"]), secrets["API_KEY"]


def _rpc(name: str, params: dict | None = None) -> list[dict]:
    client, api_key = _client()
    return client.rpc(name, {"p_api_key": api_key, **(params or {})}).execute().data or []


@st.cache_data(ttl=600, show_spinner="Henter brukere fra buk.cash …")
def fetch_profiles() -> pd.DataFrame:
    return pd.DataFrame(_rpc("get_profiles_with_api_key"))


@st.cache_data(ttl=300, show_spinner="Henter jobber fra buk.cash …")
def fetch_upcoming_work_requests(days_back: int = 7) -> list[dict]:
    # p_from_date filtrerer på created_at, så vi henter bredt og filtrerer på jobbdato selv
    data = _rpc("get_work_requests_with_api_key", {"p_from_date": (date.today() - timedelta(days=120)).isoformat()})
    cutoff = (date.today() - timedelta(days=days_back)).isoformat()
    upcoming = [r for r in data if (r.get("desired_start_date") or "") >= cutoff and r.get("status") != "cancelled"]
    return sorted(upcoming, key=lambda r: r["desired_start_date"])


@st.cache_data(ttl=120, show_spinner="Henter påmeldte …")
def fetch_applications(work_request_id: str) -> pd.DataFrame:
    return pd.DataFrame(
        _rpc("get_job_applications_with_api_key", {"p_work_request_id": work_request_id}),
        columns=["user_id", "user_first_name", "user_last_name", "user_email"],
    )


def current_role(birth_date) -> str:
    """Samme regel som `DatabaseModule.apply_current_role` i dashboardet."""
    if birth_date is None or pd.isna(birth_date):
        return "unknown"
    birth_date = pd.Timestamp(birth_date).date()
    today = date.today()
    if (today - birth_date).days / 365.25 < 13:
        return "u13"
    season_end = today.year + 1 if today.month >= 8 else today.year
    diff = season_end - birth_date.year
    if diff < 14:
        return "u13"
    if diff <= 16:
        return "genf"
    if diff <= 18:
        return "hjelpementor"
    return "mentor"


def load_members(db: Database) -> pd.DataFrame:
    """Aktive medlemmer (ikke foreldre/deaktiverte) med rolle og lokal kjønn/eksludering."""
    df = fetch_profiles()
    df = df[(df["role"] != "parent") & df["deactivated_at"].isna()].copy()
    df["name"] = (df["first_name"].fillna("") + " " + df["last_name"].fillna("")).str.strip()
    df["date_of_birth"] = pd.to_datetime(df["date_of_birth"], errors="coerce")
    df["group"] = df["date_of_birth"].apply(current_role)
    df["age"] = ((pd.Timestamp(datetime.now()) - df["date_of_birth"]).dt.days / 365.25).round(1)

    df = df.merge(db.get_user_meta(), left_on="id", right_on="user_id", how="left")
    df["gender"] = df["gender"].where(df["gender"].isin(["M", "K"]), None)
    df["excluded"] = df["excluded"].eq(1)
    df["note"] = df["note"].fillna("")
    return df[["id", "name", "group", "age", "gender", "excluded", "note", "phone", "email"]].sort_values("name")


def to_people(df: pd.DataFrame) -> list[Person]:
    return [Person(r.id, r.name, r.group, r.gender) for r in df.itertuples()]


def queue_state(db: Database, members: pd.DataFrame) -> pd.DataFrame:
    """Køen for skift: alle aktive i skift-rollene som ikke er ekskludert.

    Nye medlemmer legges inn med samme antall som den laveste i sin rolle, så de kommer
    med i inneværende runde uten å få ekstra skift for å "ta igjen" de andre.
    """
    pool = members[members["group"].isin(ROLES) & ~members["excluded"]].copy()
    stats = db.locked_shift_stats()
    bases = db.get_queue_bases()

    def shifts(uid: str) -> int:
        return stats.get(uid, (0, None))[0]

    new_bases = {}
    for group, ids in pool.groupby("group")["id"]:
        existing = [shifts(u) + bases[u] for u in ids if u in bases]
        start = min(existing) if existing else 0
        for u in ids:
            if u not in bases:
                new_bases[u] = start - shifts(u)
    if new_bases:
        db.set_queue_bases(new_bases)
        bases.update(new_bases)

    pool["shifts"] = pool["id"].map(shifts)
    pool["base_count"] = pool["id"].map(bases)
    pool["count"] = pool["shifts"] + pool["base_count"]
    pool["last_date"] = pool["id"].map(lambda u: stats.get(u, (0, None))[1] or "")
    return pool.sort_values(["group", "count", "last_date", "name"])
