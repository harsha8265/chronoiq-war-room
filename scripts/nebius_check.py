"""Live Nebius integration check and cross-provider critic evaluation (run once NEBIUS_API_KEY is available).

    python -m scripts.nebius_check --list-models                 # which models your Nebius key can use
    python -m scripts.nebius_check --model <nebius-model-id>      # live critic call + cross-provider comparison

Without NEBIUS_API_KEY this exits with "not configured" and makes NO model call: no Nebius result is ever simulated.
The comparison feeds the SAME CriticReview schema and the SAME deterministic strategy comparisons (recomputed from the
digital twin, so no model generated them) to the Nebius critic and the OpenRouter critic, and records agreement with
the deterministic ranking, latency, tokens and errors for each. Output: docs/week3/evidence/cross_provider_critic.json
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "week3" / "evidence" / "cross_provider_critic.json"

CANDS = {  # deterministic candidates per scenario (same as tests/test_strategy_comparison.py)
    "checkout-pool": ["restore_pool", "restart_checkout", "rollback"],
    "checkout-pool-retry-storm": ["restore_pool", "rollback", "restart_checkout"],
    "payment-outage": ["failover", "restart_payment"],
    "login-jwks": ["revert_kid", "restart_gateway"],
    "inventory-unconfirmed": ["restart_inventory", "restart_checkout"],
}
DEF = {
    "restore_pool": ("RB-001", "restore_config", dict(service="checkout-service", property="db.pool.max_size", value=100)),
    "restart_checkout": ("RB-005", "restart_service", dict(service="checkout-service")),
    "restart_payment": ("RB-005", "restart_service", dict(service="payment-service")),
    "restart_inventory": ("RB-005", "restart_service", dict(service="inventory-service")),
    "rollback": ("RB-002", "rollback_deployment", dict(service="checkout-service", target_version="v2.4.0")),
    "restart_gateway": ("RB-003", "restart_service", dict(service="api-gateway")),
    "revert_kid": ("RB-006", "restore_config", dict(service="auth-service", property="jwt.signing_kid", value="k-2026-11")),
    "failover": ("RB-004", "failover_payment_processor", dict(service="payment-service", processor="backup")),
}


def comparison(scenario: str) -> str:
    from digital_twin import engine
    from digital_twin.simulation import Strategy, simulate, take_snapshot
    from incident_commander.simulator import SCENARIOS
    from incident_commander.tools import load_runbooks
    from strategies import ranking
    sc = copy.deepcopy(SCENARIOS[scenario])
    sc["health"] = engine.compute_health(sc["config"], sc["conditions"])
    snap, rbs = take_snapshot("k", sc), list(load_runbooks().values())
    strategies, sims = [], {}
    for n in CANDS[scenario]:
        rb, a, p = DEF[n]
        st = Strategy(strategy_id=n, name=n, action_type=a, params=p, runbook_id=rb)
        v = ranking.validate_strategy(st, rbs, sc["deployments"], snap)
        strategies.append({**st.model_dump(), "eligible": not v, "violations": v})
        if not v:
            sims[n] = simulate(snap, st).model_dump()
    comp = ranking.rank(strategies, sims)
    return (f"Incident: {sc['title']}. Strategies: " + json.dumps([{k: x[k] for k in ("strategy_id", "action_type", "params",
            "eligible", "violations")} for x in strategies]) + "\n\nDeterministic ranking and explanations: "
            + json.dumps({k: comp[k] for k in ("recommended", "criteria", "explanations", "tradeoffs")}))


def main() -> None:
    import config  # noqa: F401  (loads .env)
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-models", action="store_true")
    ap.add_argument("--model", help="Nebius model id to use for the critic")
    args = ap.parse_args()
    if not os.getenv("NEBIUS_API_KEY"):
        print("Nebius not configured (NEBIUS_API_KEY is not set). No Nebius call was made.")
        sys.exit(2)
    from agents.providers import providers
    p = providers()["nebius"]
    if args.list_models:
        from openai import OpenAI
        for m in OpenAI(api_key=p.api_key, base_url=p.base_url).models.list().data:
            print(m.id)
        return
    if not args.model:
        sys.exit("pass --model <nebius-model-id> (see --list-models)")
    from agents.llm import Usage, structured
    from incident_commander.war_room import CriticReview
    from agents.providers import DEFAULT_CRITIC_MODEL
    other = os.getenv("OPENROUTER_CRITIC_MODEL", DEFAULT_CRITIC_MODEL)
    results = []
    for scenario in CANDS:
        prompt = comparison(scenario)
        row = {"scenario": scenario}
        for label, route in (("nebius", f"nebius:{args.model}"), ("openrouter", f"openrouter:{other}")):
            os.environ["LLM_ROUTE_WR_CRITIC"] = route          # single-target route: no fallback inside the comparison
            u, t = Usage(), time.perf_counter()
            try:
                r = structured(CriticReview, "wr_critic", prompt, u)
                row[label] = {"ok": True, "agrees_with_ranking": r.agrees_with_ranking, "concerns": len(r.concerns),
                              "summary": r.summary[:300]}
            except Exception as e:  # recorded, never replaced by a made-up answer
                row[label] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
            row[label].update(wall_s=round(time.perf_counter() - t, 2), calls=u.calls)
        results.append(row)
        print(scenario, {k: (v.get("agrees_with_ranking"), v.get("ok")) for k, v in row.items() if k != "scenario"})
    both = [r for r in results if r["nebius"]["ok"] and r["openrouter"]["ok"]]
    summary = {"nebius_model": args.model, "openrouter_model": other, "scenarios": len(results),
               "nebius_ok": sum(r["nebius"]["ok"] for r in results), "openrouter_ok": sum(r["openrouter"]["ok"] for r in results),
               "critics_agree_with_each_other": sum(r["nebius"]["agrees_with_ranking"] == r["openrouter"]["agrees_with_ranking"]
                                                    for r in both), "compared": len(both),
               "run_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    OUT.write_text(json.dumps({"summary": summary, "results": results}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
