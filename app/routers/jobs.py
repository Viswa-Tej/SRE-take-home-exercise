import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Job
from app.schemas import URLJobRequest, TextJobRequest, JobOut
from app.worker import enqueue

logger = logging.getLogger(__name__)
router = APIRouter()


def _to_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        client_id=job.client_id,
        status=job.status,
        job_type=job.job_type,
        payload=_parse(job.payload),
        result=_parse(job.result),
        error_msg=job.error_msg,
        attempts=job.attempts,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _parse(val):
    if val is None:
        return None
    try:
        return json.loads(val)
    except Exception:
        return val


@router.post("/url", response_model=JobOut, status_code=202)
async def submit_url_job(req: URLJobRequest, db: AsyncSession = Depends(get_db)):
    # idempotency — if same client_id comes in twice, don't create a duplicate
    if req.client_id:
        existing = await _by_client_id(db, req.client_id)
        if existing:
            logger.info("duplicate client_id %s, returning existing job", req.client_id)
            return _to_out(existing)

    job = Job(
        job_type="url_fetch",
        client_id=req.client_id,
        payload=json.dumps({"url": str(req.url)}),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await enqueue(job.id)
    return _to_out(job)


@router.post("/text", response_model=JobOut, status_code=202)
async def submit_text_job(req: TextJobRequest, db: AsyncSession = Depends(get_db)):
    if req.client_id:
        existing = await _by_client_id(db, req.client_id)
        if existing:
            return _to_out(existing)

    job = Job(
        job_type="text_stats",
        client_id=req.client_id,
        payload=json.dumps({"text": req.text}),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await enqueue(job.id)
    return _to_out(job)


@router.get("", response_model=list[JobOut])
async def list_jobs(limit: int = Query(default=20, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    rows = await db.execute(select(Job).order_by(Job.created_at.desc()).limit(limit))
    return [_to_out(j) for j in rows.scalars().all()]


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(404, f"job {job_id} not found")
    return _to_out(job)


@router.get("/{job_id}/result")
async def get_result(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(404, f"job {job_id} not found")
    if job.status in ("pending", "running"):
        raise HTTPException(409, f"job still {job.status}, try again in a bit")
    if job.status == "failed":
        raise HTTPException(422, f"job failed: {job.error_msg}")
    return _parse(job.result)


async def _by_client_id(db: AsyncSession, client_id: str):
    res = await db.execute(select(Job).where(Job.client_id == client_id).limit(1))
    return res.scalar_one_or_none()
