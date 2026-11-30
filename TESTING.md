# TESTING — AG WORKFORCE

## Automated tests

```bash
cd backend
.venv/Scripts/python -m pytest tests -q
```

50 tests across 7 files (all deterministic — `EMBEDDING_ENABLED=false` in
conftest, no network, no LLM calls, temp SQLite DBs):

| File | Covers |
|---|---|
| `test_api.py` | owner auto-provisioning, 15-agent roster, brain write/search, enable/disable, settings roundtrip, docs disabled |
| `test_brain_memory.py` | dedupe-on-write, lifecycle, relationships, verified-downgrade protection, recall audit, keyword fallback |
| `test_brain_orchestration.py` | classification rules, user scoping, submit_task limits (server-side depth/disabled/duplicate/closed-mission), plan parsing + fallback |
| `test_collab.py` | 12-type messaging, threads, mission isolation, status lifecycle, dedupe, round/participant limits, unanswered questions |
| `test_phase11.py` | custom agent CRUD + validation, csv_parse, save_output + outputs API + traversal guard, integrations/diagnostics/tools endpoints, backup |
| `test_phase12.py` | calculate AST evaluator, fetch_url SSRF blocks, CSRF guard, memory_kinds enforcement, closed-mission task rejection, Brain link ownership, collab closed-mission + subject sanitizing, inbox since_id, submit_result guard, planner depends_on validation |
| `test_finalization.py` | briefing restart dedupe (persisted markers), startup recovery of orphaned missions/agents, founder Brain reclassification authority, agent downgrade guard, backup→mutate→restore roundtrip + traversal rejection, mission retry endpoint with stubbed scheduler |

## Frontend checks

```bash
cd frontend
npm run build     # tsc -b + vite build (typecheck included)
npm run lint      # oxlint — warnings only (react-hooks deps), no errors
```

## Manual / end-to-end

1. Start Ollama (`ollama serve`) with `qwen2.5:7b` + `nomic-embed-text` pulled.
2. Start backend (`uvicorn app.main:app --host 127.0.0.1 --port 8000`).
3. `cd frontend && npm run dev` → http://localhost:5173
4. COMMAND → issue a directive → watch MESH collaboration + mission detail.
5. Verify persistence: restart backend → missions/brain/agents intact;
   in-flight missions are marked FAILED ("interrupted by backend restart").

## What is NOT covered by automated tests

- Real LLM inference quality (Ollama-dependent; run manually).
- Real web search (DDG/Wikipedia are live external calls in missions).
- SSE under load, concurrent-mission stress.
- Browser-level UI tests (none configured — verify manually).
