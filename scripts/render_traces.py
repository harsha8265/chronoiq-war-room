"""Render docs/week3/execution_traces.md from the persisted live benchmark traces (data/evaluation/war_room/results.json).

Only recorded values are used. Path differences are computed, not described by hand."""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = json.loads((ROOT / "data" / "evaluation" / "war_room" / "summary.json").read_text(encoding="utf-8"))


def norm_tools(seq: list[str]) -> tuple:
    """Collapse consecutive identical steps (parallel simulations) so paths compare by shape. `!` = failed call, `#n` = retry."""
    out = []
    for t in seq:
        base = t                                  # keep retry (#n) and failure (!) markers: they are part of the path
        if not out or out[-1] != base:
            out.append(base)
    return tuple(out)


def main() -> None:
    rows = [r for r in RES["results"] if r.get("kind") == "live" and r.get("trace")]
    lines = ["# Execution traces: dynamic agent behaviour (live benchmark)", "",
             f"Taken from `data/evaluation/war_room/summary.json` (benchmark run at {RES['run_at']}).",
             "Every value is recorded from the run: the commander's decisions (with their source: `model`, `fallback`, "
             "`precondition` or `policy`), the tool sequence, and the strategy types generated.", ""]
    shapes = Counter()
    for r in rows:
        t = r["trace"]
        shape = norm_tools(t["tool_sequence"])
        shapes[shape] += 1
        dec = "; ".join(f"{d['action']}" + (f"[{','.join(a['agent'] for a in d['assignments'])}]" if d.get("assignments") else "")
                        + f" ({d['source']})" for d in t["commander_decisions"]) or "–"
        lines += [f"## {r['id']} · {r['name']} → `{r['terminal']}`",
                  f"- **Commander decisions:** {dec}",
                  f"- **Tool path:** {' → '.join(shape)}",
                  f"- **Strategy types:** {', '.join(t['strategy_actions']) or 'none'} (final plan v{t['plan_versions'] or 0})"]
        if t["reassessments"]:
            ra = t["reassessments"][-1]
            lines.append(f"- **Reassessment:** {ra['changes']} → newly unhealthy {ra['newly_unhealthy']}")
        if r.get("escalation_reason"):
            lines.append(f"- **Stop reason:** {r['escalation_reason'][:220]}")
        lines.append("")
    distinct = len(shapes)
    dec_sources = Counter(d["source"] for r in rows for d in r["trace"]["commander_decisions"])
    first_moves = Counter(" + ".join(sorted(a["agent"] for a in r["trace"]["commander_decisions"][0]["assignments"]))
                          if r["trace"]["commander_decisions"] and r["trace"]["commander_decisions"][0]["assignments"]
                          else (r["trace"]["commander_decisions"][0]["action"] if r["trace"]["commander_decisions"] else "none")
                          for r in rows)
    extra_retrieval = [r["id"] for r in rows if sum(1 for x in r["trace"]["tool_sequence"] if "search_incident_evidence" in x) > 1]
    action_sets = Counter(tuple(sorted({a.split(":")[1] for a in r["trace"]["strategy_actions"]})) for r in rows)
    lines[5:5] = ["## Summary (computed)",
                  f"- **Live scenarios with traces:** {len(rows)}",
                  f"- **Distinct tool-path shapes:** **{distinct}**. Not every incident follows one predetermined sequence.",
                  f"- **Commander decision sources:** {dict(dec_sources)}",
                  f"- **First delegation (agents assigned):** {dict(first_moves)}",
                  *([f"- **Caveat:** the commander's *first* move was the same in every run (it assigned all three "
                      "investigators). Variation appears after that: follow-up delegation rounds, extra retrieval, the "
                      "strategies generated, reassessment and escalation."] if len(first_moves) == 1 else []),
                  f"- **Scenarios with additional evidence retrieval** (more than one search): {extra_retrieval or 'none'}",
                  f"- **Distinct sets of strategy action types:** {len(action_sets)}: "
                  + "; ".join(f"{', '.join(k) or 'none'} ×{v}" for k, v in action_sets.items()),
                  ""]
    (ROOT / "docs" / "week3" / "execution_traces.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(rows)} traces, {distinct} distinct path shapes")


if __name__ == "__main__":
    main()
