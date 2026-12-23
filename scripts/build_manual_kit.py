"""Build the manual-investigation kit: the SAME inputs the War Room sees, as plain files for a human responder.

    python -m scripts.build_manual_kit            -> docs/week3/manual_baseline/kit/

The answer key (origin, affected services, best strategy) is NOT included in the kit.
"""
import json
import shutil
from pathlib import Path

from digital_twin import engine
from digital_twin.topology import DEPENDENCIES
from incident_commander.simulator import SCENARIOS

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "docs" / "week3" / "manual_baseline" / "kit"
SCENARIO = "checkout-pool"


def main() -> None:
    sc = SCENARIOS[SCENARIO]
    if KIT.exists():
        shutil.rmtree(KIT)
    (KIT / "runbooks").mkdir(parents=True)
    cutoff = sc["now"]
    docs = [json.loads(line) for line in (ROOT / "data" / "raw" / "documents.jsonl").open(encoding="utf-8")]
    visible = [d for d in docs if d["observed_time"] <= cutoff]          # same temporal cutoff the agent uses
    with (KIT / "evidence.md").open("w", encoding="utf-8") as f:
        f.write(f"# Evidence available at {cutoff} ({len(visible)} documents, unordered by relevance)\n\n")
        for d in sorted(visible, key=lambda d: d["observed_time"]):
            f.write(f"## {d['doc_id']} · {d['source_type']} {d['source_id']} · observed {d['observed_time']}\n"
                    f"**{d['title']}** (by {d['author']})\n\n{d['text']}\n\n")
    health = engine.compute_health(sc["config"], sc["conditions"])
    (KIT / "dashboard.json").write_text(json.dumps(engine.summarize_metrics(health), indent=1), encoding="utf-8")
    (KIT / "deployments.json").write_text(json.dumps(sc["deployments"], indent=1), encoding="utf-8")
    for p in sorted((ROOT / "data" / "runbooks").glob("RB-*.json")):
        shutil.copy(p, KIT / "runbooks" / p.name)
    (KIT / "README.md").write_text(
        f"# Manual incident kit: {sc['title']}\n\nIncident {sc['incident_id']}, now = {cutoff}.\n\n"
        f"Reported symptom: {sc['description']}\n\n"
        "Files: `dashboard.json` (current metrics for all 8 services), `deployments.json` (recent changes), "
        "`evidence.md` (all tickets, chat, alerts, ADRs and postmortems observable at this time), `runbooks/`.\n\n"
        "Topology (A depends on B): " + ", ".join(f"{a}→{b}" for a, b in DEPENDENCIES) + ".\n", encoding="utf-8")
    print(f"kit written to {KIT} ({len(visible)} documents)")


if __name__ == "__main__":
    main()
