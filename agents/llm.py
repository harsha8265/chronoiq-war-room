"""Provider-agnostic chat models with structured (Pydantic) output, bounded fallback and per-call telemetry."""
from __future__ import annotations

import logging
import time
from functools import lru_cache
from typing import TypeVar

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from openai import RateLimitError
from pydantic import BaseModel

from agents.providers import providers, route
from config import PROMPTS_DIR, get_settings

log = logging.getLogger("chronoiq.llm")
T = TypeVar("T", bound=BaseModel)
_TEMPLATE = ChatPromptTemplate.from_messages([("system", "{system}"), ("human", "{user}")])


@lru_cache(maxsize=None)
def prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


@lru_cache(maxsize=4)
def chat(fast: bool = False) -> ChatOpenAI:
    s = get_settings()
    s.require("openrouter_api_key")
    return ChatOpenAI(model=s.openrouter_fast_model if fast else s.openrouter_model, api_key=s.openrouter_api_key,
                      base_url=s.openrouter_base_url, temperature=0, max_tokens=6000, timeout=90, max_retries=2)


class Usage:
    """Mutable per-investigation record of model calls: provider, model, latency, tokens, errors and fallbacks."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def add(self, node: str, model: str, ms: float, raw, provider: str = "openrouter", error: str | None = None,
            attempt: int = 1) -> None:
        um = getattr(raw, "usage_metadata", None) or {}
        self.calls.append({"node": node, "provider": provider, "model": model, "attempt": attempt, "ms": round(ms),
                           "input_tokens": um.get("input_tokens", 0), "output_tokens": um.get("output_tokens", 0),
                           "ok": error is None, "error": error})

    @property
    def summary(self) -> dict:
        ok = [c for c in self.calls if c["ok"]]
        by = {}
        for c in self.calls:
            k = f"{c['provider']}:{c['model']}"
            b = by.setdefault(k, {"calls": 0, "errors": 0, "ms": 0, "input_tokens": 0, "output_tokens": 0})
            b["calls"] += 1
            b["errors"] += 0 if c["ok"] else 1
            for f in ("ms", "input_tokens", "output_tokens"):
                b[f] += c[f]
        return {"model_calls": len(ok),
                "input_tokens": sum(c["input_tokens"] for c in self.calls),
                "output_tokens": sum(c["output_tokens"] for c in self.calls),
                "llm_ms": sum(c["ms"] for c in self.calls),
                "failed_calls": len(self.calls) - len(ok), "by_model": by}


@lru_cache(maxsize=16)
def _client(provider: str, model: str) -> ChatOpenAI:
    p = providers()[provider]
    return ChatOpenAI(model=model, api_key=p.api_key, base_url=p.base_url, temperature=0, max_tokens=12000, timeout=120,
                      max_retries=1)


def _invoke(chain, sys: str, user: str, role: str):
    for attempt in range(4):                      # bounded rate-limit backoff per target
        try:
            return chain.invoke({"system": sys, "user": user}, {"run_name": role})
        except RateLimitError:
            if attempt == 3:
                raise
            wait = min(30, 8 * (attempt + 1))
            log.warning("rate limited on %s, retrying in %ss", role, wait)
            time.sleep(wait)


def structured(schema: type[T], role: str, user: str, usage: Usage | None = None, fast: bool = False) -> T:
    """Same Pydantic schema on every provider. Tries the role's route in order (bounded); records every attempt.
    Unconfigured providers are skipped (recorded, never simulated). Raises if no target succeeds."""
    sys = prompt("shared_rules") + "\n\n" + prompt(role)
    errors = []
    for i, tgt in enumerate(route(role, fast), start=1):
        prov = providers()[tgt.provider]
        if not prov.enabled:
            errors.append(f"{tgt}: skipped (provider not configured)")
            if usage is not None:
                usage.add(role, tgt.model, 0, None, tgt.provider, "skipped: provider not configured", i)
            continue
        model = _client(tgt.provider, tgt.model)
        # LCEL chain: prompt template -> chat model with Pydantic structured output.
        chain = _TEMPLATE | model.with_structured_output(schema, method="json_schema", include_raw=True)
        t, out = time.perf_counter(), None
        try:
            out = _invoke(chain, sys, user, role)
            if out.get("parsed") is None:
                raise RuntimeError(f"structured output failed to parse: {str(out.get('parsing_error'))[:200]}")
        except Exception as e:  # noqa: BLE001 - recorded, then bounded fallback to the next target
            ms = (time.perf_counter() - t) * 1000
            msg = f"{type(e).__name__}: {str(e)[:200]}"
            errors.append(f"{tgt}: {msg}")
            if usage is not None:
                usage.add(role, tgt.model, ms, out.get("raw") if isinstance(out, dict) else None, tgt.provider, msg, i)
            log.warning("llm node=%s target=%s failed: %s", role, tgt, msg)
            continue
        ms = (time.perf_counter() - t) * 1000
        if usage is not None:
            usage.add(role, tgt.model, ms, out["raw"], tgt.provider, None, i)
        log.info("llm node=%s provider=%s model=%s ms=%d attempt=%d", role, tgt.provider, tgt.model, ms, i)
        return out["parsed"]
    raise RuntimeError(f"{role}: no model target succeeded: " + " | ".join(errors))
