"""Week 3 agent configuration (environment-driven, validated)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import config  # loads .env  # noqa: F401
from config import ROOT


def _int(name: str, default: int, lo: int = 0) -> int:
    v = int(os.getenv(name, default))
    if v < lo:
        raise ValueError(f"{name} must be >= {lo}")
    return v


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else (ROOT / p).resolve()


@dataclass(frozen=True)
class AgentSettings:
    max_tool_calls: int = field(default_factory=lambda: _int("AGENT_MAX_TOOL_CALLS", 12, 1))
    max_rounds: int = field(default_factory=lambda: _int("AGENT_MAX_INVESTIGATION_ROUNDS", 3, 1))
    max_retries: int = field(default_factory=lambda: _int("AGENT_MAX_RETRIES", 2, 0))
    retry_backoff_s: float = field(default_factory=lambda: float(os.getenv("AGENT_RETRY_BACKOFF_S", "0.5")))
    checkpoint_db: Path = field(default_factory=lambda: _path("AGENT_CHECKPOINT_DB", "data/agent_state.sqlite"))
    simulator_db: Path = field(default_factory=lambda: _path("INCIDENT_SIMULATOR_DB", "data/simulator_state.sqlite"))
    simulation_mode: bool = field(default_factory=lambda: os.getenv("AGENT_SIMULATION_MODE", "true").lower() == "true")

    def __post_init__(self):
        if not self.simulation_mode:
            raise RuntimeError("AGENT_SIMULATION_MODE must be true: this agent only acts on the local simulator.")


def get_agent_settings() -> AgentSettings:
    return AgentSettings()
