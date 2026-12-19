-- Opt-in isolated schema for local evaluation. Apply once to a fresh test database.
BEGIN;
CREATE SCHEMA ascend_market;
REVOKE ALL ON SCHEMA ascend_market FROM PUBLIC;

CREATE TABLE ascend_market.skills (
    skill_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    display_name text NOT NULL CHECK (btrim(display_name) <> ''),
    canonical_key text NOT NULL UNIQUE CHECK (canonical_key = lower(btrim(canonical_key)))
);
-- One namespace for canonical names and reviewed aliases. No fuzzy auto-approval.
CREATE TABLE ascend_market.skill_aliases (
    alias text PRIMARY KEY CHECK (alias <> '' AND alias = lower(btrim(alias)) AND alias !~ '[[:space:]]{2,}'),
    skill_id bigint NOT NULL REFERENCES ascend_market.skills,
    approved_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (alias, skill_id)
);
ALTER TABLE ascend_market.skills ADD CONSTRAINT canonical_alias
    FOREIGN KEY (canonical_key, skill_id) REFERENCES ascend_market.skill_aliases(alias, skill_id)
    DEFERRABLE INITIALLY DEFERRED;

CREATE FUNCTION ascend_market.register_skill(label text, key text) RETURNS bigint
LANGUAGE plpgsql AS $body$
DECLARE new_id bigint;
BEGIN
    INSERT INTO ascend_market.skills (display_name, canonical_key)
        VALUES (label, key) RETURNING skill_id INTO new_id;
    INSERT INTO ascend_market.skill_aliases VALUES (key, new_id);
    RETURN new_id;
END
$body$;

SELECT ascend_market.register_skill('SQL','sql');
SELECT ascend_market.register_skill('PostgreSQL','postgresql');
INSERT INTO ascend_market.skill_aliases (alias,skill_id)
SELECT CASE canonical_key WHEN 'sql' THEN 'structured query language' ELSE 'postgres' END,
       skill_id FROM ascend_market.skills;

CREATE TABLE ascend_market.job_observations (
    job_id uuid PRIMARY KEY,
    source text NOT NULL,
    job_title text NOT NULL,
    posted_at timestamptz,
    state text NOT NULL CHECK (state IN ('complete','incomplete','unprocessed')),
    rejected integer NOT NULL CHECK (rejected >= 0),
    mentions jsonb NOT NULL CHECK (jsonb_typeof(mentions) = 'array'
        AND (state = 'complete' OR mentions = '[]'))
);
CREATE TABLE ascend_market.resume_observations (
    resume_version text PRIMARY KEY,
    extraction_version text NOT NULL,
    mentions jsonb NOT NULL CHECK (jsonb_typeof(mentions) = 'array')
);

-- Each snapshot replaces the observations for its jobs. Unprocessed rows never
-- clear prior processing. No shared production tables are read or written.
CREATE FUNCTION ascend_market.stage_snapshot(payload jsonb) RETURNS void
LANGUAGE plpgsql AS $body$
BEGIN
    IF payload->>'format' IS DISTINCT FROM 'ascend_market_v1'
        OR jsonb_typeof(payload->'jobs') IS DISTINCT FROM 'array'
        OR jsonb_typeof(payload->'resumes') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'invalid snapshot';
    END IF;
    INSERT INTO ascend_market.job_observations AS old
    SELECT * FROM jsonb_populate_recordset(NULL::ascend_market.job_observations, payload->'jobs')
    ON CONFLICT (job_id) DO UPDATE SET source=excluded.source, job_title=excluded.job_title,
        posted_at=excluded.posted_at, state=excluded.state, rejected=excluded.rejected,
        mentions=excluded.mentions WHERE excluded.state <> 'unprocessed';
    INSERT INTO ascend_market.resume_observations
    SELECT * FROM jsonb_populate_recordset(NULL::ascend_market.resume_observations, payload->'resumes')
    ON CONFLICT (resume_version) DO UPDATE SET extraction_version=excluded.extraction_version,
        mentions=excluded.mentions;
END
$body$;

CREATE VIEW ascend_market.job_skill_mentions AS
SELECT j.job_id, m->>'alias' AS alias, m AS evidence, a.skill_id
FROM ascend_market.job_observations j
CROSS JOIN LATERAL jsonb_array_elements(j.mentions) AS m
LEFT JOIN ascend_market.skill_aliases a ON a.alias=m->>'alias'
WHERE j.state='complete';

CREATE VIEW ascend_market.job_skills AS
SELECT DISTINCT job_id, skill_id FROM ascend_market.job_skill_mentions
WHERE skill_id IS NOT NULL;

CREATE VIEW ascend_market.resume_skills AS
SELECT DISTINCT r.resume_version, a.skill_id
FROM ascend_market.resume_observations r
CROSS JOIN LATERAL jsonb_array_elements(r.mentions) AS m
JOIN ascend_market.skill_aliases a ON a.alias=m->>'alias';

CREATE VIEW ascend_market.unmapped_aliases AS
SELECT alias, count(DISTINCT job_id) AS jobs_mentioning
FROM ascend_market.job_skill_mentions WHERE skill_id IS NULL GROUP BY alias;

CREATE FUNCTION ascend_market.demand(
    title_filter text DEFAULT NULL, source_filter text DEFAULT NULL,
    from_date timestamptz DEFAULT NULL, until_date timestamptz DEFAULT NULL,
    profile text DEFAULT NULL
) RETURNS TABLE (
    skill_id bigint, skill text, jobs_mentioning bigint, eligible bigint,
    incomplete bigint, unprocessed bigint, demand_percent numeric, resume_evidenced boolean
) LANGUAGE sql STABLE AS $body$
    WITH cohort AS (
        SELECT * FROM ascend_market.job_observations
        WHERE (title_filter IS NULL OR lower(job_title)=lower(title_filter))
          AND (source_filter IS NULL OR source=source_filter)
          AND (from_date IS NULL OR posted_at >= from_date)
          AND (until_date IS NULL OR posted_at < until_date)
    ), totals AS (
        SELECT count(*) FILTER (WHERE state='complete') AS eligible,
               count(*) FILTER (WHERE state='incomplete') AS incomplete,
               count(*) FILTER (WHERE state='unprocessed') AS unprocessed FROM cohort
    ), counts AS (
        SELECT js.skill_id, count(*) AS n FROM cohort c
        JOIN ascend_market.job_skills js USING (job_id) GROUP BY js.skill_id
    )
    SELECT s.skill_id, s.display_name, coalesce(c.n,0), t.eligible, t.incomplete, t.unprocessed,
        round(100.0 * coalesce(c.n,0) / nullif(t.eligible,0), 2),
        CASE WHEN r.resume_version IS NULL THEN NULL ELSE rs.skill_id IS NOT NULL END
    FROM ascend_market.skills s CROSS JOIN totals t
    LEFT JOIN counts c USING (skill_id)
    LEFT JOIN ascend_market.resume_observations r ON r.resume_version=profile
    LEFT JOIN ascend_market.resume_skills rs
        ON rs.resume_version=r.resume_version AND rs.skill_id=s.skill_id
    ORDER BY coalesce(c.n,0) DESC, s.skill_id
$body$;
COMMIT;
