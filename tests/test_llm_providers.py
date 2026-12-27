"""Provider-agnostic LLM routing (no network: provider clients are replaced by fakes)."""
import pytest
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

import agents.llm as L
from agents import providers as P


class Verdict(BaseModel):
    summary: str
    agrees: bool


class FakeModel:
    """Stands in for ChatOpenAI; records which provider/model was asked, returns or raises."""
    log: list = []

    def __init__(self, provider, model, behaviour):
        self.provider, self.model, self.behaviour = provider, model, behaviour

    def with_structured_output(self, schema, **kw):
        assert kw.get("method") == "json_schema"                 # same structured-output method on every provider

        def run(_):
            FakeModel.log.append((self.provider, self.model))
            b = self.behaviour.get((self.provider, self.model), "ok")
            if b == "error":
                raise ConnectionError("provider down")
            if b == "unparsed":
                return {"raw": None, "parsed": None, "parsing_error": "bad json"}
            return {"raw": None, "parsed": schema(summary=f"from {self.provider}", agrees=True)}
        return RunnableLambda(run)


@pytest.fixture
def fake(monkeypatch):
    behaviour = {}
    FakeModel.log = []
    monkeypatch.setattr(L, "_client", lambda prov, model: FakeModel(prov, model, behaviour))
    monkeypatch.setattr(L, "prompt", lambda name: "prompt")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    monkeypatch.delenv("NEBIUS_CRITIC_MODEL", raising=False)
    for r in ("WR_CRITIC", "WR_STRATEGIST", "WR_COMMANDER", "WR_REPORT"):
        monkeypatch.delenv(f"LLM_ROUTE_{r}", raising=False)
    return behaviour


def test_startup_and_routing_without_nebius_credentials(fake):
    d = P.describe()
    assert d["providers"]["nebius"]["enabled"] is False and d["providers"]["openrouter"]["enabled"] is True
    assert all(t.provider == "openrouter" for t in P.route("wr_critic"))
    u = L.Usage()
    v = L.structured(Verdict, "wr_critic", "x", u)
    assert v.summary == "from openrouter" and FakeModel.log == [("openrouter", P.DEFAULT_CRITIC_MODEL)]


def test_critic_uses_a_different_model_family_from_the_strategist(fake):
    critic = P.route("wr_critic")[0].model
    strategist = P.route("wr_strategist")[0].model
    assert critic != strategist and critic.split("/")[0] != strategist.split("/")[0]


def test_nebius_route_skipped_and_recorded_when_not_configured(fake, monkeypatch):
    monkeypatch.setenv("NEBIUS_CRITIC_MODEL", "some-nebius-model")       # model named, but no API key
    assert [t.provider for t in P.route("wr_critic")] == ["nebius", "openrouter"]
    u = L.Usage()
    v = L.structured(Verdict, "wr_critic", "x", u)
    assert v.summary == "from openrouter"
    assert ("nebius", "some-nebius-model") not in FakeModel.log              # never called, never faked
    skipped = u.calls[0]
    assert skipped["provider"] == "nebius" and not skipped["ok"] and "not configured" in skipped["error"]
    assert u.summary["model_calls"] == 1 and u.summary["failed_calls"] == 1


def test_nebius_used_first_when_configured(fake, monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "nb-key")
    monkeypatch.setenv("NEBIUS_CRITIC_MODEL", "some-nebius-model")
    u = L.Usage()
    assert L.structured(Verdict, "wr_critic", "x", u).summary == "from nebius"
    assert u.calls[0]["provider"] == "nebius" and u.calls[0]["ok"]
    assert P.providers()["nebius"].base_url == P.NEBIUS_DEFAULT_BASE_URL


def test_bounded_fallback_records_errors(fake, monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "nb-key")
    monkeypatch.setenv("NEBIUS_CRITIC_MODEL", "nb-model")
    fake[("nebius", "nb-model")] = "error"
    u = L.Usage()
    assert L.structured(Verdict, "wr_critic", "x", u).summary == "from openrouter"
    assert [(c["provider"], c["ok"]) for c in u.calls] == [("nebius", False), ("openrouter", True)]
    assert "ConnectionError" in u.calls[0]["error"] and u.calls[1]["attempt"] == 2
    assert set(u.summary["by_model"]) == {"nebius:nb-model", f"openrouter:{P.DEFAULT_CRITIC_MODEL}"}


def test_parse_failure_falls_back_and_total_failure_raises(fake, monkeypatch):
    monkeypatch.setenv("LLM_ROUTE_WR_CRITIC", "openrouter:a/one,openrouter:b/two")
    fake[("openrouter", "a/one")] = "unparsed"
    fake[("openrouter", "b/two")] = "error"
    u = L.Usage()
    with pytest.raises(RuntimeError, match="no model target succeeded"):
        L.structured(Verdict, "wr_critic", "x", u)
    assert len(u.calls) == 2 and not any(c["ok"] for c in u.calls)       # nothing fabricated


@pytest.mark.parametrize("spec", ["openrouter:a,openrouter:b,openrouter:c,openrouter:d", "bedrock:x", "openrouter",
                                  "nebius:"])
def test_route_validation_is_bounded_and_strict(spec):
    with pytest.raises(ValueError):
        P.parse_route(spec)


def test_roles_without_route_keep_original_models(fake, monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "m/main")
    monkeypatch.setenv("OPENROUTER_FAST_MODEL", "m/fast")
    assert [str(t) for t in P.route("investigator")] == ["openrouter:m/main"]
    assert [str(t) for t in P.route("planner", fast=True)] == ["openrouter:m/fast"]
