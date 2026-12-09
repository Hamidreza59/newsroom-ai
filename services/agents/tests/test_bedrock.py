import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from newsroom_agents.llm import LangChainProvider, LlmRouter, make_llm
from newsroom_core.config import Settings
from pydantic import BaseModel


class Out(BaseModel):
    text: str


def bedrock_settings(**kw) -> Settings:
    s = Settings()
    s.llm_provider = "bedrock"
    s.bedrock_model, s.bedrock_fast_model, s.bedrock_region = "us.smart-1", "us.fast-1", "us-west-2"
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def test_factory_builds_converse_per_tier():
    from langchain_aws import ChatBedrockConverse

    smart, fast = make_llm(bedrock_settings(), "smart"), make_llm(bedrock_settings(), "fast")
    assert isinstance(smart.chat, ChatBedrockConverse)
    assert (smart.chat.model_id, smart.chat.region_name) == ("us.smart-1", "us-west-2")
    assert fast.chat.model_id == "us.fast-1"
    assert smart.name == "bedrock:us.smart-1"


def test_missing_model_fails_fast():
    with pytest.raises(ValueError, match="BEDROCK_MODEL"):
        make_llm(bedrock_settings(bedrock_model="", bedrock_fast_model=""))


def test_fast_model_falls_back_and_region_default(monkeypatch):
    monkeypatch.setenv("BEDROCK_MODEL", "us.only")
    monkeypatch.delenv("BEDROCK_FAST_MODEL", raising=False)
    monkeypatch.delenv("BEDROCK_REGION", raising=False)
    monkeypatch.delenv("AWS_REGION", raising=False)
    s = Settings()
    assert s.bedrock_fast_model == "us.only" and s.bedrock_region == "us-east-1"
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    assert Settings().bedrock_region == "eu-west-1"


class FakeBedrock(GenericFakeChatModel):
    def with_structured_output(self, schema, **kw):
        return self | (lambda m: schema(text=m.content))


@pytest.mark.asyncio
async def test_usage_tokens_are_counted_and_budget_applies():
    msg = AIMessage("hi", response_metadata={"model_name": "us.smart-1"}, usage_metadata={"input_tokens": 12, "output_tokens": 5, "total_tokens": 17})
    settings = bedrock_settings()
    settings.llm_call_budget = 1
    router = LlmRouter(settings)
    for tier in ("fast", "smart"):
        router.providers[tier] = LangChainProvider("bedrock:fake", FakeBedrock(messages=iter([msg])),
                                                   method="function_calling")
    metered = router.for_agent("scriptwriter", "smart")
    assert (await metered.generate_json("s", "u", Out)).text == "hi"
    row = router.report()[0]
    assert (row["calls"], row["input_tokens"], row["output_tokens"]) == (1, 12, 5)
    with pytest.raises(Exception, match="budget"):
        await metered.generate_json("s", "u", Out)
