import os
import asyncpg
from datetime import datetime, timezone

# Railway отдаёт DATABASE_URL. Правим схему на всякий случай.
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

_pool = None

async def init_db():
    global _pool
    _pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
    async with _pool.acquire() as c:
        await c.execute("""
            CREATE TABLE IF NOT EXISTS registrations (
                id         SERIAL PRIMARY KEY,
                ts         TIMESTAMPTZ NOT NULL,
                name       TEXT NOT NULL,
                email      TEXT NOT NULL,
                format     TEXT NOT NULL,
                event_date DATE NOT NULL,
                seats      INT  NOT NULL,
                comment    TEXT NOT NULL DEFAULT ''
            )
        """)

async def insert(d: dict):
    ts = datetime.now(timezone.utc)
    async with _pool.acquire() as c:
        row = await c.fetchrow(
            """INSERT INTO registrations(ts,name,email,format,event_date,seats,comment)
               VALUES($1,$2,$3,$4,$5,$6,$7) RETURNING id""",
            ts, d["name"], d["email"], d["format"],
            d["event_date"], d["seats"], d["comment"]
        )
    return row["id"], ts.isoformat()

async def count():
    async with _pool.acquire() as c:
        return await c.fetchval("SELECT COUNT(*) FROM registrations")
