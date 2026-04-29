"""
Concurrent load test — sends N parallel requests at the search endpoint
and reports p50 / p95 / p99 latency and throughput.

Run against the broken or fixed server:

    # Start one of:
    uvicorn src.main_broken:app --host 0.0.0.0 --port 8000
    uvicorn src.main_fixed:app  --host 0.0.0.0 --port 8000

    # Then:
    python tests/load_test.py
"""

import asyncio
import statistics
import time

import httpx

URL = "http://localhost:8000/search"
QUERIES = ["phone", "shirt", "book", "kitchen", "ball", "doll", "cream", "snack"]
TOTAL_REQUESTS = 200
CONCURRENCY = 50


async def hit(client, query):
    start = time.perf_counter()
    try:
        r = await client.get(URL, params={"q": query, "limit": 10}, timeout=30)
        r.raise_for_status()
        return time.perf_counter() - start, True
    except Exception:
        return time.perf_counter() - start, False


async def run():
    sem = asyncio.Semaphore(CONCURRENCY)

    async with httpx.AsyncClient() as client:
        async def bounded(i):
            async with sem:
                return await hit(client, QUERIES[i % len(QUERIES)])

        print(f"Sending {TOTAL_REQUESTS} requests with concurrency {CONCURRENCY}...")
        wall_start = time.perf_counter()
        results = await asyncio.gather(*(bounded(i) for i in range(TOTAL_REQUESTS)))
        wall = time.perf_counter() - wall_start

    latencies = [t * 1000 for t, ok in results if ok]
    failures = sum(1 for _, ok in results if not ok)

    if not latencies:
        print("All requests failed.")
        return

    latencies.sort()
    p50 = latencies[len(latencies) // 2]
    p95 = latencies[int(len(latencies) * 0.95)]
    p99 = latencies[int(len(latencies) * 0.99)]

    print()
    print(f"Total wall time:  {wall:.2f}s")
    print(f"Throughput:       {len(latencies) / wall:.1f} req/s")
    print(f"Failures:         {failures}/{TOTAL_REQUESTS}")
    print(f"Latency p50:      {p50:.1f}ms")
    print(f"Latency p95:      {p95:.1f}ms")
    print(f"Latency p99:      {p99:.1f}ms")
    print(f"Latency mean:     {statistics.mean(latencies):.1f}ms")
    print(f"Latency max:      {max(latencies):.1f}ms")


if __name__ == "__main__":
    asyncio.run(run())
