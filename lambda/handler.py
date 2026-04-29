"""
Lambda entry point.

Wraps the FastAPI app with Mangum so Lambda's API Gateway / Function URL
events are translated into ASGI requests. The asyncpg pool is created
once on cold start (in the lifespan handler) and reused across warm
invocations of the same Lambda instance.

Lambda bundle layout (after running build.py):

    lambda/
      handler.py
      src/
        main_fixed.py
      asyncpg/, fastapi/, ...      # vendored dependencies

Lambda config:
  - Runtime: Python 3.11
  - Handler: handler.handler
  - Memory: 512 MB
  - Timeout: 10 seconds
  - Environment:
      DATABASE_URL=<your RDS URL>
      DB_POOL_MIN_SIZE=1
      DB_POOL_MAX_SIZE=5
"""

from mangum import Mangum

from src.main_fixed import app

handler = Mangum(app, lifespan="on")
