# FastAPI Search Optimizer

A FastAPI search endpoint that fell over under moderate concurrent traffic — fixed by adding async DB calls, a connection pool, and a GIN trigram index.

## Problem

The baseline endpoint had three independent performance bugs:

1. **Synchronous `psycopg2` calls** blocked FastAPI's event loop, serializing all concurrent requests through one thread
2. **No connection pool** — every request paid the cost of a fresh TCP + TLS handshake to Postgres
3. **No index** on the search columns — every `ILIKE '%foo%'` query was a sequential scan over the full products table

Under 50-concurrent-request load, the broken endpoint takes 8+ seconds per request and starts dropping requests entirely. The fixed version handles the same load at sub-100ms p99.

## Fix

| Change | Before | After |
|---|---|---|
| DB driver | `psycopg2` (sync) | `asyncpg` (async) |
| Connection management | New connection per request | Pooled, min=2, max=10, opened at startup |
| Endpoint shape | `def search()` | `async def search()` |
| Search index | None — sequential scan | GIN trigram index (`pg_trgm`) on `name`, `description` |
| Lambda compatibility | Heavy psycopg2 + sync = bad fit | Lean asyncpg + Mangum = ideal Lambda fit |

## Architecture

```
Browser ─▶ Lambda Function URL ─▶ FastAPI (Mangum)
                                       │
                                       │  asyncpg pool (min=2, max=10)
                                       ▼
                               Public internet (TLS)
                                       │
                                       ▼
                              RDS Postgres (db.t3.micro,
                              publicly accessible = Yes)
```

No VPC, no NAT gateway, no RDS Proxy. The connection pool lives inside the Lambda process — `asyncpg.create_pool()` opens it on cold start, and warm invocations reuse it.

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Create RDS Postgres (one-time)

In AWS Console → RDS → Create database:
- Engine: PostgreSQL 16
- Template: Free tier
- Instance: `db.t3.micro`
- Storage: 20 GB gp2
- **Public access: Yes**
- VPC security group: allow inbound `5432` from your IP (and later from `0.0.0.0/0` for Lambda)
- Initial database name: `searchdb`
- Master user: `postgres`, set a strong password

Wait ~5 minutes for the instance to come up. Copy the endpoint hostname.

### 3. Configure environment

Copy `.env.example` to `.env` and fill in your RDS endpoint:

```
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@your-endpoint.us-east-1.rds.amazonaws.com:5432/searchdb
DB_POOL_MIN_SIZE=2
DB_POOL_MAX_SIZE=10
```

### 4. Run migrations and seed data

```bash
psql "$DATABASE_URL" -f migrations/001_create_products.sql
python src/seed_data.py            # ~50K rows, takes a minute
```

The index migration is intentionally NOT run yet — we run it after the broken-version demo.

### 5. Demo the broken version

```bash
uvicorn src.main_broken:app --host 0.0.0.0 --port 8000
# in another terminal:
python tests/load_test.py
```

Expect p99 in the 5-10 second range under 50 concurrent requests.

### 6. Apply the fix

Stop the broken server. Apply the index migration:

```bash
psql "$DATABASE_URL" -f migrations/002_add_search_index.sql
```

Run the fixed server:

```bash
uvicorn src.main_fixed:app --host 0.0.0.0 --port 8000
python tests/load_test.py
```

Expect p99 in the 50-150 ms range.

### 7. Deploy to Lambda

```bash
python lambda/build.py    # creates lambda/lambda_package.zip
```

In AWS Console → Lambda → Create function:
- Author from scratch, runtime Python 3.11
- Memory: 512 MB, timeout: 10 s
- Upload `lambda/lambda_package.zip`
- Handler: `handler.handler`
- Environment variables: `DATABASE_URL`, `DB_POOL_MIN_SIZE=1`, `DB_POOL_MAX_SIZE=5`
- Configuration → Function URL → Create (Auth: NONE for demo, CORS as needed)

## Why each change works

**Async + pool together, not separately.** Async without a pool still pays the per-request handshake cost. A pool with sync code still blocks the event loop. Both are required to scale concurrent reads.

**GIN trigram over BTREE.** A BTREE index can accelerate `LIKE 'foo%'` (prefix) but not `ILIKE '%foo%'` (substring). `pg_trgm` decomposes strings into trigrams and a GIN index over those trigrams makes substring matches index-seekable.

**Lower pool max in Lambda than locally.** Each concurrent Lambda execution has its own pool. With `max_size=10` and 100 concurrent Lambdas, you'd open 1000 connections to Postgres — `db.t3.micro` allows ~85. We set `DB_POOL_MAX_SIZE=5` in Lambda env vars to keep total connections bounded.

## Trade-offs

- **Public RDS exposes the database to the internet.** Mitigated by strong password + IP allowlist on the security group. Production setup would put RDS in a private subnet and use Lambda VPC config or RDS Proxy.
- **asyncpg only speaks Postgres.** Switching to MySQL/MSSQL means another driver. We accept this — the project is Postgres-only by design.
- **GIN indexes are slower to write than BTREE.** Inserts pay 2-3x latency. For this workload (read-heavy search) the trade is obviously correct.
- **Lambda cold starts pay for pool creation.** ~500ms first request. Mitigations: provisioned concurrency, smaller `min_size`, or warm-up pings. For demo traffic, ignored.

## Verification

| Step | Expected outcome |
|---|---|
| `psql ... -f 002_add_search_index.sql` | `CREATE EXTENSION` + 2 `CREATE INDEX` succeed |
| `EXPLAIN ANALYZE SELECT ... WHERE name ILIKE '%phone%'` | Plan shows `Bitmap Index Scan on idx_products_name_trgm` (not Seq Scan) |
| `python tests/load_test.py` against broken | p99 > 5 s, possibly failures |
| `python tests/load_test.py` against fixed | p99 < 200 ms, no failures |
| Lambda Function URL `/search?q=phone` | Returns JSON results in < 1 s |
| CloudWatch Logs for the Lambda | Shows `DB pool ready (min=1, max=5)` exactly once per cold start |
