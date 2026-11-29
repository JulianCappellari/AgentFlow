from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import ROOT


def jsonb(value):
    return Jsonb(value)


class Database:
    def __init__(self, url: str):
        self.url = url

    @contextmanager
    def connect(self, *, autocommit=False):
        with psycopg.connect(self.url, row_factory=dict_row, autocommit=autocommit,
                             connect_timeout=4, options="-c statement_timeout=8000") as connection:
            yield connection

    def migrate(self):
        with self.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(801001)")
            connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())")
            applied = {row["name"] for row in connection.execute("SELECT name FROM schema_migrations")}
            for file in sorted((ROOT / "migrations").glob("*.sql")):
                if file.name not in applied:
                    connection.execute(file.read_text(encoding="utf-8-sig"))
                    connection.execute("INSERT INTO schema_migrations(name) VALUES (%s)", (file.name,))


def append_event(connection, run_id, event, node_id=None, attempt=None, **data):
    seq = connection.execute(
        "UPDATE runs SET event_seq=event_seq+1 WHERE id=%s RETURNING event_seq", (run_id,)
    ).fetchone()["event_seq"]
    connection.execute(
        "INSERT INTO run_events(run_id,seq,type,node_id,attempt,data) VALUES (%s,%s,%s,%s,%s,%s)",
        (run_id, seq, event, node_id, attempt, jsonb(data)),
    )


TERMINAL = frozenset({"succeeded", "failed", "cancelled", "unknown"})


def finish_run(connection, run_id, status, code=None, result=None):
    connection.execute(
        """UPDATE runs SET status=%s, error_code=%s, result=%s, finished_at=now(),
           lease_token=NULL, lease_until=NULL, progress=NULL WHERE id=%s""",
        (status, code, jsonb(result), run_id),
    )
    append_event(connection, run_id, f"run.{status}", code=code)
