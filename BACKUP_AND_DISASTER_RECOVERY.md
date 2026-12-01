# BACKUP & DISASTER RECOVERY

## What to protect
`agworkforce.db` (+ `-wal`/`-shm`) is the single source of truth: users,
agents, missions, tasks, Brain records/links/recalls, comms, notifications,
approvals, usage, settings, jobs. `outputs/` and `backups/` are files on disk.

## Backup methods (all verified in code)

1. **In-app**: Settings → Backup Database, or `POST /api/system/backup` —
   SQLite backup API, safe while running; writes `backend/backups/*.db`,
   keeps newest 20.
2. **Script**: `cd backend && python scripts/db_backup.py [dir]` — same
   mechanism, prints integrity_check result.
3. **Cold copy**: stop backend → copy `agworkforce.db*` + `outputs/`.

## Restore
- In-app: Settings → Restore (type filename to confirm) or
  `POST /api/system/restore {backup, confirm}` — verifies integrity, takes a
  pre-restore snapshot, refuses while missions are active, WAL-safe.
- Manual: stop app → replace `agworkforce.db` (+ remove stale `-wal`/`-shm`
  only if DB was closed cleanly; otherwise let SQLite recover) → start.
- After restore: restart backend; output files are NOT rolled back.

## Schedule (recommended on the VM)
```cron
# nightly consistent backup + off-box copy
15 3 * * * cd /opt/agworkforce/backend && .venv/bin/python scripts/db_backup.py /mnt/backups && rclone copy /mnt/backups remote:agw-backups
```
(Any free/off-site target works — even a second Oracle volume or GitHub
private-release asset; never commit backups to the public repo.)

## Disaster scenarios
| Scenario | Recovery |
|---|---|
| DB corrupted | restore newest verified backup; check `PRAGMA integrity_check` first |
| VM lost | provision new VM → clone repo → restore latest backup + `outputs/` → restart |
| Bad deploy | `git checkout <prev-sha>` + restart; schema is additive so old code tolerates new columns |
| Accidental restore | pre-restore snapshot is automatic — restore it the same way |
| Secrets exposed | rotate `.env` values; tokens expire (`AUTH_SESSION_HOURS`); audit_log review |

## Verification drill (do quarterly)
1. `scripts/db_backup.py` → note filename.
2. `POST /api/system/restore` on a scratch copy or during maintenance window.
3. Confirm table counts match (`/api/system/diagnostics`), spot-check Brain search.
