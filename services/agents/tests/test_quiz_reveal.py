from datetime import date

from newsroom_agents.agents.segments import QuizMaster
from newsroom_agents.llm import LlmUnavailable
from newsroom_core.models import Line, NewsSegment
from newsroom_mcp.data.market import sample_snapshot
from newsroom_mcp.rag.embedder import HashingEmbedder
from newsroom_mcp.rag.store import SegmentLog, VectorStore
from newsroom_publisher.cli import render_markdown

SNAP = sample_snapshot()
PRIOR = {"question": "Which chip did the firm unveil?", "options": ["Alpha", "Beta", "Gamma"],
         "answer_index": 1, "explanation": "The firm unveiled the Beta chip on Monday."}


class Tools:
    def __init__(self):
        self.log = SegmentLog(VectorStore(":memory:", HashingEmbedder()))

    async def call(self, name, **kw):
        assert name == "recent_segments"
        end = date.fromisoformat(kw["before"])
        since = date.fromordinal(end.toordinal() - kw["days"]).isoformat()
        return self.log.recent(kw["kind"], since, kw["before"])


class CountingLlm:
    name = "count"

    def __init__(self):
        self.calls = 0

    async def generate_json(self, system, user, schema):
        self.calls += 1
        raise LlmUnavailable("count")


def master(tools=None, llm=None):
    return QuizMaster(llm or CountingLlm(), tools or Tools(), "Show", {"a": "Maya", "b": "Leo", "c": "Theo"})


def stories():
    seg = NewsSegment(story_id="s1", headline="h", points=[], lines=[Line(speaker="a", text="x")],
                      source="S", url="https://u", category="AI")
    return [seg], {"s1": "The firm unveiled the Beta chip on Monday. It ships soon."}


async def run(tools, day="2026-12-07", llm=None):
    segs, materials = stories()
    return await master(tools, llm).run(segs, materials, SNAP, day)


async def test_previous_answer_is_revealed_before_the_new_quiz():
    tools = Tools()
    tools.log.record("quiz", "2026-12-04", "2026-12-04", PRIOR)
    quiz = await run(tools)
    text = " ".join(ln.text for ln in quiz.reveal_lines)
    assert "Last time we asked: Which chip did the firm unveil?" in text
    assert "The answer was B, Beta." in text and "unveiled the Beta chip" in text
    assert quiz.reveal == "B: Beta" and quiz.reveal_question == PRIOR["question"]
    assert quiz.lines and quiz.explanation


async def test_weekend_gap_friday_answered_on_monday():
    tools = Tools()
    tools.log.record("quiz", "2026-12-04", "2026-12-04", PRIOR)
    assert date(2026, 12, 4).weekday() == 4 and date(2026, 12, 7).weekday() == 0
    assert (await run(tools, "2026-12-07")).reveal_lines


async def test_skipped_without_a_prior_quiz_or_when_older_than_a_week():
    assert not (await run(Tools())).reveal_lines
    old = Tools()
    old.log.record("quiz", "2026-11-29", "2026-11-29", PRIOR)
    assert not (await run(old, "2026-12-07")).reveal_lines
    edge = Tools()
    edge.log.record("quiz", "2026-11-30", "2026-11-30", PRIOR)
    assert (await run(edge, "2026-12-07")).reveal_lines


async def test_most_recent_quiz_wins_and_same_day_is_ignored():
    tools = Tools()
    tools.log.record("quiz", "2026-12-02", "2026-12-02", PRIOR | {"question": "Older?"})
    tools.log.record("quiz", "2026-12-04", "2026-12-04", PRIOR)
    tools.log.record("quiz", "2026-12-07", "2026-12-07", PRIOR | {"question": "Today?"})
    assert (await run(tools)).reveal_question == PRIOR["question"]


async def test_reveal_costs_no_extra_llm_calls():
    plain, with_prior = CountingLlm(), CountingLlm()
    await run(Tools(), llm=plain)
    tools = Tools()
    tools.log.record("quiz", "2026-12-04", "2026-12-04", PRIOR)
    await run(tools, llm=with_prior)
    assert plain.calls == with_prior.calls == 1


def test_post_shows_the_previous_answer():
    post = {"title": "t", "show": "s", "date": "d", "summary": "x", "video": None, "chapters": [],
            "sources": [], "disclaimer": "d", "tags": [], "deep_dive": None,
            "quiz": {"question": "Q?", "options": ["a"], "reveal": "B: Beta",
                     "previous": {"question": "Old?", "answer": "B: Beta", "explanation": "Because."}}}
    md = render_markdown(post)
    assert "## Last time's quiz answer" in md and "Answer: B: Beta. Because." in md
