-- =====================================================================
-- Jobbfordeling – databaseskjema (Supabase / PostgreSQL 15+)
--
-- Kjør hele filen i Supabase SQL Editor på et tomt prosjekt.
--
-- Medlemmer, roller og påmeldinger hentes live fra buk.cash og lagres IKKE her.
-- Kolonner som heter `user_id` / `work_request_id` er id-er fra buk.cash (uuid),
-- og har derfor ingen fremmednøkkel.
--
-- Tilgang: kun innloggede brukere som står i `admin` (matchet på e-post) kan lese
-- og skrive. Alt annet stoppes av Row Level Security.
-- =====================================================================

CREATE TYPE member_role AS ENUM ('genf', 'hjelpementor', 'mentor');


-- ---------------------------------------------------------------------
-- Admins: de som får logge inn og fordele
-- ---------------------------------------------------------------------
CREATE TABLE admin (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    email      text        NOT NULL UNIQUE CHECK (email = lower(email)),
    name       text        NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Admin-id for innlogget bruker (NULL hvis ikke admin)
CREATE FUNCTION current_admin_id() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT id FROM admin WHERE email = lower(auth.jwt() ->> 'email')
$$;

CREATE FUNCTION is_admin() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT current_admin_id() IS NOT NULL
$$;

-- Bare e-poster i admin-tabellen kan registrere seg (gjelder også direkte kall mot Supabase Auth)
CREATE FUNCTION only_admins_can_sign_up() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM admin WHERE email = lower(NEW.email)) THEN
        RAISE EXCEPTION 'E-posten % har ikke tilgang', NEW.email;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER only_admins_can_sign_up
    BEFORE INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION only_admins_can_sign_up();

CREATE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql SET search_path = public AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;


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
    updated_by       uuid        DEFAULT current_admin_id() REFERENCES admin (id) ON DELETE SET NULL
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
    allocated_at    timestamptz,                               -- sist fordelt / endret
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
    -- Utsatt, så to jobber kan bytte navn i samme lagring
    CONSTRAINT sub_job_name_unique UNIQUE (work_request_id, name) DEFERRABLE INITIALLY DEFERRED,
    UNIQUE (work_request_id, id)                               -- mål for sammensatt FK under
);

CREATE TABLE sub_job_assignment (
    work_request_id uuid        NOT NULL REFERENCES saturday_event (work_request_id) ON DELETE CASCADE,
    user_id         uuid        NOT NULL,                      -- buk.cash profil-id
    sub_job_id      uuid,                                      -- NULL = påmeldt, men ikke fordelt
    assigned_at     timestamptz NOT NULL DEFAULT now(),
    assigned_by     uuid        DEFAULT current_admin_id() REFERENCES admin (id) ON DELETE SET NULL,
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
    -- Kun låste planer teller i køen, og låste planer kan ikke endres
    locked_at  timestamptz,
    locked_by  uuid        REFERENCES admin (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid        DEFAULT current_admin_id() REFERENCES admin (id) ON DELETE SET NULL,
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
    assigned_by uuid        DEFAULT current_admin_id() REFERENCES admin (id) ON DELETE SET NULL,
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
CREATE VIEW shift_queue_stats WITH (security_invoker = true) AS
SELECT a.user_id,
       count(*)::integer AS locked_shifts,
       max(s.shift_date) AS last_shift_date
FROM shift_assignment a
JOIN shift s      ON s.id = a.shift_id
JOIN shift_plan p ON p.id = s.plan_id
WHERE p.locked_at IS NOT NULL
GROUP BY a.user_id;


-- =====================================================================
-- Funksjoner for lagring i én transaksjon (kalles som RPC fra appen).
-- SECURITY INVOKER: RLS gjelder som vanlig.
-- =====================================================================

-- Lagrer under-jobbene for en lørdag. Jobber som ikke er med i listen slettes.
CREATE FUNCTION save_sub_jobs(p_work_request_id uuid, p_title text, p_event_date date, p_jobs jsonb)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    INSERT INTO saturday_event (work_request_id, title, event_date)
    VALUES (p_work_request_id, p_title, p_event_date)
    ON CONFLICT (work_request_id) DO UPDATE SET title = excluded.title, event_date = excluded.event_date;

    DELETE FROM sub_job
    WHERE work_request_id = p_work_request_id
      AND id NOT IN (SELECT (j ->> 'id')::uuid FROM jsonb_array_elements(p_jobs) j);

    INSERT INTO sub_job (id, work_request_id, name, n_genf, n_hjelpementor, n_mentor, sort_order)
    SELECT j.id, p_work_request_id, btrim(j.name), j.n_genf, j.n_hjelpementor, j.n_mentor, j.ord
    FROM ROWS FROM (
        jsonb_to_recordset(p_jobs) AS (id uuid, name text, n_genf integer, n_hjelpementor integer, n_mentor integer)
    ) WITH ORDINALITY AS j(id, name, n_genf, n_hjelpementor, n_mentor, ord)
    ON CONFLICT (id) DO UPDATE SET
        name = excluded.name, n_genf = excluded.n_genf, n_hjelpementor = excluded.n_hjelpementor,
        n_mentor = excluded.n_mentor, sort_order = excluded.sort_order;
END;
$$;

-- Erstatter hele fordelingen for en lørdag. p_assignments: [{user_id, sub_job_id|null}]
CREATE FUNCTION save_saturday_assignments(p_work_request_id uuid, p_assignments jsonb)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    DELETE FROM sub_job_assignment WHERE work_request_id = p_work_request_id;
    INSERT INTO sub_job_assignment (work_request_id, user_id, sub_job_id)
    SELECT p_work_request_id, a.user_id, a.sub_job_id
    FROM jsonb_to_recordset(p_assignments) AS a(user_id uuid, sub_job_id uuid);
    UPDATE saturday_event SET allocated_at = now(), allocated_by = current_admin_id()
    WHERE work_request_id = p_work_request_id;
END;
$$;

CREATE FUNCTION assert_plan_unlocked(p_plan_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM shift_plan WHERE id = p_plan_id AND locked_at IS NOT NULL) THEN
        RAISE EXCEPTION 'Planen er låst' USING ERRCODE = 'check_violation';
    END IF;
END;
$$;

-- Lagrer skiftene i en plan. Skift som ikke er med i listen slettes.
CREATE FUNCTION save_shifts(p_plan_id uuid, p_shifts jsonb)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    PERFORM assert_plan_unlocked(p_plan_id);

    DELETE FROM shift
    WHERE plan_id = p_plan_id
      AND id NOT IN (SELECT (s ->> 'id')::uuid FROM jsonb_array_elements(p_shifts) s);

    INSERT INTO shift (id, plan_id, shift_date, start_time, end_time, name, n_genf, n_hjelpementor, n_mentor)
    SELECT s.id, p_plan_id, s.shift_date, s.start_time, s.end_time, btrim(s.name), s.n_genf, s.n_hjelpementor, s.n_mentor
    FROM jsonb_to_recordset(p_shifts) AS s(
        id uuid, shift_date date, start_time time, end_time time, name text,
        n_genf integer, n_hjelpementor integer, n_mentor integer)
    ON CONFLICT (id) DO UPDATE SET
        shift_date = excluded.shift_date, start_time = excluded.start_time, end_time = excluded.end_time,
        name = excluded.name, n_genf = excluded.n_genf, n_hjelpementor = excluded.n_hjelpementor,
        n_mentor = excluded.n_mentor;
END;
$$;

-- Erstatter hele fordelingen i en plan. p_assignments: [{shift_id, user_id, role}]
CREATE FUNCTION save_shift_assignments(p_plan_id uuid, p_assignments jsonb)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    PERFORM assert_plan_unlocked(p_plan_id);

    DELETE FROM shift_assignment WHERE shift_id IN (SELECT id FROM shift WHERE plan_id = p_plan_id);
    INSERT INTO shift_assignment (shift_id, user_id, role)
    SELECT a.shift_id, a.user_id, a.role
    FROM jsonb_to_recordset(p_assignments) AS a(shift_id uuid, user_id uuid, role member_role)
    WHERE a.shift_id IN (SELECT id FROM shift WHERE plan_id = p_plan_id);
END;
$$;

CREATE FUNCTION set_plan_unavailable(p_plan_id uuid, p_user_ids uuid[])
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    DELETE FROM plan_unavailable WHERE plan_id = p_plan_id;
    INSERT INTO plan_unavailable (plan_id, user_id)
    SELECT p_plan_id, u FROM unnest(p_user_ids) AS u ON CONFLICT DO NOTHING;
END;
$$;

-- Legger nye medlemmer inn i køen. Overskriver aldri en eksisterende justering, så to
-- admins som åpner køen samtidig ikke kan flytte noen.  p_rows: [{user_id, queue_adjustment}]
CREATE FUNCTION init_queue_adjustments(p_rows jsonb)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
BEGIN
    INSERT INTO member_settings (user_id, queue_adjustment)
    SELECT r.user_id, r.queue_adjustment
    FROM jsonb_to_recordset(p_rows) AS r(user_id uuid, queue_adjustment integer)
    ON CONFLICT (user_id) DO UPDATE SET queue_adjustment = excluded.queue_adjustment
    WHERE member_settings.queue_adjustment IS NULL;
END;
$$;


-- =====================================================================
-- Row Level Security: kun admins
-- =====================================================================
ALTER TABLE admin              ENABLE ROW LEVEL SECURITY;
ALTER TABLE member_settings    ENABLE ROW LEVEL SECURITY;
ALTER TABLE saturday_event     ENABLE ROW LEVEL SECURITY;
ALTER TABLE sub_job            ENABLE ROW LEVEL SECURITY;
ALTER TABLE sub_job_assignment ENABLE ROW LEVEL SECURITY;
ALTER TABLE shift_plan         ENABLE ROW LEVEL SECURITY;
ALTER TABLE shift              ENABLE ROW LEVEL SECURITY;
ALTER TABLE shift_assignment   ENABLE ROW LEVEL SECURITY;
ALTER TABLE plan_unavailable   ENABLE ROW LEVEL SECURITY;

-- Admin-listen vedlikeholdes i Supabase-dashboardet; appen kan bare lese den
CREATE POLICY admin_read ON admin FOR SELECT TO authenticated USING (is_admin());

CREATE POLICY admin_all ON member_settings    FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON saturday_event     FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON sub_job            FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON sub_job_assignment FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON shift_plan         FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON shift              FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON shift_assignment   FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());
CREATE POLICY admin_all ON plan_unavailable   FOR ALL TO authenticated USING (is_admin()) WITH CHECK (is_admin());

-- Innloggede får tabelltilgang (RLS over bestemmer hva de faktisk ser).
-- Ingen tilgang for anonyme (anon-nøkkelen er offentlig).
GRANT USAGE ON SCHEMA public TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated;
REVOKE ALL ON ALL TABLES    IN SCHEMA public FROM anon;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM anon, public;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO authenticated;
