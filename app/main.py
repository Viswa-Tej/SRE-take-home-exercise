import asyncio
import logging
import signal
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import init_db
from app.routers import jobs
from app.worker import start_worker, stop_worker, worker_stats

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    worker_task = asyncio.create_task(start_worker())

    # handle kill signal cleanly — let the current job finish
    loop = asyncio.get_event_loop()
    loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.create_task(stop_worker()))

    yield

    await stop_worker()
    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="job-processor", version="0.1.0", lifespan=lifespan)
app.include_router(jobs.router, prefix="/jobs", tags=["jobs"])


@app.get("/healthz")
async def healthz():
    # TODO: would expose this as prometheus metrics in prod
    return {"status": "ok", **worker_stats()}


@app.get("/")
async def root():
    return {"docs": "/docs", "health": "/healthz"}
