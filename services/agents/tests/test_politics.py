import pytest
from newsroom_agents.agents.desks import AiDesk
from newsroom_agents.agents.editor import Editor
from newsroom_agents.guardrails import GuardrailLog, political_hit
from newsroom_agents.llm import MockProvider
from newsroom_core.config import Settings
from newsroom_core.models import (
    DeepDiveSegment,
    Line,
    MarketBrief,
    NewsItem,
    NewsSegment,
    ShowScript,
)

BLOCKED = [
    "Senators at Jensen Huang's Hearing Got $1.2M in Anthropic-Related Donations",
    "Congressman proposes new chip bill ahead of the election",
    "GOP and Democrats clash over AI rules",
    "Super PAC spends millions on a campaign against AI regulation",
    "Tech lobbyists push back on the bill",
]
ALLOWED = [
    "Nvidia faces SEC, DOJ and Commerce investigations",
    "Fed holds rates steady as inflation cools",
    "FDA approves new gene therapy for a rare disease",
    "Export rules on advanced chips tighten, tariffs rise on imports",
    "Broadcom beats on earnings and issues strong guidance",
]


@pytest.mark.parametrize("title", BLOCKED)
def test_political_titles_are_flagged(title):
    assert political_hit(title)


@pytest.mark.parametrize("title", ALLOWED)
def test_market_policy_facts_pass(title):
    assert political_hit(title) is None


def item(title, n):
    return NewsItem(id=f"i{n}", title=title, url=f"https://x/{n}", source="S", published="now",
                    summary="Details of the story.", tags=["ai"], score=2.0 - n * 0.1)


class Tools:
    def __init__(self, titles):
        self.items = [item(t, n) for n, t in enumerate(titles)]

    async def call(self, name, **kw):
        assert name == "get_desk_news"
        return [i.model_dump() for i in self.items]


async def test_desk_filters_political_items_before_the_model_sees_them():
    guard = GuardrailLog()
    report = await AiDesk(MockProvider(), Tools([*BLOCKED, *ALLOWED]), "Show", guard=guard).run()
    titles = {i.title for i in report.pool}
    assert titles == set(ALLOWED)
    assert sum(e.rule == "political_story_blocked" for e in guard.events) == len(BLOCKED)


async def test_filter_can_be_switched_off():
    guard = GuardrailLog(exclude_politics=False)
    report = await AiDesk(MockProvider(), Tools(BLOCKED), "Show", guard=guard).run()
    assert len(report.pool) == len(BLOCKED)


def test_default_setting_is_on(monkeypatch):
    monkeypatch.delenv("EXCLUDE_POLITICS", raising=False)
    assert Settings().exclude_politics is True
    monkeypatch.setenv("EXCLUDE_POLITICS", "false")
    assert Settings().exclude_politics is False


def seg(sid, text):
    return NewsSegment(story_id=sid, headline="Headline", points=["a"], lines=[Line(speaker="a", text=text)],
                       source="S", url="https://u", category="AI")


def test_editor_rejects_political_scripts_and_dives():
    line = [Line(speaker="a", text="Hi.")]
    script = ShowScript(intro=line, outro=line, market=MarketBrief(headline="h", lines=line, bullets=[]),
                        stories=[seg("ok", "S reports Nvidia faces SEC probes."),
                                 seg("bad", "S reports senators received donations.")])
    from newsroom_mcp.data.market import sample_snapshot

    review = Editor().review(script, sample_snapshot())
    assert review.political == ["bad"]
    assert Editor(exclude_politics=False).review(script, sample_snapshot()).political == []
    dive = DeepDiveSegment(story_id="d", desk="ai", title="t", points=[], source="S", url="u",
                           category="AI", lines=[Line(speaker="c", text="The election campaign raised money.")])
    assert any("political" in i for i in Editor().check_dive(dive, "The election campaign raised money."))


def test_bare_campaign_is_not_political_but_campaign_donations_are():
    assert political_hit("Apple launches holiday ad campaign") is None
    assert political_hit("campaign donations to senators")
