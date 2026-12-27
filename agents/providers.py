"""Provider-agnostic model routing: which provider + model serves each agent role, with bounded fallback.

Providers are OpenAI-compatible chat-completions endpoints, used through LangChain's ChatOpenAI with the same Pydantic
structured-output schemas (method="json_schema") regardless of provider.

- openrouter: always available when OPENROUTER_API_KEY is set (the default for every role).
- nebius:     Nebius Token Factory (https://api.tokenfactory.nebius.com/v1/, per its docs). OPTIONAL: enabled only when
              NEBIUS_API_KEY is set; a route that names nebius without a model (NEBIUS_CRITIC_MODEL etc.) is skipped.
              Startup never requires Nebius credentials.

Routes: env LLM_ROUTE_<ROLE> = "provider:model[,provider:model[,provider:model]]" (at most MAX_CHAIN entries), tried in
order on provider errors. Unconfigured providers in a route are skipped and recorded as skipped, never faked.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

MAX_CHAIN = 3
NEBIUS_DEFAULT_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"
# a non-Anthropic model for independent critique (verified on OpenRouter's model list to support structured outputs)
DEFAULT_CRITIC_MODEL = "google/gemini-4-hydrogen"
# claim verification: another non-Anthropic family; measured 27 s vs 46 s for the critic model on the T5 check
DEFAULT_VERIFIER_MODEL = "deepseek/deepseek-v4.1-flash-1214"


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    api_key: str

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)


@dataclass(frozen=True)
class Target:
    provider: str
    model: str

    def __str__(self) -> str:
        return f"{self.provider}:{self.model}"


def providers() -> dict[str, Provider]:
    return {
        "openrouter": Provider("openrouter", os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
                               os.getenv("OPENROUTER_API_KEY", "")),
        "nebius": Provider("nebius", os.getenv("NEBIUS_BASE_URL", NEBIUS_DEFAULT_BASE_URL), os.getenv("NEBIUS_API_KEY", "")),
    }


def _defaults() -> dict[str, str]:
    main = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-5.5")
    fast = os.getenv("OPENROUTER_FAST_MODEL", "anthropic/claude-haiku-5.5")
    critic = os.getenv("OPENROUTER_CRITIC_MODEL", DEFAULT_CRITIC_MODEL)
    nebius_critic = os.getenv("NEBIUS_CRITIC_MODEL", "")
    verifier = os.getenv("OPENROUTER_VERIFIER_MODEL", DEFAULT_VERIFIER_MODEL)    # independent family, fast and low cost
    third = os.getenv("OPENROUTER_COVERAGE_FALLBACK_MODEL", "qwen/qwen4-max")
    return {
        "wr_commander": f"openrouter:{fast}",
        "wr_strategist": f"openrouter:{main},openrouter:{fast}",
        "wr_report": f"openrouter:{main},openrouter:{fast}",
        # independent critique: a different model family from the strategist; Nebius first once configured
        "wr_critic": (f"nebius:{nebius_critic}," if nebius_critic else "") + f"openrouter:{critic}",
        # claim verification and material-finding analysis: same independent model family as the critic
        "wr_verifier": (f"nebius:{nebius_critic}," if nebius_critic else "") + f"openrouter:{verifier},openrouter:{critic}",
        "wr_material": (f"nebius:{nebius_critic}," if nebius_critic else "") + f"openrouter:{verifier},openrouter:{critic}",
        "wr_revise": f"openrouter:{main},openrouter:{fast}",
        # completeness: two judges from different families; the stricter verdict wins (verification/diagnosis.py)
        "wr_coverage": f"openrouter:{verifier},openrouter:{third}",
        "wr_coverage_b": f"openrouter:{critic},openrouter:{third}",
    }


def parse_route(spec: str) -> list[Target]:
    out = []
    for part in [p.strip() for p in spec.split(",") if p.strip()]:
        prov, sep, model = part.partition(":")
        if not sep or not model or prov not in ("openrouter", "nebius"):
            raise ValueError(f"invalid route entry {part!r}: expected provider:model with provider openrouter|nebius")
        out.append(Target(prov, model))
    if not out:
        raise ValueError("empty route")
    if len(out) > MAX_CHAIN:
        raise ValueError(f"route {spec!r} has {len(out)} entries; at most {MAX_CHAIN} (bounded fallback)")
    return out


def route(role: str, fast: bool = False) -> list[Target]:
    """Ordered candidates for a role. Roles without a route keep the original behaviour (main or fast OpenRouter model)."""
    env = os.getenv(f"LLM_ROUTE_{role.upper()}")
    spec = env or _defaults().get(role)
    if not spec:
        spec = "openrouter:" + (os.getenv("OPENROUTER_FAST_MODEL", "anthropic/claude-haiku-5.5") if fast
                                else os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-5.5"))
    return parse_route(spec)


def describe() -> dict:
    """Effective configuration for the UI / docs (never includes keys)."""
    p = providers()
    return {"providers": {k: {"enabled": v.enabled, "base_url": v.base_url} for k, v in p.items()},
            "routes": {r: [str(t) for t in route(r)] for r in _defaults()}}
