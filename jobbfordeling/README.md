# Jobbfordeling

Standalone Streamlit-app som automatiserer fordeling av jobber.

- **Lørdagsjobb** – velg en jobb fra buk.cash, definer under-jobber (antall Gen-F / hjelpementor /
  mentor + kjønnskrav) og fordel de påmeldte tilfeldig. Flytt folk manuelt, kopier tekst til chat
  eller last ned Excel. Jobbene kan kopieres fra en tidligere lørdag.
- **Skiftplan** – lag skift for 3–4 uker (dato, tid, antall per rolle, kjønnskrav) og fordel fra køen.
- **Kø** – rettferdig rotasjon: færrest skift trekkes først, ved likt antall den som har ventet lengst,
  resten stokkes tilfeldig. Ingen får nytt skift før alle i rollen har hatt ett. Kun **låste** planer teller.
- **Brukere** – kjønn og hvem som er med i skiftkøen (finnes ikke i buk.cash, lagres lokalt).

Kjønnskrav per jobb/skift: `likegyldig`, `blandet` (jevnt gutter/jenter), `gutter`, `jenter`.

## Kjøre

```bash
uv sync
uv run streamlit run jobbfordeling/app.py
```

Supabase-nøkler leses fra `jobbfordeling/.streamlit/secrets.toml` (`[supabase]`), og faller tilbake
på `dashboard/.streamlit/secrets.toml` hvis den ikke finnes.

## Data

- Brukere, roller (fra fødselsdato, samme regel som dashboardet) og påmeldinger hentes live fra buk.cash.
- Alt annet lagres i SQLite: `jobbfordeling/data/jobbfordeling.db` (gitignored, overstyr med `JOBBFORDELING_DB`).
  Ta backup av denne filen – den inneholder køhistorikken.

## Tester

```bash
uv run --package jobbfordeling --with pytest pytest jobbfordeling/tests
```
