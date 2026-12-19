"""Start a disposable PostgreSQL single-user backend, never connect to a remote DB."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from career_intelligence.market_snapshot import snapshot
from test_market_snapshot import market_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pg_bin", type=Path, help="Directory containing postgres and initdb")
    pg = parser.parse_args().pg_bin.resolve()
    migration = Path(__file__).resolve().parents[1] / "sql/pilot/004_skill_market.sql"
    payload = json.dumps(snapshot(*market_data())).replace("'", "''")
    with tempfile.TemporaryDirectory() as root:
        db = Path(root) / "data"
        subprocess.run([pg/"initdb", "-D", db, "--no-sync", "--no-locale", "-E", "UTF8",
                        "--auth-local=trust", "--auth-host=reject"], check=True, stdout=subprocess.DEVNULL)
        def execute(sql):
            proc = subprocess.run([pg/"postgres", "--single", "-D", db, "-j", "postgres"],
                                  input=sql.strip()+"\n\n", text=True, capture_output=True, check=True)
            if any(word in proc.stderr for word in ("ERROR:", "FATAL:", "PANIC:")):
                raise RuntimeError(proc.stderr[:1800])
            return proc.stdout

        execute(migration.read_text())
        stage = f"SELECT ascend_market.stage_snapshot('{payload}'::jsonb);"
        execute(stage)
        execute(stage)
        output = execute("""
DO $test$
DECLARE x record;
BEGIN
    SELECT * INTO STRICT x FROM ascend_market.demand(profile=>'v1') WHERE skill='SQL';
    IF ROW(x.jobs_mentioning,x.eligible,x.incomplete,x.unprocessed,x.demand_percent,x.resume_evidenced)
        IS DISTINCT FROM ROW(2::bigint,3::bigint,1::bigint,1::bigint,66.67,true)
        THEN RAISE EXCEPTION 'incorrect totals %', x; END IF;
    IF (SELECT count(*) FROM ascend_market.unmapped_aliases) <> 2
        THEN RAISE EXCEPTION 'bad alias queue'; END IF;
    PERFORM ascend_market.register_skill('Mixpanel','mixpanel');
    SELECT * INTO STRICT x FROM ascend_market.demand('APM','indeed',
        '2026-01-02T12:00:00Z','2026-01-03T12:00:00Z','v1') WHERE skill='Mixpanel';
    IF x.jobs_mentioning <> 1 OR x.eligible <> 1 OR x.resume_evidenced IS DISTINCT FROM false
        THEN RAISE EXCEPTION 'wrong filtered demand'; END IF;
    IF EXISTS (SELECT FROM ascend_market.demand('empty')
               WHERE demand_percent IS NOT NULL OR resume_evidenced IS NOT NULL)
        THEN RAISE EXCEPTION 'empty cohort or missing resume'; END IF;
    BEGIN
        INSERT INTO ascend_market.skill_aliases(alias,skill_id) VALUES ('sql',x.skill_id);
        RAISE EXCEPTION 'conflicting alias accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        PERFORM ascend_market.stage_snapshot('{}');
        RAISE EXCEPTION 'invalid version accepted';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'invalid snapshot' THEN RAISE; END IF;
    END;
END
$test$;
SELECT 'MARKET_OK' AS test_status;
""")
        if 'test_status = "MARKET_OK"' not in output:
            raise RuntimeError("PostgreSQL did not confirm completion")
        print("MARKET_OK · duplicate import, approved aliases, counts, filters, exclusions and resume evidence")


if __name__ == "__main__":
    main()
