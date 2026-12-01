"""Consistent SQLite backup using the SQLite backup API (safe while running).

Usage:  python scripts/db_backup.py [destination_dir]
Writes agworkforce-<UTC-timestamp>.db next to backups/ by default and prints
the path + quick integrity check. Same mechanism as POST /api/system/backup.
"""
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "agworkforce.db"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else DB.parent / "backups"


def main() -> None:
    if not DB.exists():
        sys.exit(f"database not found: {DB}")
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = OUT / f"agworkforce-{stamp}.db"
    src = sqlite3.connect(str(DB))
    dst = sqlite3.connect(str(dest))
    with dst:
        src.backup(dst)
    dst.close(); src.close()
    check = sqlite3.connect(str(dest))
    integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
    check.close()
    print(f"backup: {dest}  integrity={integrity}")
    if integrity != "ok":
        sys.exit(1)


if __name__ == "__main__":
    main()
