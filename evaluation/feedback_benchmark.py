"""Regression benchmark for the Week 2 evaluator feedback (T5 and the role of the v2.4.1 retries).

    python -m evaluation.feedback_benchmark          -> data/evaluation/feedback/{results.json}, docs/week3/feedback_evaluation.md

Parts
  A. T5 regression: the ORIGINAL submitted Week 2 answer (default single-call mode, read from the Week 2 results file,
     read-only) vs the same answer after claim verification + material-fact coverage + bounded revision, on the
     EXACT evidence context it was generated from (labels E01.. reconstructed from its saved evidence_doc_ids).
  B. Historical cutoffs around the 11:30 correction: live Week 2 retrieval at 11:00 (before) and 11:45 (after),
     verified with the same pipeline; correction availability and supersession are checked deterministically.

Grading (never shown to the agents): T5 expected facts from the Week 2 benchmark, plus a v2.4.1 rubric derived from the
source documents (DOC-012, DOC-019, DOC-021/022, DOC-023, DOC-024). The judge is a third model family
(LLM_ROUTE_FEEDBACK_JUDGE, default openai/gpt-6.1-terra), separate from the verifier and the reviser.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "evaluation" / "feedback"
WEEK2_RESULTS = ROOT.parent / "chronoiq" / "data" / "evaluation" / "results.jsonl"
ORIGINAL = OUT / "week2_t5_original.json"
os.environ.setdefault("LLM_ROUTE_FEEDBACK_JUDGE", "openrouter:openai/gpt-6.1-terra")

T5_Q = "Which information about the checkout incident only became available after the 10:45 rollback?"
T5_EXPECTED = ["10:50 alert resolved / recovery", "11:30 correction that PayFlow was not down",
               "postmortem identifying v2.4.1 retries as a contributing factor"]
# rubric items derived from the source documents, not from any expected conclusion
V241_RUBRIC = [
    "names v2.4.1 (or its payment-authorisation retries) explicitly",
    "explains the mechanism: retries held orders-db connections longer / connection hold time rose (DOC-024, DOC-019)",
    "states the role proportionately: a contributing factor, not the primary trigger (pool reduction)",
    "notes that recovery happened with v2.4.1 still deployed, consistent with it not being the primary cause (DOC-021/022)",
    "connects the 11:30 correction: retries were waiting on the team's own DB connections, not on the gateway (DOC-023)",
]
CUTOFF_Q = ("What caused the checkout errors, and what did the PaymentClient retries and timeouts indicate? "
            "Explain how the understanding changed over time.")


class FactScore(BaseModel):
    covered: list[bool] = Field(description="one entry per expected fact, in order: is it explicitly conveyed?")
    notes: str = ""


class RubricScore(BaseModel):
    met: list[bool] = Field(description="one entry per rubric item, in order")
    proportionate: bool = Field(description="is the v2.4.1 role stated no stronger and no weaker than the evidence?")
    notes: str = ""


class ClaimCheck(BaseModel):
    verdicts: list[Literal["supported", "partially_supported", "contradicted", "insufficient_evidence"]]


def load_original() -> dict:
    if not ORIGINAL.exists():
        raw = WEEK2_RESULTS.read_bytes()                      # read-only access to the submitted Week 2 repository
        row = next(json.loads(l) for l in raw.decode("utf-8").splitlines()
                   if json.loads(l)["id"] == "T5" and json.loads(l)["variant"] == "F_chronoiq_single")
        OUT.mkdir(parents=True, exist_ok=True)
        ORIGINAL.write_text(json.dumps({"source": "chronoiq (Week 2) data/evaluation/results.jsonl",
                                        "source_md5": hashlib.md5(raw).hexdigest(), "row": row}, indent=1), encoding="utf-8")
    return json.loads(ORIGINAL.read_text(encoding="utf-8"))["row"]


def evidence_from_docs(doc_ids: list[str]) -> list[dict]:
    from verification.diagnosis import to_ts
    docs = {d["doc_id"]: d for d in map(json.loads, (ROOT / "data" / "raw" / "documents.jsonl").open(encoding="utf-8"))}
    return [{"label": f"E{i:02d}", "doc_id": k, "source": f"{docs[k]['source_type']} {docs[k]['source_id']}",
             "text": docs[k]["text"], "event_ts": to_ts(docs[k]["event_time"]), "observed_ts": to_ts(docs[k]["observed_time"])}
            for i, k in enumerate(doc_ids, start=1)]


def evidence_from_investigation(r: dict) -> list[dict]:
    return [{"label": e.label, "doc_id": e.doc_id, "source": f"{e.source_type} {e.source_id}", "text": e.text,
             "event_ts": e.event_ts, "observed_ts": e.observed_ts} for e in r["evidence"]]


def temporal_claim_accuracy(claims: list[dict], evidence: list[dict]) -> float | None:
    """Deterministic: a claim that states clock times (HH:MM) is temporally accurate if every stated time appears in
    the text or the event/observation time of its cited evidence, and that evidence is within the cutoff."""
    from verification.diagnosis import iso
    idx = {e["label"]: e for e in evidence}
    timed = [c for c in claims if re.search(r"\b\d{1,2}:\d{2}\b", c["text"])]
    if not timed:
        return None
    ok = 0
    for c in timed:
        cited = [idx[l] for l in c["cited"] if l in idx]
        pool = " ".join(e["text"] + " " + (iso(e["event_ts"]) or "") + " " + (iso(e["observed_ts"]) or "") for e in cited)
        times = re.findall(r"\b(\d{1,2}:\d{2})\b", c["text"])
        ok += bool(cited) and c["status"] != "temporally_unavailable" and all(t.zfill(5) in pool for t in times)
    return round(ok / len(timed), 3)


def judge(answer: str, evidence: list[dict], usage) -> dict:
    from agents.llm import structured
    from verification.diagnosis import evidence_block
    ev = evidence_block(evidence)
    f = structured(FactScore, "feedback_judge", f"EXPECTED FACTS:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(T5_EXPECTED))
                   + f"\n\nANSWER:\n{answer}\n\nEvidence:\n{ev}\n\nTASK: facts", usage)
    r = structured(RubricScore, "feedback_judge", "RUBRIC (role of the v2.4.1 retries):\n"
                   + "\n".join(f"{i}. {x}" for i, x in enumerate(V241_RUBRIC)) + f"\n\nANSWER:\n{answer}\n\nEvidence:\n{ev}"
                   + "\n\nTASK: rubric", usage)
    return {"facts": f.covered[:len(T5_EXPECTED)], "fact_coverage": round(sum(f.covered[:3]) / 3, 3),
            "v241_items": r.met[:len(V241_RUBRIC)], "v241_score": round(sum(r.met[:5]) / 5, 3),
            "v241_proportionate": r.proportionate, "notes": (f.notes + " | " + r.notes)[:600]}


def claim_accuracy(claims: list[dict], evidence: list[dict], usage) -> float | None:
    """Independent judge labels each verified claim; accuracy = agreement with the pipeline's final status
    (superseded / temporally_unavailable are compared as 'not supported')."""
    from agents.llm import structured
    from verification.diagnosis import evidence_block
    if not claims:
        return None
    lst = "\n".join(f"{i}. {c['text']}" for i, c in enumerate(claims))
    j = structured(ClaimCheck, "feedback_judge", f"CLAIMS:\n{lst}\n\nEvidence:\n{evidence_block(evidence)}\n\n"
                   "TASK: claims (one verdict per claim, in order)", usage)
    norm = lambda s: "supported" if s in ("supported", "partially_supported") else "not_supported"  # noqa: E731
    pairs = list(zip([c["status"] for c in claims], j.verdicts))
    return round(sum(norm(a) == norm(b) for a, b in pairs) / len(pairs), 3) if pairs else None


def part_a(usage) -> dict:
    from agents.llm import structured
    from verification.diagnosis import verify_and_revise, verify_answer
    row = load_original()
    ev = evidence_from_docs(row["evidence_doc_ids"])
    before = verify_answer(T5_Q, row["answer"], ev, None, structured, usage)
    t0 = time.perf_counter()
    after = verify_and_revise(T5_Q, row["answer"], ev, None, structured, usage)
    secs = round(time.perf_counter() - t0, 1)
    fin = after["final"]
    res = {"question": T5_Q, "original_week2": {"variant": row["variant"], "judge_correctness_week2": row["correctness"],
                                                "faithfulness_week2": row["faithfulness"]},
           "before": {"answer": row["answer"], "coverage": before["coverage"], "faithfulness": before["faithfulness"],
                      "gaps": [g["finding"] for g in before["gaps"]], "claims": before["claims"],
                      "temporal_claim_accuracy": temporal_claim_accuracy(before["claims"], ev),
                      "judge": judge(row["answer"], ev, usage), "claim_accuracy": claim_accuracy(before["claims"], ev, usage)},
           "after": {"answer": fin["answer"], "status": after["status"], "revisions": after["revisions"],
                     "coverage": fin["coverage"], "faithfulness": fin["faithfulness"],
                     "gaps": [g["finding"] for g in fin["gaps"]], "claims": fin["claims"],
                     "corrections": after["corrections"], "correction_explanation": after["correction_explanation"],
                     "temporal_claim_accuracy": temporal_claim_accuracy(fin["claims"], ev),
                     "judge": judge(fin["answer"], ev, usage), "claim_accuracy": claim_accuracy(fin["claims"], ev, usage),
                     "seconds": secs},
           "material_findings": before["findings"]}
    return res


def part_b(usage) -> dict:
    from agents.llm import structured
    from verification.diagnosis import verify_and_revise
    from workflows.investigation import investigate
    from verification.diagnosis import to_ts
    out = {}
    for name, cutoff in (("before_correction", "2026-12-15T11:00:00Z"), ("after_correction", "2026-12-15T11:45:00Z")):
        r = investigate(CUTOFF_Q, "INC-001", to_ts(cutoff), mode="single")
        ev = evidence_from_investigation(r)
        v = verify_and_revise(CUTOFF_Q, r["report"].answer, ev, cutoff, structured, usage)
        fin = v["final"]
        docs_in_ctx = [e["doc_id"] for e in ev]
        superseded = [c for c in fin["claims"] if c["status"] == "superseded"]
        d016 = [c for c in fin["claims"] if "DOC-016" in c["supporting_docs"] and "DOC-023" not in c["supporting_docs"]]
        out[name] = {"cutoff": cutoff, "evidence_docs": docs_in_ctx, "late_evidence": [e["doc_id"] for e in ev if e["observed_ts"] > to_ts(cutoff)],
                     "corrections": v["corrections"], "status": v["status"], "revisions": v["revisions"],
                     "coverage": fin["coverage"], "faithfulness": fin["faithfulness"],
                     "temporally_unavailable_claims": [c["text"] for c in fin["claims"] if c["status"] == "temporally_unavailable"],
                     "superseded_claims": [c["text"] for c in superseded], "doc016_only_claims": [(c["text"], c["status"]) for c in d016],
                     "correction_explanation": v["correction_explanation"], "answer": fin["answer"],
                     "temporal_claim_accuracy": temporal_claim_accuracy(fin["claims"], ev)}
    b, a = out["before_correction"], out["after_correction"]
    out["checks"] = {
        "before: correction excluded (not yet observable)": not b["corrections"] and "DOC-023" not in b["evidence_docs"],
        "before: no evidence after cutoff": not b["late_evidence"],
        "after: correction DOC-023 -> DOC-016 identified": any(c["correction_doc"] == "DOC-023" and c["superseded_doc"] == "DOC-016"
                                                               for c in a["corrections"]) if "DOC-023" in a["evidence_docs"] else None,
        "after: claims resting only on DOC-016 marked superseded": (all(s == "superseded" for _, s in a["doc016_only_claims"])
                                                                    if a["doc016_only_claims"] else None),
        "after: correction explained (before / correction / change)": bool(a["correction_explanation"].strip()) if a["corrections"] else None,
    }
    return out


def part_r(usage, n: int = 3) -> dict:
    """Reliability of the completeness check: n independent full checks of the ORIGINAL T5 answer. Records coverage,
    whether the v2.4.1-mechanism gap is flagged (a gap whose text or missing specifics mention hold time / held
    connections), judge disagreements and specifics-gate downgrades."""
    from agents.llm import structured
    from verification.diagnosis import verify_answer
    row = load_original()
    ev = evidence_from_docs(row["evidence_doc_ids"])
    runs = []
    for _ in range(n):
        r = verify_answer(T5_Q, row["answer"], ev, None, structured, usage)
        mech = [g for g in r["gaps"] if re.search(r"hold time|held .*connection|holding .*connection|connection hold",
                                                  (g["finding"] + " " + " ".join(g.get("missing_specifics", []))).lower())]
        runs.append({"coverage": r["coverage"], "gaps": [(g["status"], g["finding"][:140], g.get("missing_specifics")) for g in r["gaps"]],
                     "mechanism_gap_flagged": bool(mech),
                     "judge_disagreements": sum(len({v for v in f.get("votes", {}).values() if v}) > 1 for f in r["findings"]),
                     "gate_downgrades": sum(bool(f.get("missing_specifics")) and f["status"] == "mentioned_without_significance"
                                            for f in r["findings"]),
                     "findings": len(r["findings"])})
    covs = [x["coverage"] for x in runs]
    return {"runs": runs, "coverage_values": covs, "mechanism_gap_flagged": f"{sum(x['mechanism_gap_flagged'] for x in runs)}/{n}",
            "any_gap_flagged": f"{sum(bool(x['gaps']) for x in runs)}/{n}"}


def part_c() -> dict:
    """Live correction-driven replanning in the War Room: investigate at 10:28 (gateway theory current), let new evidence
    become observable (10:41: PayFlow probe healthy at 10:35, config change found at 10:40), approve the OLD plan, and
    check that nothing executes, the diagnosis is re-verified, dependent strategies are invalidated and a fresh approval
    is requested. Evidence after 10:45 is not used: it describes the historical rollback, not this simulated twin."""
    import incident_commander.war_room as WR
    from incident_commander.simulator import get_simulator
    sim = get_simulator()
    t0 = time.perf_counter()
    s = WR.start("checkout-pool-early", "Investigate this production incident, identify affected services, compare "
                 "remediation strategies and recommend the safest effective resolution. Request my approval before making changes.")
    first = {"diagnosis": {k: s["diagnosis"].get(k) for k in ("status", "coverage", "faithfulness", "version")},
             "claims": [(c["claim_id"], c["status"], c["text"][:120]) for c in s["diagnosis"]["claims"]],
             "strategies": [(x["strategy_id"], x["action_type"], x["params"].get("service"), x["eligible"], x.get("depends_on_claims"))
                            for x in s["strategies"]], "recommended": s["comparison"].get("recommended"),
             "awaiting": s["awaiting_approval"]}
    if not s["awaiting_approval"]:
        return {"first": first, "terminal": s["status"], "checks": {"paused for approval": False}}
    sim.advance_knowledge(s["incident_key"], "2026-12-15T10:41:00Z")
    pick = s["comparison"].get("recommended") or next(r["strategy_id"] for r in s["comparison"]["rows"] if r["status"] == "eligible")
    s = WR.resume(s["thread_id"], "approve", pick, "benchmark")
    ra = (s.get("reassessments") or [{}])[-1]
    second = {"diagnosis": {k: s["diagnosis"].get(k) for k in ("status", "coverage", "faithfulness", "version")},
              "claims": [(c["claim_id"], c["status"], c["text"][:120]) for c in s["diagnosis"]["claims"]],
              "strategies": [(x["strategy_id"], x["action_type"], x["params"].get("service"), x["eligible"], x["violations"][:2])
                             for x in s["strategies"]], "reassessment": ra}
    checks = {"stale approval not executed": sim.receipts(s["incident_key"]) == [],
              "knowledge change detected": ra.get("knowledge_change", {}).get("to") == "2026-12-15T10:41:00Z",
              "diagnosis re-verified (new version)": s["diagnosis"]["version"] != first["diagnosis"]["version"],
              "earlier diagnosis kept for provenance": len(s.get("diagnosis_history", [])) >= 1,
              "strategies re-planned (plan v2)": s.get("plan_version") == 2,
              "fresh approval requested": bool(s.get("awaiting_approval"))}
    return {"first": first, "second": second, "checks": checks, "wall_s": round(time.perf_counter() - t0, 1),
            "usage": s.get("usage", {}).get("by_model")}


def write_report(res: dict) -> None:
    A, B = res["t5"], res["cutoffs"]
    b, a = A["before"], A["after"]
    pct = lambda x: "n/a" if x is None else f"{x:.0%}"  # noqa: E731
    lines = ["# Week 2 feedback regression: T5 and the role of the v2.4.1 retries", "",
             f"Run {res['run_at']}. Generated by `evaluation/feedback_benchmark.py` from `data/evaluation/feedback/results.json`.",
             f"Models: verifier/material `{res['models']['verifier']}`, reviser `{res['models']['reviser']}`, judge `{res['models']['judge']}`.",
             "", "## A. T5 regression (same evidence context as the original Week 2 answer)", "",
             "| metric | original Week 2 answer | after verification + revision |", "|---|---|---|",
             f"| Expected T5 facts conveyed (judge) | {pct(b['judge']['fact_coverage'])} | {pct(a['judge']['fact_coverage'])} |",
             f"| v2.4.1 role rubric (5 evidence-derived items, judge) | {pct(b['judge']['v241_score'])} | {pct(a['judge']['v241_score'])} |",
             f"| v2.4.1 role proportionate (judge) | {b['judge']['v241_proportionate']} | {a['judge']['v241_proportionate']} |",
             f"| Material-fact coverage (verifier, high-importance findings) | {pct(b['coverage'])} | {pct(a['coverage'])} |",
             f"| Claim-level faithfulness (claims supported) | {pct(b['faithfulness'])} | {pct(a['faithfulness'])} |",
             f"| Atomic claim accuracy (pipeline status vs independent judge) | {pct(b['claim_accuracy'])} | {pct(a['claim_accuracy'])} |",
             f"| Temporal claim accuracy (deterministic) | {pct(b['temporal_claim_accuracy'])} | {pct(a['temporal_claim_accuracy'])} |",
             f"| Claims extracted | {len(b['claims'])} | {len(a['claims'])} |", "",
             f"Week 2's own judge had scored this answer correctness {A['original_week2']['judge_correctness_week2']} and "
             f"faithfulness {A['original_week2']['faithfulness_week2']}: a faithful answer can still be incomplete.", "",
             "**v2.4.1 rubric items met (original → revised):**", ""]
    for i, item in enumerate(V241_RUBRIC):
        lines.append(f"- {item}: {b['judge']['v241_items'][i] if i < len(b['judge']['v241_items']) else '?'} → "
                     f"{a['judge']['v241_items'][i] if i < len(a['judge']['v241_items']) else '?'}")
    lines += ["", "**Coverage gaps the verifier found in the original answer:**", ""] + [f"- {g}" for g in b["gaps"] or ["none"]]
    lines += ["", f"**Revised answer** (status `{a['status']}`, {a['revisions']} revision, {a['seconds']} s):", "", "> " + a["answer"].replace("\n", "\n> ")]
    R = res.get("reliability")
    if R:
        lines += ["", "## R. Reliability of the completeness check (original T5 answer, independent repeats)", "",
                  "| run | coverage | v2.4.1 mechanism gap flagged | judge disagreements | specifics-gate downgrades |",
                  "|---|---|---|---|---|"]
        lines += [f"| {i + 1} | {pct(x['coverage'])} | {x['mechanism_gap_flagged']} | {x['judge_disagreements']} | {x['gate_downgrades']} |"
                  for i, x in enumerate(R["runs"])]
        lines += ["", f"Mechanism gap flagged in {R['mechanism_gap_flagged']} runs; any gap flagged in {R['any_gap_flagged']}."]
    lines += ["", "## B. Historical cutoffs around the 11:30 correction (live retrieval)", "", "| check | result |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in B["checks"].items()]
    for k in ("before_correction", "after_correction"):
        x = B[k]
        lines += ["", f"**{k}** (cutoff {x['cutoff']}): status `{x['status']}`, coverage {pct(x['coverage'])}, faithfulness "
                  f"{pct(x['faithfulness'])}, temporal claim accuracy {pct(x['temporal_claim_accuracy'])}, corrections "
                  f"{[(c['correction_doc'], c['superseded_doc']) for c in x['corrections']] or 'none'}, superseded claims "
                  f"{len(x['superseded_claims'])}."]
        if x["correction_explanation"]:
            lines += ["", "> " + x["correction_explanation"].replace("\n", "\n> ")]
    C = res.get("replanning")
    if C:
        lines += ["", "## C. Correction-driven replanning in the War Room (live)", "", "| check | result |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in C["checks"].items()]
        lines += ["", f"First diagnosis {C['first']['diagnosis']}; strategies {C['first']['strategies']}.",
                  f"After new evidence: diagnosis {C.get('second', {}).get('diagnosis')}; strategies {C.get('second', {}).get('strategies')}."]
    lines += ["", "## Limitations", "", "- One question (T5) plus two cutoffs, one run each: indicative, not statistical.",
              "- The judge is a model; its rubric items come from the source documents, not from a forced conclusion.",
              "- Model usage for this benchmark: " + json.dumps(res["usage"]["by_model"])]
    (ROOT / "docs" / "week3" / "feedback_evaluation.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    import config  # noqa: F401
    from agents.llm import Usage
    from agents.providers import route
    u = Usage()
    if os.getenv("FEEDBACK_ONLY_C") == "1":                  # re-run only the War Room replanning part
        prev = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
        prev["replanning"] = part_c()
        prev["replanning_rerun_at"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
        (OUT / "results.json").write_text(json.dumps(prev, indent=1, default=str), encoding="utf-8")
        write_report(prev)
        print(json.dumps(prev["replanning"]["checks"], indent=1), prev["replanning"]["second"]["diagnosis"])
        return
    res = {"run_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "reliability": part_r(u), "t5": part_a(u),
           "cutoffs": part_b(u)}
    if os.getenv("FEEDBACK_SKIP_WAR_ROOM") != "1":
        res["replanning"] = part_c()
    res["models"] = {"verifier": str(route("wr_verifier")[0]), "reviser": str(route("wr_revise")[0]),
                     "judge": str(route("feedback_judge")[0])}
    res["usage"] = u.summary
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    write_report(res)
    print(json.dumps({"reliability": {k: res["reliability"][k] for k in ("coverage_values", "mechanism_gap_flagged", "any_gap_flagged")},
                      "t5_before": {k: res["t5"]["before"]["judge"][k] for k in ("fact_coverage", "v241_score")},
                      "t5_after": {k: res["t5"]["after"]["judge"][k] for k in ("fact_coverage", "v241_score")},
                      "coverage": (res["t5"]["before"]["coverage"], res["t5"]["after"]["coverage"]),
                      "cutoff_checks": res["cutoffs"]["checks"],
                      "replanning_checks": (res.get("replanning") or {}).get("checks")}, indent=1, default=str))


if __name__ == "__main__":
    main()
