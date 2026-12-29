"""Assignment editor: deterministic rundown from the three desks' filings (no LLM)."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any

from newsroom_core.models import DeskName, DeskReport, NewsItem

from newsroom_agents.agents.desks import overlaps
from newsroom_agents.guardrails import GuardrailLog, policy_violation, sanitize_untrusted

REPEAT_THRESHOLD = 0.8
FOLLOW_UP_THRESHOLD = 0.55
DESK_ORDER: tuple[DeskName, ...] = ("finance", "ai", "bio")

log = logging.getLogger("newsroom.assignment-editor")


@dataclass
class Rundown:
    items: list[NewsItem] = field(default_factory=list)
    desks: dict[str, DeskName] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)


class AssignmentEditor:
    role = "assignment-editor"

    def __init__(self, tools: Any, guard: GuardrailLog):
        self.tools = tools
        self.guard = guard

    async def run(self, reports: list[DeskReport], count: int, show_date: str,
                  limits: dict[DeskName, int] | None = None) -> Rundown:
        limits = limits or {}
        queues = {r.desk: self._queue(r) for r in reports}
        notes = {s.item_id: s.why_it_matters for r in reports for s in r.stories}
        chosen: list[tuple[NewsItem, DeskName]] = []
        checked: dict[str, NewsItem | None] = {}

        async def fresh(item: NewsItem) -> NewsItem | None:
            if item.id not in checked:
                checked[item.id] = await self._against_archive(item, show_date)
            return checked[item.id]

        async def take(desk: DeskName, cap: int) -> bool:
            if sum(1 for _, d in chosen if d == desk) >= min(cap, limits.get(desk, cap)):
                return False
            queue = queues.get(desk, [])
            while queue:
                item = queue.pop(0)
                if any(item.id == c.id for c, _ in chosen) or overlaps(item, [c for c, _ in chosen]):
                    continue
                if fresh_item := await fresh(item):
                    chosen.append((fresh_item, desk))
                    return True
            return False

        for desk in DESK_ORDER:
            if len(chosen) < count:
                await take(desk, 1)
        for cap in (math.ceil(count / len(DESK_ORDER)), count):
            progress = True
            while len(chosen) < count and progress:
                progress = False
                for desk in self._by_strength(queues):
                    if len(chosen) < count and await take(desk, cap):
                        progress = True

        ordered = self._flow(chosen)
        log.info("rundown: %s", "; ".join(f"[{d}] {i.title[:45]}" for i, d in ordered))
        items = [await self.enrich(i) for i, _ in ordered]
        return Rundown(items=items, desks={i.id: d for i, d in ordered},
                       notes={i.id: notes[i.id] for i, _ in ordered if i.id in notes})

    async def replacement(self, reports: list[DeskReport], chosen: dict[str, DeskName],
                          items: list[NewsItem], failed: NewsItem, exclude: set[str],
                          show_date: str, limits: dict[DeskName, int] | None = None,
                          ) -> tuple[NewsItem, DeskName] | None:
        """Next-best unused candidate for a failed story: same desk first, then any desk in balance."""
        limits = limits or {}
        desk = chosen[failed.id]
        kept = [i for i in items if i.id != failed.id]
        kept_desks = [chosen[i.id] for i in kept]
        queues = {r.desk: self._queue(r) for r in reports}
        cap = math.ceil(len(items) / len(DESK_ORDER))
        order = [desk, *self._by_strength({d: q for d, q in queues.items() if d != desk})]
        for d in order:
            if d != desk and (kept_desks.count(d) >= min(cap, limits.get(d, cap))):
                continue
            for item in queues.get(d, []):
                if item.id in exclude or item.id == failed.id or overlaps(item, [*kept, failed]):
                    continue
                if fresh := await self._against_archive(item, show_date):
                    log.info("replacement for '%s': [%s] %s", failed.title[:45], d, item.title[:45])
                    return await self.enrich(fresh), d
        return None

    @staticmethod
    def _queue(report: DeskReport) -> list[NewsItem]:
        by_id = {i.id: i for i in report.pool}
        picked = [by_id[s.item_id] for s in report.stories if s.item_id in by_id]
        rest = sorted((i for i in report.pool if i not in picked), key=lambda i: -i.score)
        return [*picked, *rest]

    @staticmethod
    def _by_strength(queues: dict[DeskName, list[NewsItem]]) -> list[DeskName]:
        return sorted((d for d, q in queues.items() if q), key=lambda d: -queues[d][0].score)

    async def _against_archive(self, item: NewsItem, show_date: str) -> NewsItem | None:
        hits = await self.tools.call(
            "search_news_archive", query=f"{item.title}. {item.summary}", k=1, days=7,
            before=show_date)
        best = hits[0]["similarity"] if hits else 0.0
        if best >= REPEAT_THRESHOLD:
            log.info("skip repeat (%.2f): %s", best, item.title)
            return None
        return item.model_copy(update={"follow_up": best >= FOLLOW_UP_THRESHOLD})

    @staticmethod
    def _flow(chosen: list[tuple[NewsItem, DeskName]]) -> list[tuple[NewsItem, DeskName]]:
        """Lead with the strongest story, then avoid back-to-back stories from the same desk."""
        rest = sorted(chosen, key=lambda c: -c[0].score)
        out = [rest.pop(0)] if rest else []
        while rest:
            nxt = next((c for c in rest if c[1] != out[-1][1]), rest[0])
            rest.remove(nxt)
            out.append(nxt)
        return out

    async def enrich(self, item: NewsItem) -> NewsItem:
        details = await self.tools.call("get_article_details", url=item.url)
        update: dict = {}
        description, flagged = sanitize_untrusted(details.get("description", ""))
        if flagged:
            self.guard.add("input", "prompt_injection", "warn", self.role, item.url)
        if policy_violation(description):
            description = ""
        if len(description) > len(item.summary):
            update["summary"] = description
        site = details.get("site_name", "").strip()
        if site and 2 <= len(site) <= 40 and not item.from_feed:
            update["source"] = site
        return item.model_copy(update=update) if update else item
