# Jobbfordeling

Webapp for GENF-admins (Next.js + Supabase) som automatiserer fordeling av jobber:

- **Lørdagsjobb** – velg en jobb fra buk.cash, del den i under-jobber (antall Gen-F / hjelpementor /
  mentor) og fordel de påmeldte tilfeldig. Flytt folk mellom jobbene, kopier tekst til chat eller last
  ned CSV. Jobbene kan kopieres fra en tidligere lørdag.
- **Skiftplan** – lag skift for noen uker (generator for f.eks. «hver lørdag i 4 uker»), marker hvem som
  ikke er tilgjengelige, og fordel fra køen. **Lås** planen når den er klar – først da teller den i køen.
- **Kø** – færrest skift trekkes først; ved likt antall den som har ventet lengst, resten stokkes
  tilfeldig. Ingen får nytt skift før alle i rollen har hatt ett, og ingen får to skift samme dag.
- **Brukere** – hvem som er med i skiftkøen, og notater.

Medlemmer, roller (fra fødselsdato, samme regel som dashboardet) og påmeldinger hentes live fra
buk.cash. Alt annet lagres i appens eget Supabase-prosjekt – skjemaet ligger i [`db-schema.sql`](db-schema.sql).

## Oppsett av Supabase (én gang)

1. Lag et nytt prosjekt (ikke buk.cash sitt) og kjør hele `db-schema.sql` i **SQL Editor**.
2. **Authentication → Sign In / Providers**: slå av «Allow new users to sign up».
3. **Authentication → URL Configuration**: sett *Site URL* til appens adresse (f.eks.
   `https://jobbfordeling.vercel.app`) og legg `http://localhost:3000/**` til under *Redirect URLs*.
4. **Authentication → Emails → Magic Link**: bytt lenken i malen til
   ```html
   <a href="{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=email">Logg inn</a>
   ```
   Da virker lenken også om den åpnes på en annen enhet enn den som ba om den, og den peker alltid
   tilbake til den adressen innloggingen startet fra (lokalt eller Vercel).
5. Legg til hver admin **begge** steder:
   - **Authentication → Users → Add user** (e-post, huk av «Auto Confirm User»)
   - SQL: `insert into admin (email, name) values ('navn@eksempel.no', 'Navn');`

## Kjøre lokalt

```bash
cp .env.example .env.local   # fyll inn verdiene
npm install
npm run dev
```

## Deploy (Vercel)

Importer repoet, sett **Root Directory** til `jobbfordeling` og legg inn miljøvariablene fra
`.env.example`. `BUKCASH_*` brukes bare på serveren og havner aldri i nettleseren.

## Kode

| Hvor | Hva |
| --- | --- |
| `src/lib/allocator.ts` | Fordelingslogikken (ren TypeScript, testet i `allocator.test.ts`) |
| `src/lib/bukcash.ts` | Henting fra buk.cash |
| `src/lib/members.ts` | Medlemmer + køberegning |
| `src/app/(app)/*/actions.ts` | Server actions – sjekker admin før alt annet |
| `db-schema.sql` | Tabeller, RLS (kun admins) og funksjoner som lagrer i én transaksjon |

```bash
npm test          # fordelingslogikken
npm run typecheck
npm run lint
```
