import json
from datetime import date, timedelta
from itertools import pairwise

import pytest
from newsroom_agents import llm as llm_module
from newsroom_agents.agents.assignment import AssignmentEditor
from newsroom_agents.agents.deep_dive import (
    DIVE_MAX_WORDS,
    DIVE_MIN_WORDS,
    DeepDive,
    fit_beats,
)
from newsroom_agents.agents.desks import AiDesk, BioDesk, FinanceDesk
from newsroom_agents.agents.scriptwriter import Scriptwriter
from newsroom_agents.guardrails import GuardrailLog
from newsroom_agents.llm import LlmRouter, LlmUnavailable, MockProvider
from newsroom_agents.observability import Tracer
from newsroom_agents.pipeline import _newsroom, build_graph, produce_episode
from newsroom_core.config import DEEP_DIVE_DISCLAIMER, Settings
from newsroom_core.models import (
    DeepDiveCopy,
    DeskPicks,
    DeskStory,
    Line,
    MarketBrief,
    NewsItem,
    NewsSegment,
    story_to_drop,
)
from newsroom_mcp.data.market import sample_snapshot
from newsroom_mcp.data.news import get_desk_news

SNAP = sample_snapshot()


class FakeTools:
    def __init__(self, archive=None):
        self.archive = archive or {}
        self.calls = []

    async def call(self, name, **kw):
        self.calls.append(name)
        if name == "get_desk_news":
            return [i.model_dump() for i in get_desk_news(True, kw["desk"], kw["hours"])]
        if name == "search_news_archive":
            sim = next((v for k, v in self.archive.items() if k in kw["query"]), 0.0)
            return [{"id": "x", "title": "earlier", "date": "2026-12-01", "similarity": sim}] \
                if sim else []
        if name == "get_article_details":
            return {"site_name": "", "description": ""}
        if name == "search_explainers":
            return [{"key": "inference", "title": "What is inference?",
                     "text": "Inference is when a finished model answers a request. Each answer "
                             "is cheap, but billions of requests add up. Companies compete to "
                             "make it faster."}]
        if name == "search_style_guide":
            return ["Keep it short."]
        raise AssertionError(name)


class Scripted:
    name = "scripted"

    def __init__(self, *outputs):
        self.outputs = list(outputs)

    async def generate_json(self, system, user, schema):
        return self.outputs.pop(0)


def desk(cls, llm=None, tools=None):
    return cls(llm or MockProvider(), tools or FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})


async def reports(tools=None):
    tools = tools or FakeTools()
    return [await desk(c, tools=tools).run() for c in (FinanceDesk, AiDesk, BioDesk)]


def test_graph_runs_desks_and_analyst_in_parallel():
    settings = Settings()
    settings.llm_provider = "mock"
    nr = _newsroom(settings, date(2026, 12, 9), None, GuardrailLog(), Tracer())
    edges = {(e.source, e.target) for e in build_graph(nr).get_graph().edges}
    desks = {"finance_desk", "ai_desk", "bio_desk"}
    assert {("market", d) for d in desks | {"analyst"}} <= edges
    assert {(d, "assignment") for d in desks} <= edges
    assert not any(s in desks and t in desks | {"analyst"} for s, t in edges)
    assert {("assignment", "writer"), ("analyst", "writer"), ("assignment", "deep_dive"),
            ("deep_dive", "editor")} <= edges
    assert "scout" not in {n for e in edges for n in e}


async def test_desk_urls_and_ids_come_only_from_tool_results():
    pool = get_desk_news(True, "ai", 36)
    real, other = pool[0], pool[1]
    picks = DeskPicks(stories=[
        DeskStory(item_id=real.id, title="Invented title", why_it_matters="Acme Corp doubled.",
                  urls=["https://evil.example/a", real.url, "https://evil.example/b"]),
        DeskStory(item_id="nope", title="Ghost", urls=["https://ghost.example"],
                  why_it_matters="Never happened."),
        DeskStory(item_id=other.id, title=other.title, urls=[other.url],
                  why_it_matters=other.summary.split(".")[0] + "."),
    ])
    guard = GuardrailLog()
    agent = AiDesk(Scripted(picks), FakeTools(), "Show", guard=guard)
    report = await agent.run()
    allowed = {i.url for i in pool}
    assert [s.item_id for s in report.stories][:2] == [real.id, other.id]
    assert all(set(s.urls) <= allowed for s in report.stories)
    assert report.stories[0].urls == [real.url] and report.stories[0].title == real.title
    assert "Acme" not in report.stories[0].why_it_matters
    assert 2 <= len(report.stories) <= 3
    assert any(e.rule == "desk_url_removed" for e in guard.events)
    assert not guard.needs_review


async def test_each_desk_only_sees_its_beat():
    finance, ai, bio = await reports()
    assert {i.category for i in finance.pool} == {"Markets"}
    assert {i.category for i in bio.pool} == {"Biotech"}
    assert all("biotech" not in i.tags for i in ai.pool)
    assert all(2 <= len(r.stories) <= 3 for r in (finance, ai, bio))


async def test_assignment_editor_balances_dedupes_and_orders():
    tools = FakeTools()
    rundown = await AssignmentEditor(tools, GuardrailLog()).run(await reports(tools), 5, "2026-12-09")
    assert len(rundown.items) == 5 and len({i.id for i in rundown.items}) == 5
    assert set(rundown.desks.values()) == {"finance", "ai", "bio"}
    sequence = [rundown.desks[i.id] for i in rundown.items]
    assert all(a != b for a, b in pairwise(sequence))
    assert rundown.items[0].score == max(i.score for i in rundown.items)
    assert "get_article_details" in tools.calls


async def test_assignment_editor_skips_repeats_and_flags_follow_ups():
    rs = await reports()
    first = rs[1].stories[0]
    repeat_title = next(i.title for i in rs[1].pool if i.id == first.item_id)
    follow = next(i for i in rs[2].pool if i.id == rs[2].stories[0].item_id)
    tools = FakeTools({repeat_title: 0.93, follow.title: 0.6})
    rundown = await AssignmentEditor(tools, GuardrailLog()).run(rs, 5, "2026-12-09")
    ids = {i.id for i in rundown.items}
    assert first.item_id not in ids and len(ids) == 5
    assert next(i for i in rundown.items if i.id == follow.id).follow_up


async def test_assignment_editor_covers_missing_desks_gracefully():
    rs = await reports()
    rs[2] = rs[2].model_copy(update={"stories": [], "pool": []})
    rundown = await AssignmentEditor(FakeTools(), GuardrailLog()).run(rs, 5, "2026-12-09")
    assert len(rundown.items) == 5 and "bio" not in set(rundown.desks.values())


async def test_scriptwriter_batches_stories_into_at_most_three_calls():
    items = get_desk_news(True, "ai", 36)[:5]
    calls = []

    class Counting:
        name = "count"

        async def generate_json(self, system, user, schema):
            calls.append(schema.__name__)
            raise LlmUnavailable("count")

    writer = Scriptwriter(Counting(), FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})
    script = await writer.run(MarketBrief(headline="h", lines=[], bullets=[]), items,
                              date(2026, 12, 9))
    assert calls.count("StoryBatch") == 3 and len(calls) == 4
    assert [s.story_id for s in script.stories] == [i.id for i in items]


@pytest.mark.parametrize("day,lead", [(date(2026, 12, 8), "a"), (date(2026, 12, 9), "b")])
def test_handoff_alternates_anchor_by_date(day, lead):
    writer = Scriptwriter(MockProvider(), FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})
    [line] = writer.handoff(day)
    assert line.speaker == lead and line.text == "Now let's see what Theo has for us today."
    assert writer.handoff(day + timedelta(days=1))[0].speaker != lead


async def run_dive(desk_name="ai", llm=None):
    tools = FakeTools()
    rs = await reports(tools)
    rundown = await AssignmentEditor(tools, GuardrailLog()).run(rs, 5, "2026-12-09")
    agent = DeepDive(llm or MockProvider(), tools, "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})
    return rs, rundown, agent, await agent.run(rs, rundown.items, SNAP, "2026-12-09")


async def test_deep_dive_fallback_length_and_speaker():
    _, _, _, result = await run_dive()
    words = len(result.segment.narration.split())
    assert DIVE_MIN_WORDS <= words <= DIVE_MAX_WORDS
    assert {ln.speaker for ln in result.segment.lines} == {"c"} and len(result.segment.points) == 3


async def test_deep_dive_prefers_a_story_outside_the_rundown():
    rs, rundown, _, result = await run_dive()
    assert result.segment.story_id not in {i.id for i in rundown.items}
    covered = DeepDive.choose(rs, {s.item_id for r in rs for s in r.stories})
    assert covered is not None


def finance_copy(extra=""):
    return DeepDiveCopy(
        title="Stocks climb", point_happened="Stocks rose", point_matters="Rates may fall",
        point_watch="The Fed meeting",
        happened="Sample Markets Wire reports stocks climbed as investors bet on a Fed rate cut. "
                 "Traders priced in lower interest rates before the next Fed meeting. " + extra,
        matters="Lower interest rates make borrowing cheaper for companies and households. "
                "That can lift spending and company profits over time. " + extra,
        watch="Watch the next Fed meeting for the decision on interest rates. "
              "Traders will also watch how stocks react to the news. " + extra)


async def test_finance_dive_ends_with_disclaimer_and_stays_in_bounds():
    rs = await reports()
    agent = DeepDive(Scripted(finance_copy("The move was widely expected by many traders. " * 8)),
                     FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})
    result = await agent.run([rs[0]], [], SNAP, "2026-12-09")
    seg = result.segment
    assert seg.markets and seg.narration.endswith(DEEP_DIVE_DISCLAIMER)
    assert len(seg.narration.split()) <= DIVE_MAX_WORDS
    assert seg.chart_symbol in {q.symbol for q in SNAP.indices}
    assert seg.url in {i.url for i in rs[0].pool}


async def test_non_finance_dive_has_no_disclaimer_and_a_too_short_answer_falls_back():
    rs = await reports()
    short = DeepDiveCopy(title="t", point_happened="a", point_matters="b", point_watch="c",
                         happened="Short.", matters="Short.",
                         watch="Short.")
    guard = GuardrailLog()
    agent = DeepDive(Scripted(short), FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"},
                     guard)
    result = await agent.run([rs[2]], [], SNAP, "2026-12-09")
    assert not result.segment.markets and DEEP_DIVE_DISCLAIMER not in result.segment.narration
    assert DIVE_MIN_WORDS <= len(result.segment.narration.split()) <= DIVE_MAX_WORDS
    assert any(e.rule == "deep_dive_too_short" for e in guard.events)
    assert result.segment.chart_symbol is None


def test_fit_beats_trims_without_dropping_the_disclaimer():
    long = "A fact that is stated clearly. " * 20
    beats = fit_beats(DeepDiveCopy(title="t", point_happened="a", point_matters="b", point_watch="c", happened=long, matters=long,
                                   watch=long + DEEP_DIVE_DISCLAIMER), markets=True)
    text = " ".join(s for b in beats for s in b)
    assert len(text.split()) <= DIVE_MAX_WORDS and text.endswith(DEEP_DIVE_DISCLAIMER)
    assert text.count("financial advice") == 1 and all(beats)


def test_chart_symbol_picks_a_named_company_or_index():
    def item(title):
        return NewsItem(id="x", title=title, url="https://u", source="S", published="now")

    assert DeepDive.chart_symbol(item("Nvidia unveils a new chip"), "", "ai", SNAP) == "NVDA"
    assert DeepDive.chart_symbol(item("Rally lifts the Nasdaq"), "", "ai", SNAP) == "^IXIC"
    assert DeepDive.chart_symbol(item("Bank profits rise"), "", "finance", SNAP) == "^GSPC"
    assert DeepDive.chart_symbol(item("Gene therapy trial"), "", "bio", SNAP) is None


class AlwaysDown:
    name = "down"

    async def generate_json(self, system, user, schema):
        raise LlmUnavailable("down")


async def test_llm_calls_per_run_stay_well_under_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_module, "make_llm", lambda settings, tier="smart": AlwaysDown())
    monkeypatch.setattr("newsroom_agents.pipeline.LlmRouter",
                        lambda s, g: LlmRouter(s, g, breaker_threshold=10**6))
    settings = Settings()
    settings.offline, settings.llm_provider = True, "ollama"
    settings.out_dir, settings.data_dir = tmp_path / "out", tmp_path / "data"
    out = await produce_episode(settings, date(2026, 12, 9), record=False)
    report = json.loads((out / "run_report.json").read_text())
    used = {a["agent"]: a["calls"] for a in report["agents"]}
    assert used == {"finance-desk": 1, "ai-desk": 1, "bio-desk": 1, "market-analyst": 1,
                    "scriptwriter": 4, "deep-dive": 1, "hook-writer": 1, "explainer": 1,
                    "quiz-master": 1}
    assert report["llm_calls"]["used"] == sum(used.values()) == 12
    assert report["llm_calls"]["used"] < 0.5 * 25


async def test_on_screen_points_are_short_separate_fields_without_ellipses():
    _, _, _, result = await run_dive()
    assert len(result.segment.points) == 3
    for p in [*result.segment.points, result.segment.title]:
        assert "…" not in p and "..." not in p
    assert all(len(p.split()) <= 12 for p in result.segment.points)
    llm = Scripted(finance_copy().model_copy(update={"point_matters": "word " * 30}))
    rs = await reports()
    seg = (await DeepDive(llm, FakeTools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"}).run(
        [rs[0]], [], SNAP, "2026-12-09")).segment
    assert all(len(p.split()) <= 12 for p in seg.points)


def seg(sid, desk, score):
    return NewsSegment(story_id=sid, headline=sid, points=[], lines=[Line(speaker="a", text="x")],
                       source="S", url="https://u", category="AI", desk=desk, score=score)


def test_time_trim_keeps_every_desk_on_air():
    stories = [seg("a1", "ai", 2.4), seg("f1", "finance", 2.0), seg("a2", "ai", 1.1),
               seg("f2", "finance", 1.5), seg("b1", "bio", 0.3)]
    kept = list(stories)
    while len(kept) > 3:
        kept.pop(story_to_drop(kept))
    assert {s.desk for s in kept} == {"ai", "finance", "bio"}
    assert [s.story_id for s in kept] == ["a1", "f1", "b1"]
    assert stories[story_to_drop(stories)].story_id == "a2"


def test_time_trim_without_desk_info_drops_the_last():
    stories = [seg("x", None, 0), seg("y", None, 0), seg("z", None, 0)]
    assert story_to_drop(stories) == 2


async def test_deep_dive_prefers_candidates_outside_the_rundown():
    rs = await reports()
    all_ids = {s.item_id for r in rs for s in r.stories}
    rundown_ids = set(list(all_ids)[:-1])
    outside = next(iter(all_ids - rundown_ids))
    choice = DeepDive.choose(rs, rundown_ids)
    assert choice[0].id == outside
    best_on_air = DeepDive.choose(rs, all_ids)[0]
    assert best_on_air.id in all_ids
