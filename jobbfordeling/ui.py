"""Felles UI-hjelpere."""
from __future__ import annotations

from datetime import date
from io import BytesIO

import pandas as pd
import streamlit as st

from allocator import ROLE_LABELS, ROLES, Slot

WEEKDAYS = ["man", "tir", "ons", "tor", "fre", "lør", "søn"]

NEEDS_COLUMNS = {
    "n_genf": st.column_config.NumberColumn("Gen-F", min_value=0, step=1, default=0),
    "n_hjelpementor": st.column_config.NumberColumn("Hjelpementor", min_value=0, step=1, default=0),
    "n_mentor": st.column_config.NumberColumn("Mentor", min_value=0, step=1, default=0),
}


def fmt_date(iso: str | date | None) -> str:
    if not iso:
        return ""
    d = pd.Timestamp(iso).date()
    return f"{WEEKDAYS[d.weekday()]} {d:%d.%m.%Y}"


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)


def empty_table(columns: list[str]) -> pd.DataFrame:
    """Tom tabell med riktige typer, så tallkolonnene fungerer i data_editor."""
    df = pd.DataFrame({c: pd.Series(dtype="object") for c in columns})
    for col in ("n_genf", "n_hjelpementor", "n_mentor"):
        if col in df:
            df[col] = df[col].astype("Int64")
    return df


def clean_needs(df: pd.DataFrame) -> pd.DataFrame:
    """Rydder rader fra data_editor: dropper rader uten navn og fyller tomme tall."""
    df = df.copy()
    df["name"] = df["name"].fillna("").astype(str).str.strip()
    df = df[df["name"] != ""]
    for col in ("n_genf", "n_hjelpementor", "n_mentor"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).clip(lower=0).astype(int)
    return df


def to_slots(df: pd.DataFrame) -> list[Slot]:
    return [
        Slot(
            id=r["id"],
            name=r["name"],
            needs={role: int(r[f"n_{role}"]) for role in ROLES},
            date=r.get("date"),
        )
        for r in df.to_dict("records")
    ]


def role_counts(people: pd.DataFrame) -> str:
    counts = people["group"].value_counts()
    return " · ".join(f"{role_label(r)} {int(counts.get(r, 0))}" for r in ROLES)


def xlsx_download(sheets: dict[str, pd.DataFrame], filename: str, key: str) -> None:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name[:31], index=False)
    st.download_button(
        "⬇️ Last ned Excel", buffer.getvalue(), file_name=f"{filename}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=key,
    )


def bump(key: str) -> None:
    """Øker en versjonsteller slik at data_editor-er leses inn på nytt etter lagring."""
    st.session_state[key] = st.session_state.get(key, 0) + 1
