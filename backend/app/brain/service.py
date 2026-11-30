"""Shared organisational Brain — Phase 9.

Persistent, provenance-aware memory with:
- hybrid retrieval (semantic embeddings + keyword/metadata), keyword fallback
- lifecycle: dedupe-on-write, updates, archival, verification, supersede,
  contradiction links, founder deletion
- retrieval audit (MemoryRecall) so agents' context assembly is inspectable
"""
import hashlib
import json
import math
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.brain import BrainLink, BrainRecord, MemoryRecall
from app.models.missions import utcnow
from app.providers.embeddings import EmbeddingProvider, content_hash

CLASSIFICATIONS = {
    "OBSERVED", "REPORTED", "INFERRED", "RECOMMENDED",
    "CONFIRMED", "EXTERNAL_SOURCE",
}

# Canonical memory categories (kind is free-form; these are the supported set).
MEMORY_KINDS = [
    "fact", "preference", "instruction", "decision", "project",
    "entity", "observation", "lesson", "procedure",
    # domain kinds used by agents
    "research", "prospect", "competitor", "opportunity", "report",
    "goal", "client", "financial", "email", "email-draft",
]

# Kinds that agents may never mark CONFIRMED themselves.
PROTECTED_KINDS = {"client", "financial", "decision"}

# Relation vocabulary for brain_links.
RELATIONS = [
    "related", "part_of", "affects", "implements", "learned_from",
    "supports", "contradicts", "about", "works_at", "competitor_of",
]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


class BrainService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self._embedder = EmbeddingProvider()

    # ---------------- writes ----------------

    async def _embed_text(self, rec: BrainRecord) -> None:
        """Compute and store embedding for current content, once per hash."""
        s = get_settings()
        if not s.embedding_enabled:
            return
        h = content_hash(rec.content + "|" + (rec.title or ""))
        if rec.content_hash == h and rec.embedding:
            return  # unchanged — don't re-embed
        emb = await self._embedder.embed(f"{rec.title}\n{rec.content}")
        if emb is not None:
            rec.embedding = json.dumps(emb)
            rec.embedding_model = self._embedder.model
            # Only mark the hash as embedded on success — otherwise a failed
            # embed would stamp the hash and permanently skip retries,
            # leaving a stale vector paired with new content.
            rec.content_hash = h
        elif rec.content_hash != h:
            # Content changed but re-embed failed — don't leave the OLD
            # vector scoring the NEW text; keyword fallback covers retrieval
            # until rebuild_embeddings runs.
            rec.embedding = ""
            rec.embedding_model = ""

    async def write(
        self,
        *,
        user_id: int,
        kind: str,
        subject_key: str,
        content: str,
        classification: str = "REPORTED",
        source_agent: str = "",
        source_ref: str = "",
        confidence: float = 0.5,
        mission_id: int | None = None,
        title: str = "",
        structured: dict | None = None,
        pending_approval: bool = False,
        dedupe: bool = True,
    ) -> BrainRecord:
        if classification not in CLASSIFICATIONS:
            classification = "REPORTED"
        # Only the founder (or system writes with no agent) may self-confirm
        # protected kinds. "founder" IS trusted — earlier code treated any
        # non-empty source_agent as untrusted, downgrading founder writes.
        if (kind in PROTECTED_KINDS and classification == "CONFIRMED"
                and source_agent not in ("", "founder")):
            pending_approval = True
            classification = "REPORTED"

        # --- duplicate detection: same kind+subject_key -> update, not duplicate ---
        if dedupe and subject_key:
            sk = subject_key[:200]  # stored truncated; compare the same form
            existing = (await self.db.execute(
                select(BrainRecord).where(
                    BrainRecord.user_id == user_id,
                    BrainRecord.kind == kind,
                    BrainRecord.subject_key == sk,
                    BrainRecord.archived.is_(False),
                )
            )).scalars().first()
            if existing:
                rec = await self.update(
                    user_id, existing.id, content=content, title=title or None,
                    classification=classification, confidence=confidence,
                    source_agent=source_agent, source_ref=source_ref,
                    structured=structured, mission_id=mission_id,
                    pending_approval=pending_approval,
                )
                if rec is not None and rec.pending_approval:
                    await self._ensure_approval(rec)
                return rec

        rec = BrainRecord(
            user_id=user_id, kind=kind, subject_key=subject_key[:200],
            title=title[:300], content=content, structured=structured,
            classification=classification, source_agent=source_agent,
            source_ref=source_ref[:500],
            confidence=max(0.0, min(1.0, confidence)),
            mission_id=mission_id, pending_approval=pending_approval,
            verified=(classification == "CONFIRMED"
                      and source_agent in ("", "founder")),
            created_at=utcnow(), updated_at=utcnow(),
        )
        self.db.add(rec)
        # Embed BEFORE flush: the HTTP embedding call must not run while this
        # session holds the SQLite write lock.
        await self._embed_text(rec)
        await self.db.flush()
        await self._check_contradictions(rec)
        if rec.pending_approval:
            await self._ensure_approval(rec)
        return rec

    async def _ensure_approval(self, rec: BrainRecord) -> None:
        """Every pending_approval record gets exactly one open Approval row —
        dedupe updates and conflict records must not strand records pending
        forever with nothing to resolve."""
        from app.models.system import Approval
        existing = (await self.db.execute(
            select(Approval).where(
                Approval.user_id == rec.user_id,
                Approval.kind == "brain_confirm",
                Approval.status == "PENDING",
            )
        )).scalars().all()
        for a in existing:
            if (a.payload or {}).get("record_id") == rec.id:
                return
        self.db.add(Approval(
            user_id=rec.user_id, kind="brain_confirm",
            title=f"Verify Brain record: {(rec.title or rec.subject_key)[:120]}",
            # Hash pins the approval to the exact content the founder saw —
            # if the record changes before resolution, approval is refused.
            payload={"record_id": rec.id,
                     "content_hash": hashlib.sha256(
                         rec.content.encode()).hexdigest()[:16]},
            status="PENDING",
        ))
        await self.db.flush()

    async def update(
        self,
        user_id: int,
        record_id: int,
        *,
        content: str | None = None,
        title: str | None = None,
        classification: str | None = None,
        confidence: float | None = None,
        source_agent: str = "",
        source_ref: str = "",
        structured: dict | None = None,
        mission_id: int | None = None,
        pending_approval: bool | None = None,
    ) -> BrainRecord | None:
        rec = await self.db.get(BrainRecord, record_id)
        if not rec or rec.user_id != user_id:
            return None
        if classification is not None and classification not in CLASSIFICATIONS:
            classification = None

        # Never silently downgrade a verified/confirmed memory with a
        # lower-trust observation. The founder is exempt — founder edits are
        # authoritative and may reclassify in either direction.
        rank = {"EXTERNAL_SOURCE": 0, "OBSERVED": 1, "REPORTED": 2,
                "INFERRED": 3, "RECOMMENDED": 3, "CONFIRMED": 4}
        if (source_agent != "founder"
                and (rec.verified or rec.classification == "CONFIRMED")
                and classification):
            if rank.get(classification, 0) < rank.get(rec.classification, 0):
                # Keep verified classification; store the conflicting claim
                # as a linked observation instead of overwriting.
                conflict = BrainRecord(
                    user_id=user_id, kind=rec.kind,
                    subject_key=f"{rec.subject_key}::conflict-{record_id}",
                    title=f"Conflicting claim vs #{record_id}",
                    content=content or f"(conflicting update to record #{record_id})",
                    classification=classification or "OBSERVED",
                    source_agent=source_agent, source_ref=source_ref,
                    confidence=confidence if confidence is not None else 0.4,
                    mission_id=mission_id,
                    pending_approval=True, created_at=utcnow(), updated_at=utcnow(),
                )
                self.db.add(conflict)
                await self.db.flush()
                await self.link(user_id, conflict.id, rec.id, "contradicts")
                if conflict.pending_approval:
                    await self._ensure_approval(conflict)
                return rec

        if content is not None:
            rec.content = content
        if title is not None:
            rec.title = title[:300]
        if classification:
            rec.classification = classification
        if confidence is not None:
            rec.confidence = max(0.0, min(1.0, confidence))
        if structured is not None:
            rec.structured = structured
        if source_agent:
            rec.source_agent = source_agent
        if source_ref:
            rec.source_ref = source_ref[:500]
        if mission_id is not None:
            rec.mission_id = mission_id
        # pending_approval is sticky for non-founder writers: an agent
        # dedupe-write must never clear a pending founder-approval state —
        # a stale Approval could then confirm tampered content.
        if pending_approval is not None:
            if (pending_approval or not rec.pending_approval
                    or source_agent in ("", "founder")):
                rec.pending_approval = pending_approval
        if source_agent == "founder":
            # Founder edits are authoritative: CONFIRMED means verified.
            # A content/title edit alone does NOT silently resolve a pending
            # approval — that happens via /approvals resolution or an
            # explicit pending_approval value.
            if classification == "CONFIRMED":
                rec.verified = True
                rec.pending_approval = False
            elif classification:
                rec.verified = False
        rec.updated_at = utcnow()
        await self._embed_text(rec)
        await self.db.flush()
        if rec.pending_approval:
            await self._ensure_approval(rec)
        return rec

    # ---------------- retrieval ----------------

    async def search(
        self,
        user_id: int,
        *,
        query: str = "",
        kind: str = "",
        kinds: list[str] | None = None,
        subject_key: str = "",
        classification: str = "",
        include_pending: bool = False,
        include_archived: bool = False,
        mode: str = "hybrid",
        limit: int = 20,
        min_score: float = 0.0,
    ) -> list[tuple[BrainRecord, float]]:
        """Returns (record, score) pairs. score in [0,1] for semantic hits,
        1.0 for pure keyword matches when embeddings unavailable."""
        stmt = select(BrainRecord).where(BrainRecord.user_id == user_id)
        if not include_pending:
            stmt = stmt.where(BrainRecord.pending_approval.is_(False))
        if not include_archived:
            stmt = stmt.where(BrainRecord.archived.is_(False))
        if kind:
            stmt = stmt.where(BrainRecord.kind == kind)
        # kinds=None -> unrestricted (founder API); kinds=[] -> no access;
        # kinds=[...] -> restricted to those kinds (agent memory_kinds).
        if kinds is not None:
            stmt = stmt.where(BrainRecord.kind.in_(kinds))
        if classification:
            stmt = stmt.where(BrainRecord.classification == classification)
        if subject_key:
            stmt = stmt.where(BrainRecord.subject_key == subject_key)

        # No query: return most recent records matching filters.
        if not query:
            stmt = stmt.order_by(BrainRecord.created_at.desc()).limit(limit)
            recs = list((await self.db.execute(stmt)).scalars().all())
            return [(r, 0.0) for r in recs]

        # Keyword candidates — per-term matching with coverage scoring so
        # multi-word queries don't require an exact phrase.
        terms = [t for t in query.lower().split() if len(t) > 2][:8]
        kw: list[BrainRecord] = []
        coverage: dict[int, float] = {}
        if terms:
            def _term_clauses(t: str):
                like = f"%{t}%"
                return or_(BrainRecord.content.ilike(like),
                           BrainRecord.title.ilike(like),
                           BrainRecord.subject_key.ilike(like))
            stmt_kw = (stmt.where(or_(*[_term_clauses(t) for t in terms]))
                       .order_by(BrainRecord.updated_at.desc()).limit(1000))
            kw = list((await self.db.execute(stmt_kw)).scalars().all())
            for r in kw:
                hay = f"{r.title} {r.subject_key} {r.content}".lower()
                coverage[r.id] = sum(1 for t in terms if t in hay) / len(terms)
        kw_ids = {r.id for r in kw}

        semantic: dict[int, float] = {}
        if mode in ("hybrid", "semantic") and query and get_settings().embedding_enabled:
            qemb = await self._embedder.embed(query)
            if qemb is not None:
                # Score candidate records that have embeddings. Bounded scan:
                # only embedded records, most recently updated first, capped —
                # an ever-growing Brain must not make every query O(N) over
                # the full table with JSON deserialization per row.
                scan = (stmt.where(BrainRecord.embedding != "")
                        .order_by(BrainRecord.updated_at.desc())
                        .limit(5000))
                all_recs = list((await self.db.execute(scan)).scalars().all())
                for r in all_recs:
                    if not r.embedding:
                        continue
                    try:
                        semb = json.loads(r.embedding)
                    except Exception:
                        continue
                    sim = _cosine(qemb, semb)
                    if sim > 0.25:
                        semantic[r.id] = sim

        # Merge: semantic hits + keyword hits.
        merged: dict[int, tuple[BrainRecord, float]] = {}
        for r in kw:
            cov = coverage.get(r.id, 0.0)
            kw_score = 0.3 + 0.6 * cov  # full term coverage ~0.9
            merged[r.id] = (r, max(semantic.get(r.id, 0.0), kw_score))
        if semantic:
            # fetch semantic-only records
            sem_ids = [rid for rid in semantic if rid not in merged]
            if sem_ids:
                sem_recs = (await self.db.execute(
                    select(BrainRecord).where(BrainRecord.id.in_(sem_ids))
                )).scalars().all()
                for r in sem_recs:
                    merged[r.id] = (r, semantic[r.id])
        # pure keyword mode: score = term coverage
        if mode == "keyword":
            merged = {rid: (r, coverage.get(rid, 0.0))
                      for rid, (r, _) in merged.items() if rid in kw_ids}

        ranked = sorted(merged.values(), key=lambda x: x[1], reverse=True)
        ranked = [(r, s) for r, s in ranked if s >= min_score]
        return ranked[:limit]

    async def search_records(self, user_id: int, **kw) -> list[BrainRecord]:
        return [r for r, _ in await self.search(user_id, **kw)]

    async def recall_for_task(
        self,
        user_id: int,
        *,
        agent_id: str,
        task_id: int | None,
        mission_id: int | None,
        query: str,
        kinds: list[str] | None = None,
        limit: int = 6,
    ) -> list[BrainRecord]:
        """Agent-scoped retrieval: respects memory_kinds permission, logs recalls."""
        hits = await self.search(
            user_id, query=query, kinds=kinds, mode="hybrid", limit=limit * 2,
        )
        # Prefer high-value kinds (decisions, preferences, projects) on ties.
        priority = {"decision": 0, "preference": 1, "project": 2, "instruction": 3,
                    "goal": 3, "lesson": 4, "fact": 5, "entity": 6}
        # Score-primary ranking; kind priority only breaks near-ties so a
        # high-relevance fact still beats a low-relevance decision.
        hits.sort(key=lambda x: (-x[1], priority.get(x[0].kind, 9)))
        chosen = hits[:limit]
        for r, score in chosen:
            self.db.add(MemoryRecall(
                user_id=user_id, task_id=task_id, mission_id=mission_id,
                agent_id=agent_id, record_id=r.id, score=round(score, 4),
                mode="hybrid",
            ))
        await self.db.flush()
        return [r for r, _ in chosen]

    async def recalls(self, user_id: int, *, task_id: int | None = None,
                      agent_id: str = "", limit: int = 100) -> list[MemoryRecall]:
        stmt = select(MemoryRecall).where(MemoryRecall.user_id == user_id)
        if task_id is not None:
            stmt = stmt.where(MemoryRecall.task_id == task_id)
        if agent_id:
            stmt = stmt.where(MemoryRecall.agent_id == agent_id)
        stmt = stmt.order_by(MemoryRecall.id.desc()).limit(limit)
        return list((await self.db.execute(stmt)).scalars().all())

    # ---------------- relationships ----------------

    async def link(self, user_id: int, from_id: int, to_id: int,
                   relation: str = "related") -> BrainLink | None:
        rel = relation if relation in RELATIONS else "related"
        # Both endpoints must exist and belong to this user — agents must not
        # be able to create dangling or cross-tenant links.
        for rid in (from_id, to_id):
            rec = await self.db.get(BrainRecord, rid)
            if not rec or rec.user_id != user_id:
                return None
        # avoid duplicate links
        existing = (await self.db.execute(
            select(BrainLink).where(
                BrainLink.user_id == user_id,
                BrainLink.from_record_id == from_id,
                BrainLink.to_record_id == to_id,
                BrainLink.relation == rel,
            )
        )).scalar_one_or_none()
        if existing:
            return existing
        link = BrainLink(user_id=user_id, from_record_id=from_id,
                         to_record_id=to_id, relation=rel)
        self.db.add(link)
        await self.db.flush()
        return link

    async def related(self, user_id: int, record_id: int) -> list[dict]:
        """Bidirectional neighbourhood: returns linked records with direction."""
        links = await self.links_for(user_id, record_id)
        out = []
        for l in links:
            other_id = l.to_record_id if l.from_record_id == record_id else l.from_record_id
            other = await self.db.get(BrainRecord, other_id)
            if other and other.user_id == user_id:
                out.append({
                    "link_id": l.id, "relation": l.relation,
                    "direction": "out" if l.from_record_id == record_id else "in",
                    "record": {
                        "id": other.id, "kind": other.kind,
                        "subject_key": other.subject_key, "title": other.title,
                        "classification": other.classification,
                        "confidence": other.confidence, "verified": other.verified,
                        "archived": other.archived,
                    },
                })
        return out

    async def graph(self, user_id: int, limit: int = 300) -> dict:
        recs = await self.search_records(user_id, limit=limit,
                                       include_archived=True)
        ids = {r.id for r in recs}
        links = (await self.db.execute(
            select(BrainLink).where(BrainLink.user_id == user_id)
        )).scalars().all()
        edges = [{"id": l.id, "source": l.from_record_id, "target": l.to_record_id,
                  "relation": l.relation}
                 for l in links if l.from_record_id in ids and l.to_record_id in ids]
        return {
            "nodes": [{
                "id": r.id, "kind": r.kind, "label": r.title or r.subject_key,
                "classification": r.classification, "verified": r.verified,
                "archived": r.archived, "confidence": r.confidence,
            } for r in recs],
            "edges": edges,
        }

    # ---------------- lifecycle ----------------

    async def archive(self, user_id: int, record_id: int,
                      archived: bool = True) -> BrainRecord | None:
        rec = await self.db.get(BrainRecord, record_id)
        if rec and rec.user_id == user_id:
            rec.archived = archived
            rec.updated_at = utcnow()
            await self.db.flush()
        return rec

    async def verify(self, user_id: int, record_id: int) -> BrainRecord | None:
        rec = await self.db.get(BrainRecord, record_id)
        if rec and rec.user_id == user_id:
            rec.verified = True
            if rec.classification != "CONFIRMED":
                rec.classification = "CONFIRMED"
            rec.pending_approval = False
            rec.updated_at = utcnow()
            await self.db.flush()
        return rec

    async def supersede(self, user_id: int, old_id: int, new_id: int) -> bool:
        if old_id == new_id:
            return False
        old = await self.db.get(BrainRecord, old_id)
        new = await self.db.get(BrainRecord, new_id)
        if not old or not new or old.user_id != user_id or new.user_id != user_id:
            return False
        old.superseded_by = new_id
        old.archived = True
        old.updated_at = utcnow()
        await self.link(user_id, new_id, old_id, "related")
        await self.db.flush()
        return True

    async def delete(self, user_id: int, record_id: int) -> bool:
        rec = await self.db.get(BrainRecord, record_id)
        if not rec or rec.user_id != user_id:
            return False
        await self.db.delete(rec)
        await self.db.flush()
        return True

    async def rebuild_embeddings(self, user_id: int, limit: int = 200) -> dict:
        """Backfill embeddings for records missing them. Bounded per call."""
        stmt = select(BrainRecord).where(
            BrainRecord.user_id == user_id,
            BrainRecord.embedding == "",
        ).limit(limit)
        recs = list((await self.db.execute(stmt)).scalars().all())
        done = failed = 0
        for r in recs:
            emb = await self._embedder.embed(f"{r.title}\n{r.content}")
            if emb is not None:
                r.embedding = json.dumps(emb)
                r.embedding_model = self._embedder.model
                r.content_hash = content_hash(r.content + "|" + (r.title or ""))
                done += 1
            else:
                failed += 1
        await self.db.flush()
        return {"embedded": done, "failed": failed, "remaining_estimate": None}

    async def embedding_status(self, user_id: int) -> dict:
        from sqlalchemy import func
        total = (await self.db.execute(
            select(func.count(BrainRecord.id)).where(BrainRecord.user_id == user_id)
        )).scalar_one()
        embedded = (await self.db.execute(
            select(func.count(BrainRecord.id)).where(
                BrainRecord.user_id == user_id, BrainRecord.embedding != "")
        )).scalar_one()
        return {
            "total": total, "embedded": embedded,
            "embedding_model": self._embedder.model,
            "available": await self._embedder.available(),
        }

    # ---------------- internals ----------------

    async def _check_contradictions(self, rec: BrainRecord) -> None:
        """Naive contradiction detection: same subject_key, opposing claims.
        Flags via 'contradicts' link when a verified/confirmed record exists
        and the new one conflicts in classification trust direction."""
        if not rec.subject_key:
            return
        siblings = (await self.db.execute(
            select(BrainRecord).where(
                BrainRecord.user_id == rec.user_id,
                BrainRecord.subject_key == rec.subject_key,
                BrainRecord.id != rec.id,
                BrainRecord.archived.is_(False),
            )
        )).scalars().all()
        for sib in siblings:
            # Opposite polarity heuristic on a small set of contrastive terms.
            def _polarity(text: str) -> int:
                t = text.lower()
                pos = sum(t.count(w) for w in
                          ("not ", "no ", "never", "cannot", "won't", "isn't", "don't"))
                return -1 if pos else 1
            if (_polarity(rec.content) != _polarity(sib.content)
                    and rec.classification in ("OBSERVED", "REPORTED")
                    and sib.classification in ("CONFIRMED", "REPORTED")):
                await self.link(rec.user_id, rec.id, sib.id, "contradicts")

    async def get(self, user_id: int, record_id: int) -> BrainRecord | None:
        rec = await self.db.get(BrainRecord, record_id)
        if rec and rec.user_id == user_id:
            return rec
        return None

    async def links_for(self, user_id: int, record_id: int) -> list[BrainLink]:
        stmt = select(BrainLink).where(
            BrainLink.user_id == user_id,
            or_(BrainLink.from_record_id == record_id, BrainLink.to_record_id == record_id),
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def pending_approvals(self, user_id: int) -> list[BrainRecord]:
        stmt = select(BrainRecord).where(
            BrainRecord.user_id == user_id,
            BrainRecord.pending_approval.is_(True),
            BrainRecord.archived.is_(False),
        ).order_by(BrainRecord.created_at.desc()).limit(200)
        return list((await self.db.execute(stmt)).scalars().all())
