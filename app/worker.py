import asyncio
import json
import logging
from datetime import datetime, timezone

from app.database import SessionLocal
from app.models import Job
from app.processors import run_url_fetch, run_text_stats

logger = logging.getLogger(__name__)

# in-memory queue — jobs will be lost if the process dies
# good enough for local dev, would use Redis in prod
job_queue: asyncio.Queue = asyncio.Queue()

_stop = asyncio.Event()

# simple stats for /healthz
_stats = {"processed": 0, "failed": 0, "last_job_at": None}

MAX_RETRIES = 3


async def enqueue(job_id: str):
    await job_queue.put(job_id)


async def start_worker():
    logger.info("worker ready")
    while not _stop.is_set():
        try:
            job_id = await asyncio.wait_for(job_queue.get(), timeout=1.0)
        except asyncio.TimeoutError:
            continue

        await _process(job_id)
        job_queue.task_done()

    logger.info("worker stopped")


async def stop_worker():
    _stop.set()


def worker_stats():
    return {
        "queue_depth": job_queue.qsize(),
        **_stats,
    }


async def _process(job_id: str):
    async with SessionLocal() as db:
        job = await db.get(Job, job_id)
        if not job:
            logger.warning("job %s not in db, skipping", job_id)
            return

        # already done somehow (duplicate enqueue?)
        if job.status not in ("pending", "failed"):
            return

        job.status = "running"
        job.attempts += 1
        job.updated_at = datetime.now(timezone.utc)
        await db.commit()

        payload = json.loads(job.payload)

        try:
            if job.job_type == "url_fetch":
                result = await run_url_fetch(payload)
            elif job.job_type == "text_stats":
                result = run_text_stats(payload)
            else:
                raise ValueError(f"unknown job type: {job.job_type}")

            job.status = "succeeded"
            job.result = json.dumps(result)
            job.error_msg = None
            _stats["processed"] += 1
            _stats["last_job_at"] = datetime.now(timezone.utc).isoformat()
            logger.info("job %s done", job_id)

        except Exception as exc:
            logger.error("job %s failed (attempt %d): %s", job_id, job.attempts, exc)
            job.error_msg = str(exc)

            if job.attempts < MAX_RETRIES:
                # exponential backoff: 2s, 4s, 8s
                backoff = 2 ** job.attempts
                logger.info("retrying job %s in %ds", job_id, backoff)
                job.status = "pending"
                await db.commit()
                await asyncio.sleep(backoff)
                await enqueue(job_id)
                return
            else:
                job.status = "failed"
                _stats["failed"] += 1
                logger.warning("job %s giving up after %d attempts", job_id, job.attempts)

        job.updated_at = datetime.now(timezone.utc)
        await db.commit()
