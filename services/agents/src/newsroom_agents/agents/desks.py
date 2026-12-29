"""The three specialist desks: each reads only its own beat and files 2 or 3 top stories."""

from __future__ import annotations

import re
from typing import ClassVar

from newsroom_core.models import DeskName, DeskPicks, DeskReport, DeskStory, NewsItem
from newsroom_core.text import tokens

from newsroom_agents.agents.base import Agent
from newsroom_agents.agents.editor import check_language, check_text_grounding
from newsroom_agents.agents.scriptwriter import first_sentences
from newsroom_agents.guardrails import (
    UNTRUSTED_NOTICE,
    GuardrailLog,
    as_data,
    policy_violation,
    political_hit,
    sanitize_untrusted,
)

PRICE_NEWS_RE = re.compile(
    r"\b(stocks?|shares|s&p|nasdaq|dow|wall street|rall(?:y|ies|ied)|sell-?off|futures|"
    r"indices|index|yields?|bull(?:ish)?|bear(?:ish)?|closing bell|premarket|pre-market|"
    r"price targets?|market (?:close|open|wrap))\b", re.IGNORECASE)
POOL_SIZE = 12
MAX_PICKS = 3


def overlaps(item: NewsItem, others: list[NewsItem]) -> bool:
    t = tokens(item.title)
    return any(len(t & tokens(o.title)) >= 2 for o in others)


def dedupe(items: list[NewsItem]) -> list[NewsItem]:
    out: list[NewsItem] = []
    for item in items:
        if not overlaps(item, out):
            out.append(item)
    return out


def screen(item: NewsItem, guard: GuardrailLog, role: str) -> NewsItem | None:
    """Input guardrails: content policy and prompt-injection hygiene for untrusted web text."""
    if rule := policy_violation(f"{item.title} {item.summary}"):
        guard.add("policy", rule, "block", role, item.title)
        return None
    if guard.exclude_politics and (word := political_hit(f"{item.title} {item.summary}")):
        guard.add("policy", "political_story_blocked", "warn", role, f"{word}: {item.title}")
        return None
    title, t_flag = sanitize_untrusted(item.title, 200)
    summary, s_flag = sanitize_untrusted(item.summary)
    if t_flag or s_flag:
        guard.add("input", "prompt_injection", "warn", role, item.title)
    return item.model_copy(update={"title": title, "summary": summary})


class Desk(Agent):
    role: ClassVar[str] = "desk"
    desk: ClassVar[DeskName]
    beat: ClassVar[str] = ""

    async def run(self, hours: int = 36, no_price: bool = False) -> DeskReport:
        raw = await self.tools.call("get_desk_news", desk=self.desk, hours=hours, limit=15)
        screened = (screen(NewsItem.model_validate(r), self.guard, self.role) for r in raw)
        pool = dedupe([c for c in screened if c])
        if no_price:
            pool = [i for i in pool if not PRICE_NEWS_RE.search(f"{i.title} {i.summary}")]
        pool = pool[:POOL_SIZE]
        self.log.info("%s desk: %d candidate stories", self.desk, len(pool))
        if not pool:
            return DeskReport(desk=self.desk, stories=[], pool=[])
        listing = as_data("source", "\n".join(
            f"{i.id} | {i.source} | covered by {i.coverage} outlets | {i.url} | {i.title} — "
            f"{i.summary[:160]}" for i in pool))
        system = (
            f"You are the {self.desk} desk editor of a daily markets and AI/tech news show, "
            f"covering {self.beat}. From the candidates, choose the 2 or 3 most newsworthy "
            "stories, best first. Prefer real news (results, launches, rulings, deals, data) over "
            "opinion, guides and listicles. Never pick two stories about the same event. For each: "
            "item_id exactly as listed, title, urls copied from the listing (never invented), and "
            "why_it_matters in at most two short sentences using only facts from the listing. "
            "Skip political stories (elections, campaigns, donations, politicians' conduct or "
            "statements, lobbying); neutral regulatory facts that move markets are fine. "
            + ("U.S. markets are closed today: skip stories about price moves, rallies, "
               "sell-offs or index levels. " if no_price else "")
            + UNTRUSTED_NOTICE)
        picks = await self.ask(system, f"Candidate stories:\n{listing}", DeskPicks,
                               lambda: self.fallback(pool))
        return DeskReport(desk=self.desk, stories=self.validate(picks, pool), pool=pool)

    def validate(self, picks: DeskPicks, pool: list[NewsItem]) -> list[DeskStory]:
        """Everything on the report comes from the tool results: ids, titles and URLs."""
        by_id = {i.id: i for i in pool}
        chosen: list[NewsItem] = []
        stories: list[DeskStory] = []
        for pick in picks.stories:
            item = by_id.get(pick.item_id)
            if not item or item in chosen or overlaps(item, chosen):
                continue
            urls = [u for u in dict.fromkeys(pick.urls) if u == item.url]
            if len(urls) != len(set(pick.urls)):
                self.guard.add("output", "desk_url_removed", "warn", self.role, item.title)
            chosen.append(item)
            stories.append(DeskStory(item_id=item.id, title=item.title, urls=urls or [item.url],
                                     why_it_matters=self.why(pick.why_it_matters, item)))
        for item in pool:
            if len(stories) >= 2:
                break
            if item not in chosen and not overlaps(item, chosen):
                chosen.append(item)
                stories.append(self.story(item))
        return stories[:MAX_PICKS]

    def why(self, text: str, item: NewsItem) -> str:
        text = " ".join(first_sentences(text, 2))
        material = f"{item.title}. {item.summary} {item.source}"
        if not text or check_language(text) or check_text_grounding(text, material):
            self.guard.add("output", "desk_why_replaced", "warn", self.role, item.title)
            return self.fallback_why(item)
        return text

    @staticmethod
    def fallback_why(item: NewsItem) -> str:
        return (first_sentences(item.summary, 1) or [item.title.rstrip(".") + "."])[0]

    def story(self, item: NewsItem) -> DeskStory:
        return DeskStory(item_id=item.id, title=item.title, urls=[item.url],
                         why_it_matters=self.fallback_why(item))

    def fallback(self, pool: list[NewsItem]) -> DeskPicks:
        return DeskPicks(stories=[self.story(i) for i in pool[:MAX_PICKS]])


class FinanceDesk(Desk):
    role = "finance-desk"
    desk = "finance"
    beat = "markets, earnings, central banks and deals"


class AiDesk(Desk):
    role = "ai-desk"
    desk = "ai"
    beat = "AI models, software, chips and big tech"


class BioDesk(Desk):
    role = "bio-desk"
    desk = "bio"
    beat = "biotech, pharma, FDA decisions and clinical trials"
