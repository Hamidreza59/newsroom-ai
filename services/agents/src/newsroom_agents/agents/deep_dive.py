"""Theo's Deep Dive: one story, one LLM call, about 60 seconds of context and analysis."""

from __future__ import annotations

import re
from dataclasses import dataclass

from newsroom_core.config import DEEP_DIVE_DISCLAIMER as DISCLAIMER_LINE
from newsroom_core.models import (
    DeepDiveCopy,
    DeepDiveSegment,
    DeskName,
    DeskReport,
    Line,
    MarketSnapshot,
    NewsItem,
    Quote,
)
from newsroom_core.text import short_phrase

from newsroom_agents.agents.base import Agent
from newsroom_agents.agents.scriptwriter import first_sentences
from newsroom_agents.guardrails import (
    UNTRUSTED_NOTICE,
    as_data,
    policy_violation,
    sanitize_untrusted,
)

DIVE_MIN_WORDS, DIVE_MAX_WORDS = 140, 170
LLM_MIN_WORDS = 115
TRACKS: dict[DeskName, str] = {"finance": "markets", "ai": "ai", "bio": "bio"}
GENERIC = [
    ("What to watch next is whether further reporting confirms the details and how the "
     "companies, regulators and customers involved respond."),
    "This story is still developing, so check the original source for the latest updates.",
    "It is worth separating what has been confirmed from what is still only expected.",
    ("Early reports often change as more details come out, so the first version of a story is "
     "rarely the last."),
    "The practical question is what changes in the weeks ahead and who is affected first.",
    "Context matters here, because a single announcement rarely tells the whole story on its own.",
]
GENERIC_TEXT = " ".join(GENERIC)
INDEX_ALIASES = {"S&P 500": "S&P 500", "Nasdaq": "Nasdaq", "Dow Jones": "Dow Jones", "Dow": "Dow Jones"}
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_RE.split(text.strip()) if s]


def words(parts: list[list[str]]) -> int:
    return sum(len(s.split()) for beat in parts for s in beat)


def is_markets(desk: DeskName, item: NewsItem) -> bool:
    return desk == "finance" or "markets" in item.tags


def fit_beats(copy: DeepDiveCopy, markets: bool) -> list[list[str]]:
    """Three beats of sentences, trimmed to the word cap, ending with the disclaimer on markets."""
    beats = [sentences(copy.happened), sentences(copy.matters), sentences(copy.watch)]
    beats = [[s for s in b if "financial advice" not in s.lower()] for b in beats]
    cap = DIVE_MAX_WORDS - (len(DISCLAIMER_LINE.split()) if markets else 0)
    while words(beats) > cap:
        longest = max(range(3), key=lambda i: (len(beats[i]) > 1, words([beats[i]])))
        if len(beats[longest]) <= 1:
            break
        beats[longest].pop()
    if markets:
        beats[2].append(DISCLAIMER_LINE)
    return beats


@dataclass
class DeepDiveResult:
    segment: DeepDiveSegment
    material: str
    fallback: DeepDiveSegment


class DeepDive(Agent):
    role = "deep-dive"
    tier = "smart"

    @staticmethod
    def choose(reports: list[DeskReport], main_ids: set[str],
               ) -> tuple[NewsItem, DeskName, str] | None:
        """Strongest desk story outside the rundown; if every candidate is on air, the strongest of those."""
        best: tuple[float, NewsItem, DeskName, str] | None = None
        for report in reports:
            by_id = {i.id: i for i in report.pool}
            for rank, story in enumerate(report.stories):
                item = by_id.get(story.item_id)
                if not item:
                    continue
                score = (item.score + 0.15 * (item.coverage - 1) + (0.2 if rank == 0 else 0.0)
                         + (100.0 if item.id not in main_ids else 0.0))
                if best is None or score > best[0]:
                    best = (score, item, report.desk, story.why_it_matters)
        return best[1:] if best else None

    async def run(self, reports: list[DeskReport], main_items: list[NewsItem],
                  snap: MarketSnapshot | None, show_date: str,
                  ) -> DeepDiveResult | None:
        picked = self.choose(reports, {i.id for i in main_items})
        if not picked:
            return None
        item, desk, why = picked
        known = next((i for i in main_items if i.id == item.id), item)
        details = await self.tools.call("get_article_details", url=item.url)
        description, _ = sanitize_untrusted(details.get("description", ""))
        summary = description if len(description) > len(known.summary) and not policy_violation(
            description) else known.summary
        query = f"{item.title}. {summary}"
        background = await self.tools.call("search_explainers", query=query, k=2,
                                           track=TRACKS[desk]) or await self.tools.call(
            "search_explainers", query=query, k=2)
        earlier = await self.tools.call("search_news_archive", query=query, k=3, days=30,
                                        before=show_date)
        earlier_titles = [h["title"] for h in earlier if h["title"] and h["title"] != item.title]
        context = [f"{b['title']}. {b['text']}" for b in background[:1]]
        material = " ".join([
            f"{item.title}. {summary}", f"Outlet: {item.source}.", why,
            *context, *earlier_titles, GENERIC_TEXT])
        markets = is_markets(desk, item)
        guide = await self.style("story length tone attribution numbers", k=2)
        system = (
            f"You write the Deep Dive segment of '{self.show_name}', delivered by "
            f"{self.anchors['c']}, a senior analyst in his own studio. Write about 150 words "
            "spoken in plain words, in three parts: happened (what happened, 2 or 3 sentences, "
            "name the outlet), matters (why it matters, 2 or 3 sentences) and watch (what to "
            "watch next, 2 sentences). Total 140 to 170 words. "
            f"STRICT: use only facts from the material; add no names, numbers, dates or claims "
            "that are not in it. What to watch next may only point at developments the material "
            "implies, never predictions or advice. No hype words, no investment advice. "
            f"Title: a short headline. point_happened, point_matters and point_watch are the "
            f"on-screen notes for the three parts: at most 12 words each, plain phrases that "
            f"are not copied from the script.\nStyle rules:\n{guide}\n" + UNTRUSTED_NOTICE)
        user = as_data("source", "\n".join([
            f"Outlet: {item.source}", f"Title: {item.title}", f"Summary: {summary}",
            f"Desk note: {why}",
            *(f"Background: {c}" for c in context),
            *(f"Earlier coverage: {t}" for t in earlier_titles)]))
        self.log.info("writing deep dive: %s", item.title[:60])
        copy = await self.ask(system, user, DeepDiveCopy,
                              lambda: self.fallback(item, summary, why, context, earlier_titles))
        chart = self.chart_symbol(item, summary, desk, snap) if snap else None

        def segment(c: DeepDiveCopy) -> DeepDiveSegment:
            beats = fit_beats(c, markets)
            return DeepDiveSegment(
                story_id=item.id, desk=desk, title=c.title,
                points=[short_phrase(p) for p in (c.point_happened, c.point_matters, c.point_watch)],
                lines=[Line(speaker="c", text=" ".join(b)) for b in beats if b],
                source=item.source, url=item.url, category=item.category, chart_symbol=chart,
                markets=markets)

        backup = segment(self.fallback(item, summary, why, context, earlier_titles))
        chosen = segment(copy)
        if len(chosen.narration.split()) < LLM_MIN_WORDS:
            self.guard.add("output", "deep_dive_too_short", "warn", self.role, item.title)
            chosen = backup
        return DeepDiveResult(chosen, material, backup)

    def fallback(self, item: NewsItem, summary: str, why: str, context: list[str],
                 earlier: list[str]) -> DeepDiveCopy:
        happened = [f"{item.source} reports: {item.title.rstrip('.')}.", *first_sentences(summary, 3)]
        background = [s for c in context for s in sentences(c.split(". ", 1)[-1])[:3]]
        matters = [s for s in [*sentences(why), *background] if s not in happened]
        watch = [GENERIC[0]]
        if earlier:
            watch.append(f"We covered a related story earlier: {earlier[0].rstrip('.')}.")
        watch.append(GENERIC[1])
        beats = [happened, matters, watch]
        for extra in GENERIC[2:]:
            if words(beats) >= DIVE_MIN_WORDS:
                break
            beats[1].append(extra)
        point_happened, point_matters, point_watch = self.fallback_points(summary, why, context)
        return DeepDiveCopy(title=item.title, point_happened=point_happened,
                            point_matters=point_matters, point_watch=point_watch,
                            happened=" ".join(beats[0]), matters=" ".join(beats[1]),
                            watch=" ".join(beats[2]))

    @staticmethod
    def fallback_points(summary: str, why: str, context: list[str]) -> list[str]:
        background = sentences(context[0].split(". ", 1)[-1]) if context else []
        return [short_phrase((first_sentences(summary, 1) or [why])[0]),
                short_phrase((background or sentences(why) or [summary])[0]),
                "Watch for follow-up reporting"]

    @staticmethod
    def chart_symbol(item: NewsItem, summary: str, desk: DeskName, snap: MarketSnapshot,
                     ) -> str | None:
        """A watchlist company or index named in the story; the S&P 500 for finance stories."""
        text = f"{item.title}. {summary}"
        quotes: list[Quote] = [*snap.watchlist, *snap.indices]
        found: list[tuple[int, Quote]] = []
        for q in quotes:
            names = [q.name, q.symbol] + [a for a, n in INDEX_ALIASES.items() if n == q.name]
            for name in names:
                m = re.search(rf"(?<![\w&]){re.escape(name)}(?![\w&])", text)
                if m and q.series:
                    found.append((m.start(), q))
        if found:
            return min(found, key=lambda f: f[0])[1].symbol
        if desk == "finance" and snap.indices and snap.indices[0].series:
            return snap.indices[0].symbol
        return None
