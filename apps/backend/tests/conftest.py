from __future__ import annotations

import itertools
import os
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import pytest

from toughcrowd.adapters.sql.sqlite import SqliteDatabase
from toughcrowd.adapters.sql.store import SqlRunStore


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_800_000_000_000

    def __call__(self) -> int:
        return self.now

    def forward(self, ms: int) -> None:
        self.now += ms


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(scope="session")
def postgres_url() -> str:
    """CI gives us a real server; on a laptop we start a private one."""
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    pgserver = pytest.importorskip("pixeltable_pgserver")
    return pgserver.get_server(tempfile.mkdtemp(prefix="tc-pg-")).get_uri()


_names = itertools.count()


@pytest.fixture(params=["sqlite", "postgres"])
async def store(request: pytest.FixtureRequest) -> AsyncIterator[SqlRunStore]:
    """Every test that uses this runs against both databases."""
    if request.param == "sqlite":
        yield SqlRunStore(SqliteDatabase())
        return
    import asyncpg

    from toughcrowd.adapters.local.postgres import PostgresDatabase

    url = request.getfixturevalue("postgres_url")
    admin = await asyncpg.connect(url)
    name = f"tc_{os.getpid()}_{next(_names)}"
    await admin.execute(f'CREATE DATABASE "{name}"')
    database = await PostgresDatabase.connect(urlsplit(url)._replace(path=f"/{name}").geturl())
    await database.migrate()
    try:
        yield SqlRunStore(database)
    finally:
        await database.close()
        await admin.execute(f'DROP DATABASE "{name}"')
        await admin.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def redis_url():
    if url := os.environ.get("TEST_REDIS_URL"):
        yield url
        return
    if not shutil.which("redis-server"):
        pytest.skip("no redis-server")
    port = free_port()
    process = subprocess.Popen(["redis-server", "--port", str(port), "--save", "", "--dir", tempfile.mkdtemp()], stdout=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"redis://127.0.0.1:{port}/0"
    process.terminate()
    process.wait()


@pytest.fixture(scope="session")
def kafka_servers():
    """A real broker in CI; on a laptop, librdkafka's built-in protocol mock."""
    if servers := os.environ.get("TEST_KAFKA_SERVERS"):
        yield servers
        return
    admin_module = pytest.importorskip("confluent_kafka.admin")
    client = admin_module.AdminClient({"test.mock.num.brokers": "1"})
    brokers = client.list_topics(timeout=10).brokers.values()
    yield ",".join(f"{b.host}:{b.port}" for b in brokers)
    del client
