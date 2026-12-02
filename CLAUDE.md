# GENF – arbeidsregler for Claude

## Git
- Aldri jobb direkte på `main`. Ny endring = ny branch fra `origin/main` (`feature/…`, `fix/…`).
- Commit og push etter hvert logiske steg (`git push -u origin <branch>`), slik at arbeidet
  alltid kan plukkes opp fra en annen maskin/session.
- Ikke slett branches som ikke er merget. Uferdig arbeid ligger på egne branches
  (f.eks. `feature/job-allocator`).

## Hemmeligheter (repoet er PUBLIC)
- Aldri nøkler, tokens eller notebook-output med credentials i git.
- Dashboard: `dashboard/.streamlit/secrets.toml` (gitignored). CI: GitHub Actions secrets.
- Eneste eksterne API: Buk.cash Supabase-RPC (`get_*_with_api_key`). Kun `API_KEY` er hemmelig;
  `SUPABASE_URL` og anon-nøkkel er offentlige.

## Datapipeline
- `dashboard/scripts/sync_bukcash.py` (kjøres av `.github/workflows/sync-bukcash.yml`):
  Buk.cash → `raw.users` (upsert) → `raw.job_logs` (fullt speil fra 2026-01-01) → `raw.hours` (MERGE).
- `raw.hours` før 2026-01-01 er historikk fra gammelt system og skal aldri overskrives.
- Dashboardet er read-only mot BigQuery; ingen ETL i Streamlit.
