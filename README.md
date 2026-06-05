# Take-home exercise

## Running it

Docker is the recommended approach — no external dependencies required:

```bash
docker-compose up --build
```

Wait for both `worker ready` and `Application startup complete` in the logs, then the service is available at http://localhost:8000.

To run locally instead:
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

> **Note:** On Windows, use `python` instead of `python3`.

Interactive API docs are at http://localhost:8000/docs.

There's also a smoke test script if you want to exercise the endpoints quickly:
```bash
chmod +x exercise.sh && ./exercise.sh
```

## Running the tests

```bash
pip install -r requirements.txt
pytest -v
```

All 12 tests should pass. The test suite uses a separate SQLite database so it doesn't interfere with the running service.

---

## Endpoints
- **`POST /jobs/url`**          Submit a URL fetch job
- **`POST /jobs/text`**         Submit a text stats job
- **`GET  /jobs`**              List recent jobs (default: last 20)
- **`GET  /jobs/{id}`**         Get job and current status
- **`GET  /jobs/{id}/result`**  Get result only — 409 if still running, 422 if failed
- **`GET  /healthz`**           Health check and worker stats

Job lifecycle: `pending → running → succeeded` or `failed`

Both submit endpoints accept an optional `client_id`. Submitting the same `client_id` twice returns the existing job rather than creating a duplicate.

---

## How it works

FastAPI handles the HTTP layer. When a job is submitted it's written to SQLite as `pending` and the job ID is pushed onto an `asyncio.Queue`. A background coroutine running since app startup picks up the ID, executes the work, and writes the result back to the database.

The two job types are implemented in `app/processors.py`:
- **`url_fetch`** — fetches the URL with a 10s timeout and extracts: HTTP status code, content-type, page title (if HTML), response size, and whether any redirects occurred
- **`text_stats`** — computes word count, unique word count, top 10 words by frequency, and average word length

Failed jobs are retried up to 3 times with exponential backoff (2s, 4s, 8s). After that the job is marked `failed` and the error message is stored against the record.

On SIGTERM, the worker finishes its current job before shutting down.

---

## Design decisions and tradeoffs

**SQLite** — chosen so the reviewer doesn't need a running database. SQLAlchemy wraps the connection, so switching to Postgres is a one-line change in `database.py`.

**In-memory queue** — jobs are lost if the process crashes. Acceptable for this exercise; in production this would be Redis or RabbitMQ for durability and multi-worker support.

**Single worker coroutine** — straightforward to reason about. Horizontal scaling would come from multiple worker processes rather than threading.

**Python over Go** — I'm more productive in Python and wanted the focus to be on the design rather than the language. I'm actively learning Go and am happy to walk through what a Go version would look like if that's useful.

---

## Given more time

- **Prometheus `/metrics` endpoint** — job duration, queue depth, and failure rate. This would be the first addition before any production deployment.
- **Structured JSON logging** with `job_id` on every line, to make tracing a single job end-to-end straightforward in something like Loki or Grafana.
- **Configurable retry count and timeout** via environment variables rather than hardcoded constants.
- **Separate worker process** so the worker and API layers can scale independently.