from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import date

from newsroom_core.calendar import closed_line
from newsroom_core.models import (
    BookendCopy,
    Line,
    MarketBrief,
    NewsItem,
    NewsSegment,
    ShowScript,
    StoryBatch,
    StoryBatchItem,
    StoryCopy,
)
from newsroom_core.text import short_phrase

from newsroom_agents.agents.base import Agent
from newsroom_agents.guardrails import UNTRUSTED_NOTICE, as_data

MAX_STORY_CALLS = 3
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def first_sentences(text: str, n: int) -> list[str]:
    return [s for s in SENTENCE_RE.split(text.strip()) if s][:n]


def lead_for(index: int) -> str:
    """Stories alternate between the anchors, starting with anchor "a"."""
    return "a" if index % 2 == 0 else "b"


class NoLlmCopy(Exception):
    pass


class Scriptwriter(Agent):
    role = "scriptwriter"

    async def write_story(self, item: NewsItem, index: int, feedback: str = "",
                          note: str = "") -> NewsSegment:
        return (await self._write_batch([item], index, {item.id: note} if note else {},
                                        feedback))[0]

    async def write_replacement(self, item: NewsItem, index: int, note: str = "",
                                ) -> NewsSegment | None:
        """One LLM-written story; None when the model could not produce it (no fallback copy)."""
        def unavailable() -> StoryBatch:
            raise NoLlmCopy

        try:
            [seg] = await self._write_batch([item], index, {item.id: note} if note else {},
                                            fallback=unavailable, strict=True)
        except NoLlmCopy:
            return None
        return seg

    async def write_stories(self, items: list[NewsItem], notes: dict[str, str] | None = None,
                            ) -> list[NewsSegment]:
        """All stories in at most MAX_STORY_CALLS LLM calls."""
        size = max(1, math.ceil(len(items) / MAX_STORY_CALLS))
        out: list[NewsSegment] = []
        for start in range(0, len(items), size):
            self.log.info("writing stories %d-%d", start + 1, min(start + size, len(items)))
            out += await self._write_batch(items[start:start + size], start, notes or {})
        return out

    async def _write_batch(self, items: list[NewsItem], first: int, notes: dict[str, str],
                           feedback: str = "", fallback: Callable[[], StoryBatch] | None = None,
                           strict: bool = False) -> list[NewsSegment]:
        guide = await self.style("story length attribution follow-up on-screen text", k=3)
        system = (
            f"You write news copy for '{self.show_name}'.\n{self.cast()}\n"
            f"Style rules:\n{guide}\n"
            "Write every story listed, in order, as 2 or 3 dialogue lines, 35 to 55 words in "
            "total. The lead anchor named for the story reports it and names the outlet. The other "
            "anchor adds one short reaction or question, at most 12 words, with no new facts. The "
            "lead may answer in one short line, only from the material. "
            "STRICT: every fact must come from that story's title, summary or desk note. Do not "
            "add background, dates, people, reasons or numbers that are not in the material; if the "
            "material is thin, write less. Never mix facts between stories. Headline: max 55 "
            "characters. Points: exactly 3 short fragments, max 70 characters each, also only from "
            "the material. Return one entry per story with its story_id exactly as given. "
            + UNTRUSTED_NOTICE)
        blocks = []
        for n, item in enumerate(items):
            lead = lead_for(first + n)
            co = "b" if lead == "a" else "a"
            blocks.append(as_data("source", (
                f"story_id: {item.id}\nLead anchor: {self.anchors[lead]} (speaker \"{lead}\"); "
                f"other anchor: {self.anchors[co]} (speaker \"{co}\")\n"
                f"Outlet: {item.source}\nCategory: {item.category}\nTitle: {item.title}\n"
                f"Summary: {item.summary or '(no summary, use the title only)'}"
                + (f"\nDesk note: {notes[item.id]}" if notes.get(item.id) else "")))
                + f"\nFollow-up to a story covered earlier this week: "
                  f"{'yes' if item.follow_up else 'no'}")
        user = "\n\n".join(blocks)
        if feedback:
            user += f"\n\nThe editor rejected your previous draft. Fix these issues:\n{feedback}"
        batch = await self.ask(system, user, StoryBatch, fallback or (lambda: StoryBatch(stories=[
            StoryBatchItem(story_id=i.id, **self.fallback_story(i, first + n).model_dump())
            for n, i in enumerate(items)])))
        by_id = {c.story_id: c for c in batch.stories}
        segments = []
        for n, item in enumerate(items):
            copy = by_id.get(item.id)
            if copy is None and strict:
                raise NoLlmCopy
            if copy is None:
                self.guard.add("output", "story_missing_from_batch", "warn", self.role, item.title)
                segments.append(self.segment(item, self.fallback_story(item, first + n)))
            else:
                segments.append(self.segment(item, StoryCopy(
                    headline=copy.headline, points=copy.points, lines=copy.lines)))
        return segments

    @staticmethod
    def segment(item: NewsItem, copy: StoryCopy) -> NewsSegment:
        return NewsSegment(
            story_id=item.id, headline=copy.headline, points=copy.points, lines=copy.lines,
            source=item.source, url=item.url, category=item.category, follow_up=item.follow_up,
        )

    async def write_bookends(self, market: MarketBrief | None, stories: list[NewsSegment],
                             show_date: date) -> BookendCopy:
        guide = await self.style("voice tone sign-off subscribe", k=2)
        a, b = self.anchors["a"], self.anchors["b"]
        system = (
            f"You write the opening and closing of '{self.show_name}', a daily show about "
            f"{'markets and ' if market else ''}AI/tech news.\n{self.cast()}\nStyle rules:\n{guide}\n"
            f"Intro: 2 lines, 20 to 35 words in total. {a} greets viewers, names the show "
            f"and the date and gives their name; {b} gives their name and teases the top two "
            "items. Outro: 2 lines, 12 to 20 words in total, a friendly sign-off from both "
            "inviting viewers to subscribe for tomorrow. Do not write a disclaimer."
        )
        rundown = "\n".join(f"- {s.headline}" for s in stories)
        user = (
            f"Date: {show_date.strftime('%A, %B %-d')}\n"
            + (f"Market headline: {market.headline}\n" if market else "")
            + f"Stories:\n{rundown}"
        )
        return await self.ask(
            system, user, BookendCopy, lambda: self.fallback_bookends(market, stories, show_date)
        )

    def handoff(self, show_date: date) -> list[Line]:
        """The anchor on duty (alternating by date) hands over to the analyst."""
        lead = "a" if show_date.toordinal() % 2 == 0 else "b"
        return [Line(speaker=lead, text=f"Now let's see what {self.anchors['c']} has for us today.")]

    async def bookends(self, market: MarketBrief, stories: list[NewsSegment], show_date: date,
                       mode: str = "open", holiday: str = "") -> BookendCopy:
        if mode == "open":
            return await self.write_bookends(market, stories, show_date)
        copy = await self.write_bookends(None, stories, show_date)
        intro = list(copy.intro)
        intro.insert(min(1, len(intro)), Line(speaker="a", text=closed_line(mode, holiday)))
        return copy.model_copy(update={"intro": intro})

    async def run(self, market: MarketBrief, items: list[NewsItem], show_date: date,
                  notes: dict[str, str] | None = None, mode: str = "open",
                  holiday: str = "") -> ShowScript:
        stories = await self.write_stories(items, notes)
        bookends = await self.bookends(market, stories, show_date, mode, holiday)
        return ShowScript(intro=bookends.intro, market=market, stories=stories,
                          outro=bookends.outro, handoff=self.handoff(show_date),
                          market_mode=mode, holiday=holiday)

    def fallback_story(self, item: NewsItem, index: int) -> StoryCopy:
        lead = lead_for(index)
        co = "b" if lead == "a" else "a"
        summary = first_sentences(item.summary, 2)
        opener = "In an update on a story we've been following, " if item.follow_up else ""
        lines = [Line(speaker=lead,
                      text=f"{opener}{item.source} reports: {item.title}. " + " ".join(summary))]
        lines.append(Line(speaker=co, text="That's one to watch."))
        points = [short_phrase(x) for x in summary] or [short_phrase(item.title)]
        while len(points) < 3:
            points.append(f"Source: {item.source}" if len(points) == 1 else item.category + " news")
        return StoryCopy(headline=item.title, points=points[:3], lines=lines)

    def fallback_bookends(self, market: MarketBrief | None, stories: list[NewsSegment],
                          show_date: date) -> BookendCopy:
        a, b = self.anchors["a"], self.anchors["b"]
        top = stories[0].headline if stories else "the latest in AI"
        today = f"{market.headline}, and {top}" if market else top
        return BookendCopy(
            intro=[
                Line(speaker="a", text=f"Hello and welcome to {self.show_name} for "
                                       f"{show_date.strftime('%A, %B %-d')}. I'm {a}."),
                Line(speaker="b", text=f"And I'm {b}. Today: {today}."),
            ],
            outro=[
                Line(speaker="a", text=f"That's {self.show_name} for today."),
                Line(speaker="b", text="Subscribe so you don't miss tomorrow's update. "
                                       "See you then!"),
            ],
        )
