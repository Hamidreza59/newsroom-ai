import json
import re
from datetime import date
from types import SimpleNamespace

from newsroom_agents import llm as llm_module
from newsroom_agents.agents.assignment import AssignmentEditor
from newsroom_agents.agents.desks import PRICE_NEWS_RE, AiDesk, BioDesk, FinanceDesk
from newsroom_agents.agents.editor import Editor
from newsroom_agents.agents.scriptwriter import Scriptwriter
from newsroom_agents.guardrails import GuardrailLog
from newsroom_agents.llm import LlmRouter, LlmUnavailable, MockProvider
from newsroom_agents.pipeline import market_status, produce_episode
from newsroom_agents.summary import run_notes
from newsroom_core.config import Settings
from newsroom_core.models import (
    Line,
    MarketSnapshot,
    NewsSegment,
    ShowPackage,
    StoryBatch,
    StoryBatchItem,
)
from newsroom_mcp.data.market import sample_snapshot
from newsroom_mcp.data.news import get_desk_news


class FakeTools:
    async def call(self, name, **kw):
        if name == "get_desk_news":
            return [i.model_dump() for i in get_desk_news(True, kw["desk"], kw["hours"])]
        if name == "search_news_archive":
            return []
        if name == "get_article_details":
            return {"site_name": "", "description": ""}
        if name == "search_style_guide":
            return ["Keep it short."]
        raise AssertionError(name)


async def reports(tools=None):
    tools = tools or FakeTools()
    anchors = {"a": "Maya", "b": "Leo", "c": "Theo"}
    return [await c(MockProvider(), tools, "Show", anchors).run()
            for c in (FinanceDesk, AiDesk, BioDesk)]


BAD = Line(speaker="a", text="Zorblax Industries said revenue rose by 87 million dollars.")


class Writer:
    """Writes grounded copy for every story except the poisoned ones."""

    name = "writer"

    def __init__(self, poisoned=lambda sid: False):
        self.poisoned = poisoned
        self.story_calls = 0

    async def generate_json(self, system, user, schema):
        if schema is not StoryBatch:
            raise LlmUnavailable("down")
        self.story_calls += 1
        out = []
        for block in user.split("<source>")[1:]:
            sid = re.search(r"story_id: (\S+)", block).group(1)
            outlet = re.search(r"Outlet: (.+)", block).group(1)
            title = re.search(r"Title: (.+)", block).group(1)
            line = BAD if self.poisoned(sid) else Line(
                speaker="a", text=f"{outlet} reports: {title}.")
            out.append(StoryBatchItem(story_id=sid, headline=title[:50],
                                      points=["one", "two", "three"],
                                      lines=[line, Line(speaker="b", text="One to watch.")]))
        return StoryBatch(stories=out)


def settings_for(tmp_path, budget=25):
    s = Settings()
    s.offline, s.llm_provider, s.llm_call_budget = True, "ollama", budget
    s.out_dir, s.data_dir = tmp_path / "out", tmp_path / "data"
    return s


async def run(tmp_path, monkeypatch, writer, day=date(2026, 12, 9), budget=25):
    monkeypatch.setattr(llm_module, "make_llm", lambda settings, tier="smart": writer)
    monkeypatch.setattr("newsroom_agents.pipeline.LlmRouter",
                        lambda s, g: LlmRouter(s, g, breaker_threshold=10**6))
    out = await produce_episode(settings_for(tmp_path, budget), day, record=False)
    events = json.loads((out / "guardrails.json").read_text())
    report = json.loads((out / "run_report.json").read_text())
    pkg = ShowPackage.model_validate_json((out / "package.json").read_text())
    return pkg, events, report


def rules(events):
    return {(e["rule"], e["severity"]) for e in events["events"]}


async def test_failed_story_is_replaced_by_the_next_candidate(tmp_path, monkeypatch):
    first = {}

    def poisoned(sid):
        first.setdefault("id", sid)
        return sid == first["id"]

    writer = Writer(poisoned)
    pkg, events, report = await run(tmp_path, monkeypatch, writer)
    ids = [s.story_id for s in pkg.script.stories]
    assert first["id"] not in ids and len(ids) == 5
    assert ("story_replaced", "info") in rules(events)
    assert not any(r == "story_fallback" for r, _ in rules(events))
    assert events["needs_review"] is False and pkg.needs_review is False
    assert all(s.desk and BAD.text not in s.narration for s in pkg.script.stories)
    assert report["llm_calls"]["used"] <= 25


async def test_fallback_copy_only_after_the_replacement_also_fails(tmp_path, monkeypatch):
    pkg, events, report = await run(tmp_path, monkeypatch, Writer(lambda sid: True))
    found = rules(events)
    assert ("story_fallback", "warn") in found and ("story_fallback", "block") not in found
    assert not any(r == "story_replaced" for r, _ in found)
    assert events["needs_review"] is False and pkg.approved
    assert all(BAD.text not in s.narration for s in pkg.script.stories)
    assert report["llm_calls"]["used"] <= 25
    swaps = report["trace"]["metrics"].get("story_replacements", 0)
    assert swaps == 0


async def test_no_replacement_when_the_call_budget_is_spent(tmp_path, monkeypatch):
    writer = Writer(lambda sid: True)
    _, events, report = await run(tmp_path, monkeypatch, writer, budget=22)
    found = rules(events)
    assert ("story_fallback", "warn") in found
    assert not any(r == "story_replaced" for r, _ in found)
    assert report["llm_calls"]["used"] <= 22


async def test_replacement_is_capped_and_stays_inside_the_budget(tmp_path, monkeypatch):
    seen = []

    def poisoned(sid):
        if sid not in seen:
            seen.append(sid)
        return sid in seen[:3]

    pkg, events, report = await run(tmp_path, monkeypatch, Writer(poisoned))
    replaced = [e for e in events["events"] if e["rule"] == "story_replaced"]
    fallbacks = [e for e in events["events"] if e["rule"] == "story_fallback"]
    assert len(replaced) <= 2 and len(replaced) + len(fallbacks) >= 3
    assert report["llm_calls"]["used"] <= 25
    assert pkg.needs_review is False


async def test_replacement_prefers_the_same_desk_then_keeps_balance():
    tools = FakeTools()
    rs = await reports(tools)
    editor = AssignmentEditor(tools, GuardrailLog())
    rundown = await editor.run(rs, 5, "2026-12-09")
    failed = rundown.items[0]
    desk = rundown.desks[failed.id]
    exclude = {i.id for i in rundown.items}
    found = await editor.replacement(rs, rundown.desks, rundown.items, failed, exclude, "2026-12-09")
    assert found
    item, new_desk = found
    assert item.id not in exclude and item.title != failed.title
    same_desk_has_more = any(i.id not in exclude for r in rs if r.desk == desk for i in r.pool)
    if same_desk_has_more:
        assert new_desk == desk
    counts = {d: list(rundown.desks.values()).count(d) for d in ("finance", "ai", "bio")}
    counts[desk] -= 1
    counts[new_desk] += 1
    assert max(counts.values()) <= 2 or new_desk == desk


async def test_replacement_respects_desk_limits_and_archive_dedupe():
    tools = FakeTools()
    rs = await reports(tools)
    editor = AssignmentEditor(tools, GuardrailLog())
    rundown = await editor.run(rs, 5, "2026-12-09", {"finance": 1})
    assert list(rundown.desks.values()).count("finance") <= 1
    failed = next(i for i in rundown.items if rundown.desks[i.id] != "finance")
    exclude = {i.id for i in rundown.items}
    found = await editor.replacement(rs, rundown.desks, rundown.items, failed, exclude, "2026-12-09",
                                     {"finance": 1})
    assert found and found[1] != "finance" or "finance" in {rundown.desks[i.id] for i in rundown.items if i.id != failed.id}
    every = {i.id for r in rs for i in r.pool}
    none = await editor.replacement(rs, rundown.desks, rundown.items, failed, every, "2026-12-09")
    assert none is None


async def test_write_replacement_returns_none_without_a_real_model():
    rs = await reports()
    item = rs[1].pool[0]
    writer = Scriptwriter(MockProvider(), FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})
    assert await writer.write_replacement(item, 0) is None


def test_editor_replacement_check_requires_grounding_and_no_politics():
    editor = Editor(["Maya", "Leo"], "Show")
    seg = NewsSegment(story_id="x", headline="h", points=["a", "b", "c"], source="Wire",
                      url="https://u", category="AI",
                      lines=[Line(speaker="a", text="Wire reports: Chips improve.")])
    assert editor.check_replacement(seg, "Chips improve. Wire") == []
    bad = seg.model_copy(update={"lines": [BAD]})
    assert editor.check_replacement(bad, "Chips improve. Wire")
    political = seg.model_copy(update={"lines": [Line(speaker="a", text="Wire reports: Senators back chips.")]})
    assert editor.check_replacement(political, "Senators back chips. Wire")


def test_fallback_copy_no_longer_forces_review_but_risky_cases_still_do():
    guard = GuardrailLog()
    guard.add("output", "story_fallback", "warn", "editor", "A story")
    guard.add("output", "story_replaced", "info", "editor", "A -> B")
    assert not guard.needs_review
    safe = GuardrailLog()
    for rule in ("market_fallback", "feature_fallback"):
        safe.add("output", rule, "warn", "editor", "x")
    assert not safe.needs_review
    risky = GuardrailLog()
    risky.add("output", "political_story_kept", "block", "editor", "x")
    assert risky.needs_review


def test_run_notes_summarize_swaps_fallbacks_and_review():
    guard = GuardrailLog()
    guard.add("input", "market_holiday", "info", "orchestrator", "Christmas")
    guard.add("output", "story_replaced", "info", "editor", "Old -> New (ai desk)")
    guard.add("output", "story_fallback", "warn", "editor", "Plain one")
    guard.add("output", "political_story_kept", "block", "editor", "Kept")
    notes = run_notes(guard)
    assert notes[0].startswith("Holiday mode: Christmas")
    assert "1 story replaced after failing checks: 'Old -> New (ai desk)'" in notes
    assert "1 story used fallback copy: 'Plain one'" in notes
    assert any("Needs review" in n for n in notes)


def nr_for(day):
    return SimpleNamespace(show_date=day, guard=GuardrailLog())


def test_market_status_holiday_stale_and_normal():
    fresh = sample_snapshot(date(2026, 12, 24))
    nr = nr_for(date(2026, 12, 25))
    assert market_status(nr, fresh) == ("holiday", "Christmas")
    assert any(e.rule == "market_holiday" for e in nr.guard.events)

    nr = nr_for(date(2026, 12, 28))
    assert market_status(nr, fresh) == ("open", "")
    stale = MarketSnapshot.model_validate(fresh.model_dump() | {"as_of": "2026-12-23"})
    assert market_status(nr, stale) == ("stale", "")
    event = next(e for e in nr.guard.events if e.rule == "stale_market_data")
    assert event.severity == "warn" and not nr.guard.needs_review
    assert market_status(nr_for(date(2026, 12, 28)), sample_snapshot(date(2026, 12, 28)))[0] == "open"


def test_price_news_filter_keeps_deals_and_regulation():
    assert PRICE_NEWS_RE.search("Stocks climb as investors bet on a Fed rate cut")
    assert PRICE_NEWS_RE.search("Treasury yields slip after softer inflation data")
    assert not PRICE_NEWS_RE.search("Bank earnings beat forecasts on strong trading revenue")
    assert not PRICE_NEWS_RE.search("Regulators approve the merger of two payments firms")
