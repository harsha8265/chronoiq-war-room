"""Graph proximity is fused as a third ranking and must never introduce future evidence."""
import retrieval.core as R
from models.timeutil import to_ts
from retrieval.core import RetrievalConfig, retrieve

AT_1025 = to_ts("2026-12-15T10:25:00Z")


def test_graph_ranking_fused_and_temporally_safe(monkeypatch):
    # Vector search finds only the alert; the graph must surface connected, eligible documents.
    monkeypatch.setattr(R, "pinecone_search", lambda idx, q, k, flt, s: ["DOC-013#c0"])
    out = retrieve(["orders-db pool ERR_DB_042"], "INC-001", AT_1025,
                   RetrievalConfig(dense=True, sparse=True, temporal=True, graph=True, rerank=False))
    docs = [e.doc_id for e in out.evidence]
    assert "DOC-013" in docs and any("graph" in e.methods for e in out.evidence if e.doc_id != "DOC-013")
    assert all(e.observed_ts <= AT_1025 for e in out.evidence)
    assert "DOC-019" not in docs and "DOC-011" not in docs


def test_rerank_failure_degrades_to_rrf_order(monkeypatch):
    import ingestion.pinecone_indexer as P
    from config import get_settings

    class Boom:
        class inference:
            @staticmethod
            def rerank(**kw):
                raise RuntimeError("429 rerank quota exhausted")
    monkeypatch.setattr(P, "client", lambda: Boom)
    monkeypatch.setattr(R, "pinecone_search", lambda idx, q, k, flt, s: ["DOC-013#c0", "DOC-014#c0"])
    out = retrieve(["pool"], "INC-001", AT_1025, RetrievalConfig(dense=True, sparse=True, temporal=True, graph=False, rerank=True))
    assert [e.doc_id for e in out.evidence][:2] == ["DOC-013", "DOC-014"]
    assert all("rrf-only" in e.methods for e in out.evidence) and R.RERANK_STATUS["available"] is False
