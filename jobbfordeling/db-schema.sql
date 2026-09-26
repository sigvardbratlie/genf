-- =====================================================================
-- Jobbfordeling – databaseskjema (PostgreSQL 15+)
--
-- Medlemmer, roller og påmeldinger hentes live fra buk.cash og lagres IKKE her.
-- Kolonner som heter `user_id` / `work_request_id` er id-er fra buk.cash (uuid),
-- og har derfor ingen fremmednøkkel.
-- =====================================================================

CREATE TYPE member_role AS ENUM ('genf', 'hjelpementor', 'mentor');

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;


-- ---------------------------------------------------------------------
-- Admins: de som får logge inn og fordele
-- ---------------------------------------------------------------------
CREATE TABLE admin (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    email      text        NOT NULL UNIQUE CHECK (email = lower(email)),
    name       text        NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);


-- ---------------------------------------------------------------------
-- Lokal info per buk.cash-medlem
-- ---------------------------------------------------------------------
CREATE TABLE member_settings (
    user_id          uuid        PRIMARY KEY,                  -- buk.cash profil-id
    in_shift_queue   boolean     NOT NULL DEFAULT true,
    -- Justerer køplassen: køtall = låste skift + queue_adjustment.
    -- NULL = ikke lagt inn i køen ennå; settes ved første visning slik at nye
    -- medlemmer havner i inneværende runde uten å få ekstra skift.
    queue_adjustment integer,
    note             text,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    updated_by       uuid        REFERENCES admin (id) ON DELETE SET NULL
);

CREATE TRIGGER member_settings_updated_at
    BEFORE UPDATE ON member_settings
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();


-- ---------------------------------------------------------------------
-- Lørdagsjobb: én buk.cash-jobb delt opp i under-jobber
-- ---------------------------------------------------------------------
CREATE TABLE saturday_event (
    work_request_id uuid        PRIMARY KEY,                   -- buk.cash work_request id
    title           text        NOT NULL,
    event_date      date        NOT NULL,
    allocated_at    timestamptz,
    allocated_by    uuid        REFERENCES admin (id) ON DELETE SET NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX saturday_event_date_idx ON saturday_event (event_date DESC);

CREATE TRIGGER saturday_event_updated_at
    BEFORE UPDATE ON saturday_event
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE sub_job (
    id              uuid    PRIMARY KEY DEFAULT gen_random_uuid(),
    work_request_id uuid    NOT NULL REFERENCES saturday_event (work_request_id) ON DELETE CASCADE,
    name            text    NOT NULL CHECK (btrim(name) <> ''),
    n_genf          integer NOT NULL DEFAULT 0 CHECK (n_genf >= 0),
    n_hjelpementor  integer NOT NULL DEFAULT 0 CHECK (n_hjelpementor >= 0),
    n_mentor        integer NOT NULL DEFAULT 0 CHECK (n_mentor >= 0),
    sort_order      integer NOT NULL DEFAULT 0,
    UNIQUE (work_request_id, name),
    UNIQUE (work_request_id, id)                               -- mål for sammensatt FK under
);

CREATE TABLE sub_job_assignment (
    work_request_id uuid        NOT NULL REFERENCES saturday_event (work_request_id) ON DELETE CASCADE,
    user_id         uuid        NOT NULL,                      -- buk.cash profil-id
    sub_job_id      uuid,                                      -- NULL = påmeldt, men ikke fordelt
    assigned_at     timestamptz NOT NULL DEFAULT now(),
    assigned_by     uuid        REFERENCES admin (id) ON DELETE SET NULL,
    PRIMARY KEY (work_request_id, user_id),
    -- Under-jobben må tilhøre samme lørdag; slettes jobben blir personen "ikke fordelt"
    FOREIGN KEY (work_request_id, sub_job_id)
        REFERENCES sub_job (work_request_id, id) ON DELETE SET NULL (sub_job_id)
);


-- ---------------------------------------------------------------------
-- Skiftplan: skift for noen uker, fordelt fra køen
-- ---------------------------------------------------------------------
CREATE TABLE shift_plan (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    name       text        NOT NULL CHECK (btrim(name) <> ''),
    -- Kun låste planer teller i køen
    locked_at  timestamptz,
    locked_by  uuid        REFERENCES admin (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid        REFERENCES admin (id) ON DELETE SET NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER shift_plan_updated_at
    BEFORE UPDATE ON shift_plan
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE shift (
    id             uuid    PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_id        uuid    NOT NULL REFERENCES shift_plan (id) ON DELETE CASCADE,
    shift_date     date    NOT NULL,
    start_time     time,
    end_time       time,
    name           text    NOT NULL CHECK (btrim(name) <> ''),
    n_genf         integer NOT NULL DEFAULT 0 CHECK (n_genf >= 0),
    n_hjelpementor integer NOT NULL DEFAULT 0 CHECK (n_hjelpementor >= 0),
    n_mentor       integer NOT NULL DEFAULT 0 CHECK (n_mentor >= 0),
    CHECK (end_time IS NULL OR start_time IS NULL OR end_time > start_time)
);

CREATE INDEX shift_plan_date_idx ON shift (plan_id, shift_date);

CREATE TABLE shift_assignment (
    shift_id    uuid        NOT NULL REFERENCES shift (id) ON DELETE CASCADE,
    user_id     uuid        NOT NULL,                          -- buk.cash profil-id
    role        member_role NOT NULL,                          -- rollen personen hadde da skiftet ble fordelt
    assigned_at timestamptz NOT NULL DEFAULT now(),
    assigned_by uuid        REFERENCES admin (id) ON DELETE SET NULL,
    PRIMARY KEY (shift_id, user_id)
);

CREATE INDEX shift_assignment_user_idx ON shift_assignment (user_id);

-- Medlemmer som ikke kan trekkes i en gitt plan (ferie o.l.)
CREATE TABLE plan_unavailable (
    plan_id uuid NOT NULL REFERENCES shift_plan (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,                                     -- buk.cash profil-id
    PRIMARY KEY (plan_id, user_id)
);


-- ---------------------------------------------------------------------
-- Køgrunnlag: antall skift og siste skiftdato per medlem i låste planer.
-- Appen slår dette sammen med member_settings.queue_adjustment og sorterer på
-- (køtall, siste skiftdato, tilfeldig).
-- ---------------------------------------------------------------------
CREATE VIEW shift_queue_stats AS
SELECT a.user_id,
       count(*)          AS locked_shifts,
       max(s.shift_date) AS last_shift_date
FROM shift_assignment a
JOIN shift s      ON s.id = a.shift_id
JOIN shift_plan p ON p.id = s.plan_id
WHERE p.locked_at IS NOT NULL
GROUP BY a.user_id;
