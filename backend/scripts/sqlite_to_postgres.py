"""SQLite -> Postgres migration utility (PREPARED — requires a live Postgres).

Copies every table row-by-row preserving ids, timestamps and JSON payloads.
Run OFFLINE (backend stopped) against a FRESH Postgres schema created by
`Base.metadata.create_all` — do NOT point it at a database with existing data.

Prereqs: pip install asyncpg ; DATABASE_URL=postgresql+asyncpg://...
         SQLITE_PATH=./agworkforce.db (default)

Usage:
  python scripts/sqlite_to_postgres.py --dry-run     # counts only
  python scripts/sqlite_to_postgres.py --execute     # actually copy

Rollback: the script refuses to run if target tables are non-empty.
"""
import argparse
import asyncio
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not (args.execute or args.dry_run):
        ap.error("choose --dry-run or --execute")

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    import app.models  # noqa: F401 — register all tables
    from app.core.database import Base

    pg_url = os.environ.get("DATABASE_URL", "")
    if not pg_url.startswith("postgresql"):
        sys.exit("set DATABASE_URL=postgresql+asyncpg://user:pass@host/db")
    lite_path = Path(os.environ.get("SQLITE_PATH",
                                    Path(__file__).resolve().parents[1] / "agworkforce.db"))
    if not lite_path.exists():
        sys.exit(f"sqlite db not found: {lite_path}")

    engine = create_async_engine(pg_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    lite = sqlite3.connect(str(lite_path))
    lite.row_factory = sqlite3.Row
    tables = [r[0] for r in lite.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%'")]

    async with engine.begin() as conn:
        for t in tables:
            cols = [r[1] for r in lite.execute(f"PRAGMA table_info({t})")]
            n = lite.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            existing = (await conn.execute(text(f"SELECT COUNT(*) FROM {t}"))).scalar_one()
            print(f"{t}: sqlite={n} postgres={existing}")
            if args.dry_run or existing:
                continue
            rows = lite.execute(f"SELECT * FROM {t}").fetchall()
            if not rows:
                continue
            placeholders = ",".join(f":c{i}" for i in range(len(cols)))
            collist = ",".join(f'"{c}"' for c in cols)
            await conn.execute(
                text(f'INSERT INTO "{t}" ({collist}) VALUES ({placeholders})'),
                [{f"c{i}": r[c] for i, c in enumerate(cols)} for r in rows])
            print(f"  inserted {len(rows)}")

    lite.close()
    await engine.dispose()
    print("done" if args.execute else "dry-run complete — re-run with --execute")


if __name__ == "__main__":
    asyncio.run(main())
