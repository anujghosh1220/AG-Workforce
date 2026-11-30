"""Idempotent schema upgrades for SQLite (create_all only adds new tables).
Each entry: ALTER TABLE ... ADD COLUMN, applied only if the column is missing.
Preserves all existing data — additive only, never destructive."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

COLUMN_ADDITIONS = [
    ("brain_records", "embedding", "TEXT DEFAULT ''"),
    ("brain_records", "embedding_model", "VARCHAR(80) DEFAULT ''"),
    ("brain_records", "content_hash", "VARCHAR(32) DEFAULT ''"),
    ("brain_records", "verified", "BOOLEAN DEFAULT 0"),
    ("brain_records", "archived", "BOOLEAN DEFAULT 0"),
    ("brain_records", "superseded_by", "INTEGER"),
    ("brain_records", "updated_at", "VARCHAR(40) DEFAULT ''"),
    # Phase 10: collaboration columns on agent_messages
    ("agent_messages", "msg_type", "VARCHAR(30) DEFAULT ''"),
    ("agent_messages", "parent_id", "INTEGER"),
    ("agent_messages", "thread_id", "INTEGER"),
    ("agent_messages", "status", "VARCHAR(20) DEFAULT 'pending'"),
    ("agent_messages", "meta", "TEXT"),
    ("agent_messages", "token_cost", "INTEGER DEFAULT 0"),
    ("agent_messages", "dedupe_hash", "VARCHAR(64) DEFAULT ''"),
    ("agent_messages", "resolved_by", "VARCHAR(64) DEFAULT ''"),
    ("agent_messages", "resolved_at", "VARCHAR(40) DEFAULT ''"),
    # Custom agent definitions (agents 16+)
    ("agents", "system_prompt", "TEXT DEFAULT ''"),
    ("agents", "tools", "JSON"),
    ("agents", "can_delegate_to", "JSON"),
    ("agents", "memory_kinds", "JSON"),
    ("agents", "temperature", "FLOAT"),
    ("agents", "max_tokens", "INTEGER"),
]


# Indexes declared on models are NOT created by ALTER TABLE backfills or by
# create_all on pre-existing tables — create them explicitly (idempotent).
INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_brain_user ON brain_records(user_id)",
    "CREATE INDEX IF NOT EXISTS ix_brain_kind ON brain_records(kind)",
    "CREATE INDEX IF NOT EXISTS ix_brain_subject ON brain_records(subject_key)",
    "CREATE INDEX IF NOT EXISTS ix_brain_pending ON brain_records(pending_approval)",
    "CREATE INDEX IF NOT EXISTS ix_brain_verified ON brain_records(verified)",
    "CREATE INDEX IF NOT EXISTS ix_brain_archived ON brain_records(archived)",
    "CREATE INDEX IF NOT EXISTS ix_brain_hash ON brain_records(content_hash)",
    "CREATE INDEX IF NOT EXISTS ix_msg_to ON agent_messages(to_agent)",
    "CREATE INDEX IF NOT EXISTS ix_msg_mission ON agent_messages(mission_id)",
    "CREATE INDEX IF NOT EXISTS ix_msg_status ON agent_messages(status)",
    "CREATE INDEX IF NOT EXISTS ix_msg_thread ON agent_messages(thread_id)",
    "CREATE INDEX IF NOT EXISTS ix_task_mission ON tasks(mission_id)",
    "CREATE INDEX IF NOT EXISTS ix_task_status ON tasks(status)",
    "CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id)",
]


async def apply_migrations(db: AsyncSession) -> None:
    # PRAGMA table_info is SQLite-specific; other dialects get the full
    # schema from create_all and don't need column backfills.
    if db.bind.dialect.name != "sqlite":
        return
    for table, column, ddl in COLUMN_ADDITIONS:
        cols = (await db.execute(text(f"PRAGMA table_info({table})"))).fetchall()
        if not cols:
            continue  # table doesn't exist yet (create_all will make it fresh)
        names = {c[1] for c in cols}
        if column not in names:
            await db.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
    # Backfill updated_at for rows that predate the column — semantic search
    # orders by updated_at DESC, so '' values would sort behind everything.
    await db.execute(text(
        "UPDATE brain_records SET updated_at = created_at "
        "WHERE updated_at IS NULL OR updated_at = ''"))
    for stmt in INDEXES:
        await db.execute(text(stmt))
    await db.commit()
