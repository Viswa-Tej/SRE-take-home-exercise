"""
basic tests for the job processor
covering the paths that actually matter — submission, processing, failure, dedup
"""

import asyncio
import json
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app import worker as w

TEST_DB = "sqlite+aiosqlite:///./test.db"
test_engine = create_async_engine(TEST_DB, connect_args={"check_same_thread": False})
TestSession = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)


async def _override_db():
    async with TestSession() as s:
        yield s


@pytest_asyncio.fixture(autouse=True)
async def fresh_db(monkeypatch):
    from app import models  # noqa
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(w, "SessionLocal", TestSession)

    from app.main import app
    app.dependency_overrides[get_db] = _override_db

    # reset worker state between tests
    w._stop.clear()
    w._stats.update({"processed": 0, "failed": 0, "last_job_at": None})

    yield

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client():
    from app.main import app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def drain_queue():
    """manually run the worker queue so tests don't need to sleep"""
    while not w.job_queue.empty():
        job_id = await w.job_queue.get()
        await w._process(job_id)
        w.job_queue.task_done()


# ── tests ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_submit_url_job_comes_back_pending(client):
    r = await client.post("/jobs/url", json={"url": "https://example.com"})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "pending"
    assert body["job_type"] == "url_fetch"
    assert "id" in body


@pytest.mark.asyncio
async def test_bad_url_rejected_immediately(client):
    r = await client.post("/jobs/url", json={"url": "not-a-url"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_blank_text_rejected(client):
    r = await client.post("/jobs/text", json={"text": "   "})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_text_job_runs_and_has_correct_counts(client):
    r = await client.post("/jobs/text", json={"text": "hello world hello world hello"})
    assert r.status_code == 202
    job_id = r.json()["id"]

    await drain_queue()

    r2 = await client.get(f"/jobs/{job_id}")
    assert r2.json()["status"] == "succeeded"
    result = r2.json()["result"]
    assert result["word_count"] == 5
    assert result["unique_words"] == 2


@pytest.mark.asyncio
async def test_url_job_succeeds_and_has_expected_fields(client):
    r = await client.post("/jobs/url", json={"url": "https://example.com"})
    job_id = r.json()["id"]

    await drain_queue()

    job = (await client.get(f"/jobs/{job_id}")).json()
    assert job["status"] == "succeeded"
    assert "status_code" in job["result"]
    assert "title" in job["result"]


@pytest.mark.asyncio
async def test_unreachable_url_eventually_fails(client):
    r = await client.post("/jobs/url", json={"url": "http://nope.invalid/"})
    job_id = r.json()["id"]

    # drain including retries — _process re-enqueues on failure so call a few times
    for _ in range(5):
        await drain_queue()
        await asyncio.sleep(0.1)

    job = (await client.get(f"/jobs/{job_id}")).json()
    assert job["status"] == "failed"
    assert job["error_msg"] is not None


@pytest.mark.asyncio
async def test_same_client_id_doesnt_create_two_jobs(client):
    payload = {"url": "https://example.com", "client_id": "test-dedup-1"}
    r1 = await client.post("/jobs/url", json=payload)
    r2 = await client.post("/jobs/url", json=payload)
    assert r1.json()["id"] == r2.json()["id"]


@pytest.mark.asyncio
async def test_get_result_while_still_pending_returns_409(client):
    r = await client.post("/jobs/text", json={"text": "some text here"})
    job_id = r.json()["id"]
    # don't drain — job stays pending
    r2 = await client.get(f"/jobs/{job_id}/result")
    assert r2.status_code == 409


@pytest.mark.asyncio
async def test_unknown_job_id_gives_404(client):
    r = await client.get("/jobs/doesnt-exist")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_list_returns_submitted_jobs(client):
    await client.post("/jobs/text", json={"text": "first job"})
    await client.post("/jobs/text", json={"text": "second job"})
    r = await client.get("/jobs")
    assert r.status_code == 200
    assert len(r.json()) >= 2


@pytest.mark.asyncio
async def test_healthz(client):
    r = await client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert "queue_depth" in r.json()


@pytest.mark.asyncio
async def test_get_result_after_success(client):
    r = await client.post("/jobs/text", json={"text": "testing result endpoint"})
    job_id = r.json()["id"]
    await drain_queue()

    r2 = await client.get(f"/jobs/{job_id}/result")
    assert r2.status_code == 200
    assert "word_count" in r2.json()
