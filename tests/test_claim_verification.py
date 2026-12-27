"""Atomic claim verification, material-fact coverage, temporal corrections and correction-driven replanning.
Deterministic rules are tested directly; model roles are replaced by scripted fakes (no network)."""
import pytest

import incident_commander.war_room as WR
from incident_commander import tools as T
from incident_commander.simulator import get_simulator
from tests.test_war_room_workflow import CASCADE, OBJ, FakeLLM, wr  # noqa: F401  (fixture)
from verification import diagnosis as DX
from verification.diagnosis import ClaimJudgement as CJ, CoverageJudgement as CV

T0930 = DX.to_ts("2026-12-15T09:30:00Z")


def ev(label, doc, observed, text="t"):
    return {"label": label, "doc_id": doc, "source": f"src {doc}", "text": text, "event_ts": T0930,
            "observed_ts": DX.to_ts(observed)}


GATEWAY = ev("E01", "DOC-016", "2026-12-15T10:25:00Z", "PayFlow gateway is down again")
CORRECTION = ev("E02", "DOC-023", "2026-12-15T11:30:00Z", "Correction: PayFlow was NOT down; retries waited on our DB")
POOL = ev("E03", "DOC-020", "2026-12-15T10:40:00Z", "CFG-9931 dropped db.pool.max_size from 100 to 20")


def claim(text="x", cited=("E01",), verdict="supported", supporting=("E01",), contradicting=()):
    return CJ(text=text, classification="human_statement", cited=list(cited), verdict=verdict,
              supporting=list(supporting), contradicting=list(contradicting))


# ----------------------------------------------------------------------------- deterministic claim rules
def test_valid_citation_is_not_proof_of_support():
    out = DX.finalize_claims([claim(verdict="supported", supporting=())], [GATEWAY], None)
    assert out[0]["status"] == "insufficient_evidence" and "do not support" in out[0]["reason"]


def test_unknown_citation_ids_are_rejected():
    out = DX.finalize_claims([claim(cited=("E99",), supporting=("E99",))], [GATEWAY], None)
    assert out[0]["status"] == "insufficient_evidence" and out[0]["invalid_citations"] == ["E99"]


def test_evidence_after_cutoff_makes_claim_temporally_unavailable():
    out = DX.finalize_claims([claim(cited=("E02",), supporting=("E02",))], [GATEWAY, CORRECTION], "2026-12-15T11:00:00Z")
    assert out[0]["status"] == "temporally_unavailable"


def test_claim_resting_only_on_corrected_evidence_is_superseded_after_the_correction():
    after = DX.finalize_claims([claim()], [GATEWAY, CORRECTION], "2026-12-15T11:45:00Z")
    assert after[0]["status"] == "superseded" and after[0]["superseded_by"] == ["DOC-023"]
    assert after[0]["observed_times"] == ["2026-12-15T10:25:00Z"] and after[0]["cutoff"] == "2026-12-15T11:45:00Z"


def test_historical_cutoff_before_correction_keeps_contemporaneous_belief():
    before = DX.finalize_claims([claim()], [GATEWAY], "2026-12-15T11:00:00Z")
    assert before[0]["status"] == "supported" and before[0]["superseded_by"] == []
    assert DX.corrections([GATEWAY], "2026-12-15T11:00:00Z") == []


def test_corrections_excluded_when_not_yet_observable():
    assert DX.corrections([GATEWAY, CORRECTION], "2026-12-15T11:00:00Z") == []
    c = DX.corrections([GATEWAY, CORRECTION], "2026-12-15T11:45:00Z")
    assert c[0]["correction_doc"] == "DOC-023" and c[0]["superseded_doc"] == "DOC-016" and c[0]["superseded_in_context"]


# ----------------------------------------------------------------------------- coverage, revision, independence
class Scripted:
    """Scripted model roles; records every prompt."""

    def __init__(self, rounds):
        self.rounds, self.prompts, self.n = rounds, [], 0

    def __call__(self, schema, role, user, usage=None, fast=False):
        self.prompts.append((role, user))
        if role == "wr_material":
            return DX.MaterialSet(findings=[DX.MaterialFinding(finding="v2.4.1 retries held DB connections", evidence=["E03"])])
        if role == "wr_verifier":
            c, _ = self.rounds[min(self.n, len(self.rounds) - 1)]
            self.n += 1
            return DX.Verification(claims=c)
        if role in DX.COVERAGE_JUDGES:
            _, cov = self.rounds[min(self.n - 1, len(self.rounds) - 1)]
            return DX.CoverageSet(coverage=[CV(finding_index=0, status=cov)])
        if role == "wr_revise":
            return DX.Revision(answer="revised answer", correction_explanation="before ... after ...")
        raise AssertionError(role)


def test_faithful_but_incomplete_answer_is_not_verified():
    fake = Scripted([([claim(cited=("E03",), supporting=("E03",))], "mentioned_without_significance")])
    v = DX.verify_and_revise("q", "answer", [POOL], None, fake)
    assert v["rounds"][0]["faithfulness"] == 1.0 and v["rounds"][0]["coverage"] == 0.0     # faithful, not complete
    assert v["status"] == "unresolved" and v["revisions"] == DX.MAX_REVISIONS               # bounded


def test_revision_that_addresses_the_gap_is_verified():
    fake = Scripted([([claim(cited=("E03",), supporting=("E03",))], "omitted"),
                     ([claim(cited=("E03",), supporting=("E03",))], "addressed")])
    v = DX.verify_and_revise("q", "answer", [POOL], None, fake)
    assert v["status"] == "verified" and v["final"]["answer"] == "revised answer" and v["revisions"] == 1
    assert v["rounds"][0]["answer"] == "answer"                                             # history preserved


def test_material_analyst_never_sees_the_answer_or_benchmark_key():
    from evaluation.feedback_benchmark import T5_EXPECTED, V241_RUBRIC
    fake = Scripted([([], "addressed")])
    DX.verify_and_revise("q", "THE-ANSWER-TEXT", [POOL], None, fake)
    material = [u for r, u in fake.prompts if r == "wr_material"]
    assert material and all("THE-ANSWER-TEXT" not in u for u in material)
    assert all(x not in u for _, u in fake.prompts for x in T5_EXPECTED + V241_RUBRIC)


# ----------------------------------------------------------------------------- War Room integration
def staged_evidence(sim, ctx, question):
    now = sim.state(ctx.incident_key)["now"]
    items = [{**GATEWAY, "methods": ["dense"]}, {**POOL, "label": "E03", "methods": ["dense"]}]
    if now >= "2026-12-15T11:30:00Z":
        items.append({**CORRECTION, "methods": ["dense"]})
    items = [i for i in items if i["observed_ts"] <= DX.to_ts(now)]
    data = {"observation_cutoff": now, "evidence_count": len(items), "evidence": items, "answer": f"answer at {now}",
            "abstain": False, "hypotheses": [{"id": "H1", "statement": "db pool reduction", "status": "Strongly supported",
                                               "supporting": ["E03"], "contradicting": []}],
            "leading_hypothesis_id": "H1", "citations_valid": True}
    return data, [i["source"] for i in items]


PAY_RESTART = dict(name="Restart payment (gateway theory)", runbook_id="RB-005", action_type="restart_service",
                   target_service="payment-service", supporting_evidence=["E01"])


class DiagLLM(FakeLLM):
    def __init__(self, coverage="addressed"):
        super().__init__(strategies=[{**CASCADE[0], "supporting_evidence": ["E03"]}, PAY_RESTART])
        self.coverage = coverage

    def __call__(self, schema, role, user, usage=None, fast=False):
        if role == "wr_material":
            self.calls.append(role)
            return DX.MaterialSet(findings=[DX.MaterialFinding(finding="pool reduced to 20", evidence=["E03"])])
        if role == "wr_verifier":
            self.calls.append(role)
            return DX.Verification(claims=[claim("PayFlow gateway down"),
                                           claim("pool cut to 20", cited=("E03",), supporting=("E03",))])
        if role in DX.COVERAGE_JUDGES:
            self.calls.append(role)
            return DX.CoverageSet(coverage=[CV(finding_index=0, status=self.coverage)])
        if role == "wr_revise":
            self.calls.append(role)
            return DX.Revision(answer="revised", correction_explanation="before: gateway; after: own DB connections")
        return super().__call__(schema, role, user, usage, fast)


@pytest.fixture
def wrd(wr, monkeypatch):
    monkeypatch.setattr(T, "_evidence", staged_evidence)
    llm = DiagLLM()
    monkeypatch.setattr(WR, "structured", llm)
    return llm


def kinds(tid):
    return [e["kind"] for e in get_simulator().audit_log(tid)]


def test_diagnosis_is_verified_before_strategy_generation(wrd):
    s = WR.start("checkout-pool", OBJ)
    k = kinds(s["thread_id"])
    assert k.index("diagnosis_verification") < k.index("strategies")
    assert s["diagnosis"]["status"] == "verified" and s["diagnosis"]["claims"][0]["claim_id"] == "C01"


def test_unresolved_material_facts_restrict_the_recommendation(wr, monkeypatch):
    monkeypatch.setattr(T, "_evidence", staged_evidence)
    monkeypatch.setattr(WR, "structured", DiagLLM(coverage="omitted"))
    s = WR.start("checkout-pool", OBJ)
    assert s["diagnosis"]["status"] == "unresolved" and s["awaiting_approval"]
    assert s["comparison"]["recommended"] is None and "diagnosis unresolved" in s["comparison"]["restricted"]
    with pytest.raises(ValueError, match="choose a strategy explicitly"):
        WR.resume(s["thread_id"], "approve")
    assert get_simulator().receipts() == []


def test_correction_driven_replanning(wrd):
    s = WR.start("checkout-pool-early", OBJ)                         # knowledge cutoff 10:28: gateway theory is current
    assert s["now"] == "2026-12-15T10:28:00Z" and all(x["eligible"] for x in s["strategies"])
    pay = next(x for x in s["strategies"] if x["target_services"] == ["payment-service"])
    assert pay["depends_on_claims"] == ["C01"]
    old_version = s["diagnosis"]["version"]
    get_simulator().advance_knowledge(s["incident_key"], "2026-12-15T11:45:00Z")   # the 11:30 correction is now known
    s = WR.resume(s["thread_id"], "approve", "S1.1")
    assert get_simulator().receipts() == [] and s["awaiting_approval"]            # stale approval never executed
    ra = s["reassessments"][-1]
    assert ra["knowledge_change"] == {"from": "2026-12-15T10:28:00Z", "to": "2026-12-15T11:45:00Z"}
    assert ("DOC-023", "DOC-016") in [tuple(x) for x in ra["corrections_in_scope"]]
    assert {"claim_id": "C01", "now": "superseded"}.items() <= next(a for a in ra["affected_claims"] if a["claim_id"] == "C01").items()
    assert [d["strategy_id"] for d in ra["strategies_on_superseded_claims"]] == [pay["strategy_id"]]
    assert s["diagnosis_history"][-1]["version"] == old_version                     # provenance preserved
    assert s["diagnosis"]["claims"][0]["status"] == "superseded" and s["plan_version"] == 2
    pay2 = next(x for x in s["strategies"] if x["target_services"] == ["payment-service"])
    assert not pay2["eligible"] and any("superseded" in v for v in pay2["violations"])
    s = WR.resume(s["thread_id"], "approve", "S2.1")
    assert s["status"] == "resolved" and len(get_simulator().receipts()) == 1


# ----------------------------------------------------------------------------- completeness reliability
F_MECH = {"finding": "v2.4.1 retries held connections", "evidence": ["E01"], "importance": "high",
          "specifics": ["hold time rose from 40ms to 2.1s", "retries held orders-db connections"]}


def test_stricter_judge_verdict_wins():
    rows = DX.combine_coverage([F_MECH], {"wr_coverage": [CV(finding_index=0, status="addressed")],
                                          "wr_coverage_b": [CV(finding_index=0, status="mentioned_without_significance")]},
                               "hold time rose from 40 ms to 2.1 s because retries held orders-db connections")
    assert rows[0]["status"] == "mentioned_without_significance"
    assert rows[0]["votes"] == {"wr_coverage": "addressed", "wr_coverage_b": "mentioned_without_significance"}


def test_specifics_gate_downgrades_a_vague_addressed_verdict():
    both = {"wr_coverage": [CV(finding_index=0, status="addressed")], "wr_coverage_b": [CV(finding_index=0, status="addressed")]}
    vague = DX.combine_coverage([F_MECH], both, "v2.4.1 was a contributing factor [E01]")
    assert vague[0]["status"] == "mentioned_without_significance" and len(vague[0]["missing_specifics"]) == 2
    full = DX.combine_coverage([F_MECH], both, "Median hold time rose from 40 ms to 2.1 s: v2.4.1 retries held orders-db "
                                               "connections while waiting [E01]")
    assert full[0]["status"] == "addressed" and full[0]["missing_specifics"] == []


def test_specific_matching_is_number_and_negation_aware():
    assert DX.specific_present("PayFlow was not down", "She said PayFlow was NOT down.")
    assert not DX.specific_present("PayFlow was not down", "She said PayFlow was down.")
    assert DX.specific_present("hold time rose to 2.1s", "the hold time rose to 2.1 s")
    assert not DX.specific_present("hold time rose to 2.1s", "the hold time rose")


def test_one_failed_coverage_judge_is_tolerated_and_none_is_not():
    class OneJudge(Scripted):
        def __call__(self, schema, role, user, usage=None, fast=False):
            if role == "wr_coverage_b":
                raise RuntimeError("judge down")
            return super().__call__(schema, role, user, usage, fast)
    r = DX.verify_answer("q", "answer", [POOL], None, OneJudge([([], "omitted")]))
    assert r["findings"][0]["votes"] == {"wr_coverage": "omitted", "wr_coverage_b": None}

    class NoJudge(Scripted):
        def __call__(self, schema, role, user, usage=None, fast=False):
            if role in DX.COVERAGE_JUDGES:
                raise RuntimeError("judge down")
            return super().__call__(schema, role, user, usage, fast)
    with pytest.raises(RuntimeError, match="no coverage judge"):
        DX.verify_answer("q", "answer", [POOL], None, NoJudge([([], "omitted")]))


def test_gate_only_gaps_trigger_revision_but_do_not_block():
    class Gated(Scripted):
        def __call__(self, schema, role, user, usage=None, fast=False):
            if role == "wr_material":
                return DX.MaterialSet(findings=[DX.MaterialFinding(finding="m", evidence=["E03"], specifics=["hold time 2.1s"])])
            return super().__call__(schema, role, user, usage, fast)
    fake = Gated([([claim(cited=("E03",), supporting=("E03",))], "addressed")])   # judges say addressed; text lacks 2.1s
    v = DX.verify_and_revise("q", "a vague answer", [POOL], None, fake)
    assert v["rounds"][0]["gaps"] and not v["rounds"][0]["blocking_gaps"]           # strict gap, not blocking
    assert v["revisions"] == 1                                                        # ...but it did trigger a revision
    assert v["status"] == "verified"                                                  # and it does not restrict remediation


def test_materiality_rule_for_contradicted_claims():
    def run(material):
        bad = CJ(text="the only deploy was v2.4.1", classification="inference", cited=["E03"], verdict="contradicted",
                 supporting=[], contradicting=["E03"], material=material)
        return DX.verify_and_revise("q", "answer", [POOL], None, Scripted([([bad], "addressed")]))
    immaterial, material = run(False), run(True)
    assert immaterial["revisions"] == 1                                   # still revised...
    assert immaterial["status"] == "verified" and immaterial["advisory_contradictions"] and not immaterial["blocking_claims"]
    assert material["status"] == "unresolved" and material["blocking_claims"]          # ...but only material ones block


def test_unknown_materiality_defaults_to_blocking():
    c = CJ(text="x", classification="inference", cited=["E03"], verdict="contradicted", contradicting=["E03"])
    assert c.material is True
