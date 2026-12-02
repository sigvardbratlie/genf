# /// script
# requires-python = ">=3.11"
# dependencies = ["google-cloud-bigquery>=3.40", "requests>=2.32"]
# ///
"""Buk.cash -> BigQuery sync.

    Buk.cash RPC  ──►  raw.users     (upsert, beholder brukere som er fjernet i Buk.cash)
                  ──►  raw.job_logs  (fullt speil fra SYNC_FROM, inkl. sletting)
                  ──►  raw.hours     (MERGE: insert/update, og delete for rader >= SYNC_FROM
                                      som ikke lenger finnes i Buk.cash)
                  ──►  admin.sync_log (én rad per kjøring)

raw.hours før SYNC_FROM er historikk fra gammelt system og røres aldri.

Konfig (env, ellers dashboard/.streamlit/secrets.toml lokalt):
    BUKCASH_API_KEY, SUPABASE_URL, SUPABASE_ANON_KEY, GCP_SA_KEY (JSON-streng)

Kjør:  uv run dashboard/scripts/sync_bukcash.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path

import requests
from google.cloud import bigquery
from google.oauth2 import service_account

PROJECT = "genf-446213"
SYNC_FROM = date(2026, 1, 1)  # Buk.cash tok over fra gammelt system
PAGE_SIZE = 1000              # PostgREST max-rows
MAX_PAGES = 100               # sikring mot evig løkke
MIN_KEEP_RATIO = 0.9          # avbryt hvis API gir < 90 % av radene vi har fra før

T_USERS = f"{PROJECT}.raw.users"
T_USERS_STG = f"{PROJECT}.raw.users_staging"
T_JOB_LOGS = f"{PROJECT}.raw.job_logs"
T_HOURS = f"{PROJECT}.raw.hours"
T_SYNC_LOG = f"{PROJECT}.admin.sync_log"

log = logging.getLogger("sync_bukcash")

F = bigquery.SchemaField
JOB_LOGS_SCHEMA = [
    F("id", "STRING", mode="REQUIRED"),
    F("work_request_id", "STRING"),
    F("worker_id", "STRING"),
    F("work_type", "STRING"),
    F("work_type_id", "STRING"),
    F("work_type_display_name", "STRING"),
    F("activity_id", "STRING"),
    F("activity_name", "STRING"),
    F("date_completed", "INTEGER"),  # epoch-sekunder (UTC midnatt), som før
    F("hours_worked", "FLOAT"),
    F("units_completed", "INTEGER"),
    F("comments", "STRING"),
    F("rating", "FLOAT"),
    F("created_at", "STRING"),
    F("organization_id", "STRING"),
    F("work_leader", "STRING"),
    F("hourly_rate", "FLOAT"),
    F("unit_rate", "FLOAT"),
    F("reviewed", "STRING"),
    F("worker_first_name", "STRING"),
    F("worker_last_name", "STRING"),
]
SYNC_LOG_SCHEMA = [
    F("run_at", "TIMESTAMP"),
    F("status", "STRING"),
    F("trigger", "STRING"),
    F("n_users", "INTEGER"),
    F("n_job_logs", "INTEGER"),
    F("hours_inserted", "INTEGER"),
    F("hours_updated", "INTEGER"),
    F("hours_deleted", "INTEGER"),
    F("hours_unknown_role", "INTEGER"),
    F("message", "STRING"),
]


# ───────────────────────── config ─────────────────────────
def load_config() -> dict:
    cfg = {
        "api_key": os.getenv("BUKCASH_API_KEY"),
        "url": os.getenv("SUPABASE_URL"),
        "anon": os.getenv("SUPABASE_ANON_KEY"),
        "sa": json.loads(os.environ["GCP_SA_KEY"]) if os.getenv("GCP_SA_KEY") else None,
    }
    secrets = Path(__file__).resolve().parents[1] / ".streamlit" / "secrets.toml"
    if not all(cfg.values()) and secrets.exists():
        s = tomllib.loads(secrets.read_text())
        cfg["api_key"] = cfg["api_key"] or s["supabase"]["API_KEY"]
        cfg["url"] = cfg["url"] or s["supabase"]["SUPABASE_URL"]
        cfg["anon"] = cfg["anon"] or s["supabase"]["SUPABASE_ANON_KEY"]
        cfg["sa"] = cfg["sa"] or dict(s["gcp_service_account"])
    missing = [k for k, v in cfg.items() if not v]
    if missing:
        sys.exit(f"Mangler konfig: {missing}")
    return cfg


# ───────────────────────── Buk.cash ─────────────────────────
def rpc_all(cfg: dict, fn: str, params: dict) -> list[dict]:
    """Kall en RPC og paginer forbi 1000-raders-taket. Sortert på id for stabil paginering."""
    url = f"{cfg['url']}/rest/v1/rpc/{fn}"
    headers = {
        "apikey": cfg["anon"],
        "Authorization": f"Bearer {cfg['anon']}",
        "Content-Type": "application/json",
    }
    rows: list[dict] = []
    for page in range(MAX_PAGES):
        r = requests.post(
            url,
            params={"order": "id", "limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
            headers=headers,
            json={"p_api_key": cfg["api_key"], **params},
            timeout=60,
        )
        r.raise_for_status()
        batch = r.json()
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
    else:
        raise RuntimeError(f"{fn}: mer enn {MAX_PAGES} sider – paginering virker ikke som forventet")
    ids = [x["id"] for x in rows]
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"{fn}: duplikate id-er ved paginering ({len(ids) - len(set(ids))})")
    return rows


def current_role(dob: str | None, today: date) -> str:
    """Samme regel som dashboardet (DatabaseModule.apply_current_role)."""
    if not dob:
        return "unknown"
    b = date.fromisoformat(dob[:10])
    season_end = today.year + 1 if today.month >= 8 else today.year
    diff = season_end - b.year
    if diff < 14:
        return "u13"
    if diff <= 16:
        return "genf"
    if diff <= 18:
        return "hjelpementor"
    return "mentor"


# ───────────────────────── coercion ─────────────────────────
def coerce(rows: list[dict], schema: list[bigquery.SchemaField]) -> list[dict]:
    out = []
    for row in rows:
        rec = {}
        for f in schema:
            v = row.get(f.name)
            if v is None or v == "":
                rec[f.name] = None
            elif f.field_type == "STRING":
                rec[f.name] = str(v)
            elif f.field_type == "INTEGER":
                rec[f.name] = int(float(v))
            elif f.field_type == "FLOAT":
                rec[f.name] = float(v)
            else:
                rec[f.name] = v
        out.append(rec)
    return out


def epoch(d: str) -> int:
    return int(datetime.fromisoformat(d[:10]).replace(tzinfo=timezone.utc).timestamp())


# ───────────────────────── SQL ─────────────────────────
HOURS_SOURCE = f"""
  SELECT
    j.id, j.worker_id, j.work_type, j.work_type_id, j.work_leader, j.comments,
    j.hours_worked, j.units_completed,
    TIMESTAMP_SECONDS(j.date_completed) AS date_completed,
    TRIM(CONCAT(IFNULL(j.worker_first_name, ''), ' ', IFNULL(j.worker_last_name, ''))) AS worker_name,
    u.email, u.bank_account_number,
    TIMESTAMP(SAFE.PARSE_DATE('%Y-%m-%d', SUBSTR(u.date_of_birth, 1, 10))) AS date_of_birth,
    IF(EXTRACT(MONTH FROM TIMESTAMP_SECONDS(j.date_completed)) >= 8,
       FORMAT('%02d/%02d', MOD(EXTRACT(YEAR FROM TIMESTAMP_SECONDS(j.date_completed)), 100),
                           MOD(EXTRACT(YEAR FROM TIMESTAMP_SECONDS(j.date_completed)) + 1, 100)),
       FORMAT('%02d/%02d', MOD(EXTRACT(YEAR FROM TIMESTAMP_SECONDS(j.date_completed)) - 1, 100),
                           MOD(EXTRACT(YEAR FROM TIMESTAMP_SECONDS(j.date_completed)), 100))) AS season,
    -- Rolle etter alder i sesongen (sesongens sluttår - fødselsår), som i dashboardet.
    -- Uten fødselsdato: Buk.cash sin age_category, ellers 'unknown' (kost 0 i registrations.seasons).
    CASE
      WHEN SAFE.PARSE_DATE('%Y-%m-%d', SUBSTR(u.date_of_birth, 1, 10)) IS NULL THEN
        CASE u.age_category WHEN 'O18' THEN 'mentor' WHEN 'U18' THEN 'hjelpementor'
                            WHEN 'U16' THEN 'genf' ELSE 'unknown' END
      ELSE (
        SELECT CASE WHEN d < 14 THEN 'u13' WHEN d <= 16 THEN 'genf'
                    WHEN d <= 18 THEN 'hjelpementor' ELSE 'mentor' END
        FROM UNNEST([
          (EXTRACT(YEAR FROM TIMESTAMP_SECONDS(j.date_completed))
             + IF(EXTRACT(MONTH FROM TIMESTAMP_SECONDS(j.date_completed)) >= 8, 1, 0))
          - EXTRACT(YEAR FROM SAFE.PARSE_DATE('%Y-%m-%d', SUBSTR(u.date_of_birth, 1, 10)))
        ]) AS d)
    END AS role
  FROM `{T_JOB_LOGS}` j
  LEFT JOIN `{T_USERS}` u ON u.id = j.worker_id
"""

HOURS_COLS = ["id", "worker_id", "work_type", "work_type_id", "work_leader", "comments",
              "hours_worked", "units_completed", "date_completed", "worker_name", "email",
              "bank_account_number", "date_of_birth", "season", "role"]

USER_COLS = ["id", "user_id", "first_name", "last_name", "phone", "role", "availability_notes",
             "created_at", "updated_at", "organization_id", "monthly_goal", "date_of_birth",
             "age_category", "bank_account_number", "custom_id", "email"]


def changed(cols: list[str]) -> str:
    return " OR ".join(f"T.{c} IS DISTINCT FROM S.{c}" for c in cols)


def preview_sql() -> str:
    upd_cols = [c for c in HOURS_COLS if c not in ("id", "role")]
    return f"""
    WITH S AS ({HOURS_SOURCE}),
         T AS (SELECT * FROM `{T_HOURS}`)
    SELECT
      (SELECT COUNT(*) FROM S LEFT JOIN T USING (id) WHERE T.id IS NULL) AS inserted,
      (SELECT COUNT(*) FROM S JOIN T ON T.id = S.id
        WHERE {changed(upd_cols)} OR (IFNULL(T.role, 'unknown') = 'unknown' AND S.role != 'unknown')) AS updated,
      (SELECT COUNT(*) FROM T LEFT JOIN S USING (id)
        WHERE S.id IS NULL AND T.date_completed >= TIMESTAMP('{SYNC_FROM}')) AS deleted,
      (SELECT COUNT(*) FROM S WHERE role = 'unknown') AS unknown_role
    """


def users_merge_sql() -> str:
    user_upd = [c for c in USER_COLS if c != "id"]
    return f"""
    MERGE `{T_USERS}` T
    USING `{T_USERS_STG}` S ON T.id = S.id
    WHEN MATCHED THEN UPDATE SET {", ".join(f"{c} = S.{c}" for c in user_upd)}
    WHEN NOT MATCHED THEN INSERT ({", ".join(USER_COLS)})
      VALUES ({", ".join(f"S.{c}" for c in USER_COLS)})
    """


def hours_merge_sql() -> str:
    upd_cols = [c for c in HOURS_COLS if c not in ("id", "role")]
    return f"""
    MERGE `{T_HOURS}` T
    USING ({HOURS_SOURCE}) S ON T.id = S.id
    WHEN MATCHED AND ({changed(upd_cols)} OR (IFNULL(T.role, 'unknown') = 'unknown' AND S.role != 'unknown')) THEN
      UPDATE SET {", ".join(f"{c} = S.{c}" for c in upd_cols)},
        -- Rolle settes ved insert og endres bare hvis den var ukjent, så historisk kost ikke flytter seg.
        role = IF(IFNULL(T.role, 'unknown') = 'unknown', S.role, T.role)
    WHEN NOT MATCHED THEN INSERT ({", ".join(HOURS_COLS)})
      VALUES ({", ".join(f"S.{c}" for c in HOURS_COLS)})
    WHEN NOT MATCHED BY SOURCE AND T.date_completed >= TIMESTAMP('{SYNC_FROM}') THEN DELETE
    """


VERIFY_SQL = f"""
WITH j AS (
  SELECT FORMAT_TIMESTAMP('%Y-%m', TIMESTAMP_SECONDS(date_completed)) m, COUNT(*) n, ROUND(SUM(hours_worked), 2) h
  FROM `{T_JOB_LOGS}` GROUP BY m),
h AS (
  SELECT FORMAT_TIMESTAMP('%Y-%m', date_completed) m, COUNT(*) n, ROUND(SUM(hours_worked), 2) h
  FROM `{T_HOURS}` WHERE date_completed >= TIMESTAMP('{SYNC_FROM}') GROUP BY m)
SELECT COALESCE(j.m, h.m) m, j.n jn, h.n hn, j.h jh, h.h hh
FROM j FULL JOIN h USING (m)
WHERE j.n IS DISTINCT FROM h.n OR j.h IS DISTINCT FROM h.h
ORDER BY m
"""


# ───────────────────────── main ─────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="Hent og vis hva som ville endret seg, uten å skrive")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    cfg = load_config()
    bq = bigquery.Client(project=PROJECT,
                         credentials=service_account.Credentials.from_service_account_info(cfg["sa"]))
    trigger = os.getenv("GITHUB_EVENT_NAME", "manual")
    stats: dict = {"status": "failed", "trigger": trigger}

    try:
        # 1) Hent
        today = date.today()
        profiles = [p for p in rpc_all(cfg, "get_profiles_with_api_key", {}) if p.get("role") != "parent"]
        for p in profiles:
            p["role"] = current_role(p.get("date_of_birth"), today)
        logs = rpc_all(cfg, "get_job_logs_with_api_key",
                       {"p_from_date": SYNC_FROM.isoformat(), "p_to_date": None})
        for r in logs:
            r["date_completed"] = epoch(r["date_completed"])
        unknown_fields = set().union(*(r.keys() for r in logs)) - {f.name for f in JOB_LOGS_SCHEMA} if logs else set()
        if unknown_fields:
            log.warning("Nye felter fra API som ikke lagres: %s", sorted(unknown_fields))
        stats |= {"n_users": len(profiles), "n_job_logs": len(logs)}
        log.info("Hentet %d profiler og %d job logs fra Buk.cash", len(profiles), len(logs))

        # 2) Sikring mot å tømme tabellen hvis API-et svarer delvis
        existing = list(bq.query(f"SELECT COUNT(*) FROM `{T_JOB_LOGS}`").result())[0][0]
        if logs and existing and len(logs) < MIN_KEEP_RATIO * existing:
            raise RuntimeError(f"API ga {len(logs)} job logs, men BigQuery har {existing}. Avbryter.")
        if not logs:
            raise RuntimeError("API ga 0 job logs. Avbryter.")

        if args.dry_run:
            log.info("DRY RUN: ingen skriving. job_logs: %d i BQ -> %d fra API.", existing, len(logs))
            return

        # 3) Last: users -> staging, job_logs -> fullt speil (eget skjema)
        users_schema = bq.get_table(T_USERS).schema
        bq.load_table_from_json(
            coerce(profiles, users_schema), T_USERS_STG,
            job_config=bigquery.LoadJobConfig(schema=users_schema, write_disposition="WRITE_TRUNCATE"),
        ).result()
        bq.load_table_from_json(
            coerce(logs, JOB_LOGS_SCHEMA), T_JOB_LOGS,
            job_config=bigquery.LoadJobConfig(schema=JOB_LOGS_SCHEMA, write_disposition="WRITE_TRUNCATE"),
        ).result()

        # 4) users først (hours trenger fødselsdato/e-post), så tell og kjør hours-MERGE.
        #    Én MERGE-setning er atomisk; feiler den, er raw.hours uendret.
        bq.query(users_merge_sql()).result()
        p = dict(list(bq.query(preview_sql()).result())[0].items())
        bq.query(hours_merge_sql()).result()
        p_after_unknown = list(bq.query(
            f"SELECT COUNT(*) FROM `{T_HOURS}` WHERE date_completed >= TIMESTAMP('{SYNC_FROM}') "
            f"AND IFNULL(role, 'unknown') = 'unknown'").result())[0][0]
        stats |= {"hours_inserted": p["inserted"], "hours_updated": p["updated"],
                  "hours_deleted": p["deleted"], "hours_unknown_role": p_after_unknown}
        log.info("raw.hours: %d nye, %d oppdatert, %d slettet. %d rader med ukjent rolle (kost 0).",
                 p["inserted"], p["updated"], p["deleted"], p_after_unknown)

        # 5) Verifiser: hours (>= SYNC_FROM) skal matche job_logs per måned
        diff = [dict(r.items()) for r in bq.query(VERIFY_SQL).result()]
        if diff:
            raise RuntimeError(f"Avvik mellom job_logs og hours etter sync: {diff}")
        stats["status"] = "ok"
        log.info("Verifisert: raw.hours matcher raw.job_logs for alle måneder fra %s.", SYNC_FROM)

    except Exception as e:
        stats["message"] = str(e)[:1000]
        log.exception("Sync feilet")
        raise
    finally:
        if not args.dry_run:
            try:
                bq.load_table_from_json([{
                    "run_at": datetime.now(timezone.utc).isoformat(),
                    **{f.name: stats.get(f.name) for f in SYNC_LOG_SCHEMA if f.name != "run_at"},
                }], T_SYNC_LOG, job_config=bigquery.LoadJobConfig(
                    schema=SYNC_LOG_SCHEMA, write_disposition="WRITE_APPEND")).result()
            except Exception:
                log.exception("Kunne ikke skrive sync_log")


if __name__ == "__main__":
    main()
