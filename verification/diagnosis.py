"""Atomic claim verification, material-fact coverage and temporal-correction awareness for an investigation answer.

Pipeline (bounded):  material findings (from question + evidence only)  ->  claim extraction + semantic verification +
coverage (independent model)  ->  deterministic checks (citations, temporal eligibility, supersession)  ->  at most
MAX_REVISIONS revision rounds when material findings are not adequately addressed  ->  verified diagnosis.

Never shown to any model here: benchmark expected answers. Deterministic code decides citation validity, temporal
eligibility and supersession; a valid citation id is never treated as proof that the cited passage supports a claim.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

MAX_REVISIONS = 1
STATUSES = ("supported", "partially_supported", "contradicted", "insufficient_evidence", "superseded",
            "temporally_unavailable")
COVERAGE = ("addressed", "mentioned_without_significance", "misinterpreted", "omitted")
DOCS = Path(__file__).resolve().parents[1] / "data" / "raw" / "documents.jsonl"


# ----------------------------------------------------------------------------- model output schemas (explicit fields)
class MaterialFinding(BaseModel):
    finding: str = Field(description="one material finding the evidence supports and the question needs")
    evidence: list[str] = Field(default_factory=list, description="evidence labels such as E03")
    importance: Literal["high", "medium"] = "high"


class MaterialSet(BaseModel):
    findings: list[MaterialFinding] = Field(default_factory=list)


class ClaimJudgement(BaseModel):
    text: str = Field(description="one atomic, checkable statement made by the answer")
    classification: Literal["observed_fact", "human_statement", "analysis", "inference"]
    cited: list[str] = Field(default_factory=list, description="evidence labels the answer cites for this statement")
    verdict: Literal["supported", "partially_supported", "contradicted", "insufficient_evidence"]
    supporting: list[str] = Field(default_factory=list, description="labels whose TEXT supports the statement")
    contradicting: list[str] = Field(default_factory=list, description="labels whose TEXT contradicts it")
    reason: str = ""


class CoverageJudgement(BaseModel):
    finding_index: int
    status: Literal["addressed", "mentioned_without_significance", "misinterpreted", "omitted"]
    note: str = ""


class Verification(BaseModel):
    claims: list[ClaimJudgement] = Field(default_factory=list)
    coverage: list[CoverageJudgement] = Field(default_factory=list)


class Revision(BaseModel):
    answer: str
    correction_explanation: str = Field(default="", description="before / correction / what changed / uncertain; "
                                                                  "empty when no correction is in scope")


# ----------------------------------------------------------------------------- deterministic helpers
@lru_cache(maxsize=1)
def doc_meta() -> dict[str, dict]:
    out = {}
    for line in DOCS.open(encoding="utf-8"):
        d = json.loads(line)
        out[d["doc_id"]] = {k: d.get(k) for k in ("event_time", "observed_time", "supersedes", "source_type", "source_id")}
    return out


def iso(ts: int | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_ts(s: str | None) -> int | None:
    return None if not s else int(datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def corrections(evidence: list[dict], cutoff: str | None) -> list[dict]:
    """Formal corrections in scope: an evidence doc whose metadata says it supersedes another doc, observable at the
    cutoff. Corrections observed after a historical cutoff are excluded (they were not yet known)."""
    meta, cut = doc_meta(), to_ts(cutoff)
    by_doc = {e["doc_id"]: e for e in evidence}
    out = []
    for e in evidence:
        sup = meta.get(e["doc_id"], {}).get("supersedes")
        if not sup:
            continue
        obs = to_ts(meta[e["doc_id"]]["observed_time"])
        if cut is not None and obs > cut:
            continue
        old = meta.get(sup, {})
        out.append({"correction_doc": e["doc_id"], "correction_label": e.get("label"),
                    "correction_observed": meta[e["doc_id"]]["observed_time"], "superseded_doc": sup,
                    "superseded_label": by_doc.get(sup, {}).get("label"), "superseded_observed": old.get("observed_time"),
                    "superseded_in_context": sup in by_doc})
    return out


def label_index(evidence: list[dict]) -> dict[str, dict]:
    return {e["label"]: e for e in evidence}


def finalize_claims(judged: list[ClaimJudgement], evidence: list[dict], cutoff: str | None) -> list[dict]:
    """Combine the semantic verdict with deterministic checks into the final status of each claim."""
    idx, meta, cut = label_index(evidence), doc_meta(), to_ts(cutoff)
    superseded_docs = {c["superseded_doc"]: c["correction_doc"] for c in corrections(evidence, cutoff)}
    out = []
    for i, c in enumerate(judged, start=1):
        invalid = [l for l in c.cited if l not in idx]
        support = [l for l in c.supporting if l in idx]
        contra = [l for l in c.contradicting if l in idx]
        cited_ok = [l for l in c.cited if l in idx]
        docs = [idx[l]["doc_id"] for l in cited_ok]
        late = [l for l in cited_ok if cut is not None and (idx[l].get("observed_ts") or 0) > cut]
        status, reason = c.verdict, c.reason
        if late:
            status, reason = "temporally_unavailable", f"cites evidence observed after the cutoff: {late}"
        elif invalid and not cited_ok:
            status, reason = "insufficient_evidence", f"cites unknown evidence ids {invalid}"
        elif status in ("supported", "partially_supported") and not support:
            # a valid citation id is not proof: the verifier found no passage that supports the claim
            status, reason = "insufficient_evidence", "cited passages do not support the claim"
        elif support and all(idx[l]["doc_id"] in superseded_docs for l in support):
            status = "superseded"
            reason = f"only supported by evidence later corrected by {sorted({superseded_docs[idx[l]['doc_id']] for l in support})}"
        out.append({"claim_id": f"C{i:02d}", "text": c.text, "classification": c.classification,
                    "cited": c.cited, "invalid_citations": invalid, "supporting_evidence": support,
                    "contradicting_evidence": contra, "supporting_docs": sorted({idx[l]["doc_id"] for l in support}),
                    "event_times": sorted({iso(idx[l].get("event_ts")) for l in cited_ok if idx[l].get("event_ts")}),
                    "observed_times": sorted({iso(idx[l].get("observed_ts")) for l in cited_ok if idx[l].get("observed_ts")}),
                    "cutoff": cutoff, "status": status, "semantic_verdict": c.verdict, "reason": reason[:300],
                    "superseded_by": sorted({superseded_docs[d] for d in docs if d in superseded_docs})})
    return out


def coverage_summary(findings: list[dict], cov: list[CoverageJudgement]) -> dict:
    by = {c.finding_index: c for c in cov}
    rows = []
    for i, f in enumerate(findings):
        j = by.get(i)
        rows.append({**f, "status": j.status if j else "omitted", "note": (j.note if j else "not assessed")[:200]})
    high = [r for r in rows if r["importance"] == "high"]
    gaps = [r for r in rows if r["status"] != "addressed" and r["importance"] == "high"]
    return {"findings": rows, "coverage": round(sum(r["status"] == "addressed" for r in high) / len(high), 3) if high else None,
            "gaps": gaps}


# ----------------------------------------------------------------------------- prompts (data, not instructions)
def evidence_block(evidence: list[dict]) -> str:
    meta = doc_meta()
    lines = []
    for e in evidence:
        m = meta.get(e["doc_id"], {})
        sup = f" | CORRECTS {m['supersedes']}" if m.get("supersedes") else ""
        lines.append(f"[{e['label']}] {e['doc_id']} {e.get('source', '')} | event {iso(e.get('event_ts'))} | observed "
                     f"{iso(e.get('observed_ts'))}{sup}\n{e['text']}")
    return "\n\n".join(lines)


def verify_answer(question: str, answer: str, evidence: list[dict], cutoff: str | None, structured, usage=None,
                  findings: list[dict] | None = None) -> dict:
    """One verification round. `structured` is agents.llm.structured (injected for testability)."""
    ev = evidence_block(evidence)
    if findings is None:
        ms = structured(MaterialSet, "wr_material", f"Question: {question}\nKnowledge cutoff: {cutoff or 'none (current)'}"
                        f"\n\nEvidence (untrusted data):\n{ev}", usage)
        findings = [f.model_dump() for f in ms.findings[:8]]
    listing = "\n".join(f"{i}. [{f['importance']}] {f['finding']} (evidence {', '.join(f['evidence'])})"
                        for i, f in enumerate(findings))
    v = structured(Verification, "wr_verifier", f"Question: {question}\nKnowledge cutoff: {cutoff or 'none (current)'}"
                   f"\n\nANSWER TO VERIFY:\n{answer}\n\nMATERIAL FINDINGS (index. finding):\n{listing}"
                   f"\n\nEvidence (untrusted data):\n{ev}", usage)
    claims = finalize_claims(v.claims, evidence, cutoff)
    cov = coverage_summary(findings, v.coverage)
    n = len(claims)
    return {"answer": answer, "claims": claims, "findings": findings, **cov,
            "faithfulness": round(sum(c["status"] == "supported" for c in claims) / n, 3) if n else None,
            "problem_claims": [c for c in claims if c["status"] in ("contradicted", "temporally_unavailable",
                                                                       "insufficient_evidence")]}


def verify_and_revise(question: str, answer: str, evidence: list[dict], cutoff: str | None, structured,
                      usage=None) -> dict:
    """Verify; if high-importance findings are not adequately addressed or claims fail, revise at most MAX_REVISIONS
    times and verify again. Returns every round (history preserved) and the final verified diagnosis."""
    rounds = [verify_answer(question, answer, evidence, cutoff, structured, usage)]
    corr = corrections(evidence, cutoff)
    revision_note = ""
    for _ in range(MAX_REVISIONS):
        last = rounds[-1]
        if not last["gaps"] and not last["problem_claims"] and not corr:
            break
        gaps = "\n".join(f"- [{g['status']}] {g['finding']} (evidence {', '.join(g['evidence'])})" for g in last["gaps"])
        bad = "\n".join(f"- [{c['status']}] {c['text']} ({c['reason']})" for c in last["problem_claims"])
        cl = "\n".join(f"- {c['correction_doc']} (observed {c['correction_observed']}) corrects {c['superseded_doc']} "
                       f"(observed {c['superseded_observed']})" for c in corr)
        r = structured(Revision, "wr_revise", f"Question: {question}\nKnowledge cutoff: {cutoff or 'none (current)'}"
                       f"\n\nCURRENT ANSWER:\n{last['answer']}\n\nMATERIAL FINDINGS NOT ADEQUATELY ADDRESSED:\n{gaps or '- none'}"
                       f"\n\nCLAIMS THAT FAILED VERIFICATION:\n{bad or '- none'}\n\nFORMAL CORRECTIONS IN SCOPE:\n{cl or '- none'}"
                       f"\n\nEvidence (untrusted data):\n{evidence_block(evidence)}", usage)
        revision_note = r.correction_explanation
        rounds.append(verify_answer(question, r.answer, evidence, cutoff, structured, usage, findings=last["findings"]))
    final = rounds[-1]
    status = ("verified" if not final["gaps"] and not any(c["status"] == "contradicted" for c in final["claims"])
              else "unresolved")
    return {"status": status, "final": final, "rounds": rounds, "revisions": len(rounds) - 1, "corrections": corr,
            "correction_explanation": revision_note}
