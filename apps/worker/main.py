import asyncio
import logging

import psycopg

from agentflow.config import Settings
from agentflow.database import Database
from agentflow.engine import Engine
from agentflow.service import purge_retention


MAINTENANCE_SECONDS = 3600


async def slot(engine, database, kind, number):
    """One execution lane with its own connection. LLM lanes only take model nodes; CPU lanes take the rest."""
    while True:
        try:
            with database.connect(autocommit=True) as connection:
                logging.info("worker_slot_ready kind=%s slot=%s", kind, number)
                while True:
                    if not await engine.tick(connection, kind):
                        await asyncio.sleep(0.3)
        except psycopg.Error as exc:
            logging.warning("worker_slot_retry kind=%s slot=%s type=%s", kind, number, type(exc).__name__)
        await asyncio.sleep(2)


async def maintenance(database, settings):
    while True:
        try:
            with database.connect() as connection:
                removed = purge_retention(connection, settings.retention_days)
            if removed:
                logging.info("retention_purged runs=%s days=%s", removed, settings.retention_days)
        except psycopg.Error as exc:
            logging.warning("retention_retry type=%s", type(exc).__name__)
        await asyncio.sleep(MAINTENANCE_SECONDS)


async def heartbeat(connection):
    # Holding the advisory lock keeps a second worker process idle. Losing it stops every lane.
    while True:
        await asyncio.sleep(5)
        connection.execute("SELECT 1")


async def main():
    settings = Settings.load()
    database = Database(settings.database_url)
    engine = Engine(database, settings)
    while True:
        try:
            with database.connect(autocommit=True) as connection:
                if connection.execute("SELECT pg_try_advisory_lock(801003) AS acquired").fetchone()["acquired"]:
                    logging.info("worker_ready llm_slots=%s cpu_slots=%s retention_days=%s",
                                 settings.llm_slots, settings.cpu_slots, settings.retention_days)
                    async with asyncio.TaskGroup() as group:
                        group.create_task(heartbeat(connection))
                        group.create_task(maintenance(database, settings))
                        for number in range(settings.llm_slots):
                            group.create_task(slot(engine, database, "llm", number + 1))
                        for number in range(settings.cpu_slots):
                            group.create_task(slot(engine, database, "cpu", number + 1))
        except* psycopg.Error as group:
            logging.warning("worker_database_retry type=%s", type(group.exceptions[0]).__name__)
        await asyncio.sleep(2)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
