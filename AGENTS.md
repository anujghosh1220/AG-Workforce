# AGENTS — the 15 core specialists + custom units

All agents share `COMMON_RULES` (app/agents/definitions.py): real work only,
no fabrication, Brain writes with provenance, untrusted external content,
drafts never sent, `submit_result` to finish, escalation to executive.

| # | id | Role | Model | Notable tools |
|---|----|------|-------|---------------|
| 1 | executive | Chief of Staff — plans missions, delegates, moderates threads, consolidates reports distinguishing verified facts / observations / hypotheses / disputes / open questions | qwen2.5:7b | + create_task, moderate_thread, get_mission_context |
| 2 | intelligence_reporting | Briefings, blocker flags, work monitoring — reports only real data | qwen2.5:3b | read-mostly |
| 3 | marketing_strategist | Positioning, audiences, campaign concepts | qwen2.5:7b | web_search |
| 4 | content_creative | Social content, calendars, ad concepts, brand messaging (drafts) | qwen2.5:7b | — |
| 5 | growth_seo | Keywords, content gaps, organic growth | qwen2.5:7b | web_search, fetch_url, calculate |
| 6 | research | Web investigation, structured findings with sources | qwen2.5:7b | web_search, fetch_url |
| 7 | lead_gen | Public business info, transparent lead scoring → `prospect` records | qwen2.5:7b | web_search, fetch_url, calculate |
| 8 | competitor_intel | Competitor profiles, pricing/positioning evidence → `competitor` records | qwen2.5:7b | web_search, fetch_url |
| 9 | opportunity_scout | Evidence-backed opportunities → `opportunity` records | qwen2.5:7b | web_search, fetch_url |
| 10 | communications | Email/WhatsApp/LinkedIn drafts, proposals, follow-ups — NEVER sends | qwen2.5:7b | — |
| 11 | sales_strategist | Discovery questions, objection handling, scripts (drafts) | qwen2.5:7b | — |
| 12 | business_strategist | Business models, risk, assumption challenging | qwen2.5:7b | web_search, calculate |
| 13 | financial_analyst | Numbers-only analysis, estimates labelled, uses calculate | qwen2.5:7b | calculate |
| 14 | operations_manager | Bottlenecks, workflow improvement | qwen2.5:3b | — |
| 15 | technology | Architecture, implementation plans, technical risk | qwen2.5:7b | web_search, calculate |

Every agent additionally has: `brain_search`, `brain_write`, `csv_parse`,
`save_output`, `send_agent_message`, `read_inbox`, `submit_result`,
`get_mission_context` (mission-scoped), plus delegation rights per
`can_delegate_to` (executive → all specialists; specialists → limited peers).

## Custom agents (slots 16+)

Registered at runtime — no schema change:

- `POST /api/agents` with `{id, name, division, role, system_prompt, tools[],
  can_delegate_to[], model_provider?, model_name?, temperature, max_tokens}`
- UI: WORKFORCE → "+ REGISTER UNIT"
- Stored on the `agents` row (`system_prompt`, `tools`, `can_delegate_to`,
  `memory_kinds`, `temperature`, `max_tokens` columns — additive migration).
- `resolve_def()` in definitions.py resolves static defs first, then DB rows.
- Custom agents can: receive direct assignments, be delegation targets,
  send/receive collaboration mail, use their permitted tools.
- Restrictions: `submit_result` tool is mandatory; tools validated against the
  registry; delegation targets must exist; custom agents cannot be deleted
  while executing; static agents cannot be deleted or redefined.
- The LLM planner sees enabled static agents plus enabled custom agents
  (marked `[custom agent]` in the roster text); custom agents are also reached
  via direct assignment or peer delegation.

## Execution model

- Tasks run through a tool-use loop (`agents/runtime.py`), max
  `AGENT_MAX_STEPS` (12) LLM calls per task.
- Loop detection: identical tool call (name+args hash) rejected after 2 uses.
- Per-task timeout `DEFAULT_TASK_TIMEOUT_SECONDS` (600s) + scheduler reap.
- Up to `MAX_PARALLEL_TASKS` (2) dependency-ready tasks run concurrently.
- Mail wakeup: agents with unread collab mail get a bounded `[collab]` task.
- All agents share Ollama — no per-agent model instances.
