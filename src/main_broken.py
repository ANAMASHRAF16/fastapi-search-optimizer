"""
FastAPI search endpoint - BROKEN version.

What's wrong:
1. SYNCHRONOUS DB CALLS — psycopg2 blocks the event loop. Under
   concurrent traffic, FastAPI processes one request at a time even
   though it advertises async.
2. NO CONNECTION POOL — every request opens a new TCP connection
   to Postgres, does a TLS handshake, runs the query, then closes.
   Connection setup alone is 30-100ms; under load this dominates
   query time.
3. NO INDEX on the search columns — see migrations/002, which is
   NOT run on this branch. Every ILIKE is a sequential scan over
   the entire table (50K rows in our seed = ~500ms per query).

Run locally:
    uvicorn src.main_broken:app --host 0.0.0.0 --port 8000

Hit it with concurrent traffic and watch latency spike to multi-second
or time out entirely.
"""

import os

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]

app = FastAPI(title="Search API (broken)")


def get_connection():
    """Open a new psycopg2 connection per request — anti-pattern."""
    return psycopg2.connect(DATABASE_URL)


@app.get("/health")
def health():
    return {"status": "ok", "version": "broken"}


@app.get("/search")
def search(q: str = Query(..., min_length=1), limit: int = 20):
    """
    Synchronous search. Blocks the event loop. No pool. No index.

    Under concurrent load this endpoint serializes all requests through
    the single thread that's running uvicorn, AND each request waits
    for a fresh TCP/TLS handshake.
    """
    if not q.strip():
        raise HTTPException(status_code=400, detail="q must be non-empty")

    conn = get_connection()
    try:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            """
            SELECT id, name, description, category, price
            FROM products
            WHERE name ILIKE %s OR description ILIKE %s
            LIMIT %s
            """,
            (f"%{q}%", f"%{q}%", limit),
        )
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()

    return {"query": q, "count": len(rows), "results": rows}
