"""
FastAPI search endpoint - FIXED version.

Three changes:

1. ASYNC DB CALLS via asyncpg. Endpoints are `async def`; queries are
   awaited. While one request waits on Postgres, the event loop serves
   other requests on the same worker.

2. CONNECTION POOL via asyncpg.create_pool(). Connections are opened
   at startup and reused across requests. Pool is created once in the
   FastAPI lifespan and torn down on shutdown.

3. INDEXED QUERIES. Run migrations/002_add_search_index.sql before
   serving traffic — the GIN trigram indexes turn the ILIKE substring
   match from a sequential scan into an index lookup.

Trade-off: asyncpg uses Postgres' binary protocol natively, so it's
faster than psycopg per query, but it can't be used with sync code
paths. We accept this — the whole point of the fix is to be fully async.

Run locally:
    uvicorn src.main_fixed:app --host 0.0.0.0 --port 8000
"""

import os
from contextlib import asynccontextmanager

import asyncpg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]
POOL_MIN = int(os.environ.get("DB_POOL_MIN_SIZE", "2"))
POOL_MAX = int(os.environ.get("DB_POOL_MAX_SIZE", "10"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan: open the pool at startup, close it at shutdown.

    This runs ONCE per process — not per request. The pool persists
    across all requests this worker handles. In Lambda, the pool is
    created on cold start and reused across warm invocations.
    """
    app.state.pool = await asyncpg.create_pool(
        dsn=DATABASE_URL,
        min_size=POOL_MIN,
        max_size=POOL_MAX,
        max_inactive_connection_lifetime=60,
        command_timeout=10,
    )
    print(f"DB pool ready (min={POOL_MIN}, max={POOL_MAX})")
    try:
        yield
    finally:
        await app.state.pool.close()
        print("DB pool closed")


app = FastAPI(title="Search API (fixed)", lifespan=lifespan)


@app.get("/health")
async def health():
    """Cheap liveness check; doesn't touch the DB."""
    return {"status": "ok", "version": "fixed"}


@app.get("/search")
async def search(q: str = Query(..., min_length=1), limit: int = 20):
    """
    Async search using a pooled connection and the GIN trigram indexes.

    Under load, the event loop services other requests while this one
    waits on Postgres. Pool reuse means no per-request TCP/TLS handshake.
    With the trigram indexes, the ILIKE is an index seek, not a scan.
    """
    if not q.strip():
        raise HTTPException(status_code=400, detail="q must be non-empty")

    pattern = f"%{q}%"

    async with app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, name, description, category, price
            FROM products
            WHERE name ILIKE $1 OR description ILIKE $2
            LIMIT $3
            """,
            pattern,
            pattern,
            limit,
        )

    return {
        "query": q,
        "count": len(rows),
        "results": [dict(r) for r in rows],
    }
