from pathlib import Path

import pytest

from riskagent.analysis_runs import AnalysisRunCreate
from riskagent.documents import DocumentAsset
from riskagent.risk_rules import RiskRuleRepository


@pytest.mark.parametrize(
    ("state", "chunks", "pdf_status", "index_status"),
    [
        ("ready", 32, "completed", "completed"),
        ("processing", 8, "parsing", "indexing"),
        ("failed", 8, "failed", "failed"),
    ],
)
def test_progress_uses_document_state(
    tmp_path, analysis_repo_factory, monkeypatch, state, chunks, pdf_status, index_status
):
    repo = analysis_repo_factory(
        path=tmp_path / "runs.yaml",
        rule_repository=RiskRuleRepository(Path(__file__).parents[1] / "configs/risk_rules.yaml"),
    )
    run = repo.create_draft(AnalysisRunCreate(company_name="Excerpt", document_id="doc_excerpt"))
    run.status = "completed"
    run.document_blocks = []
    asset = DocumentAsset(
        document_id="doc_excerpt", filename="excerpt.pdf", content_type="application/pdf",
        file_sha256="fixture", storage_uri="file:///fixture.pdf", file_size_bytes=1,
        page_count=26, text_chars=100, block_count=32, indexed_chunk_count=chunks,
        processing_status=state, created_at="2026-11-25",
    )
    monkeypatch.setattr(repo, "get", lambda _: run)
    monkeypatch.setattr(repo.document_repository, "get", lambda _: asset)

    progress = repo.progress(run.run_id)
    assert progress.pdf.status == pdf_status
    assert progress.pdf.total_pages == 26
    assert progress.pdf.parsed_pages == (26 if state == "ready" else 0)
    assert progress.index.status == index_status
    assert progress.index.indexed_blocks == chunks
    assert progress.index.total_blocks == 32


def test_get_risk_score_reads_snapshot_without_rescoring(tmp_path, analysis_repo_factory, monkeypatch):
    from fastapi.testclient import TestClient

    from riskagent.api import analysis
    from riskagent.api.main import create_app
    from riskagent.models import RiskScoreSnapshotRow

    repo = analysis_repo_factory(
        path=tmp_path / "runs.yaml",
        rule_repository=RiskRuleRepository(Path(__file__).parents[1] / "configs/risk_rules.yaml"),
    )
    run = repo.create_draft(AnalysisRunCreate(company_name="Excerpt", document_id="doc_excerpt"))
    run.status = "completed"
    with repo.session_factory() as session:
        session.add(RiskScoreSnapshotRow(
            score_id="frozen", run_id=run.run_id, wind_code="02631",
            scorecard_version="ipo-risk-v2-hidden-first", total_score=47.53, risk_level="medium",
            breakdown={"D1": 0, "D2": 30, "D3": 17.53, "EXT": 0},
            limitations=["D1 没有可计分因子"], analysis_as_of_date="",
            input_hash="input", evidence_hash="evidence", created_at="2026-11-25",
        ))
        session.commit()
    monkeypatch.setattr(repo, "get", lambda _: run)
    monkeypatch.setattr(analysis, "_repo", lambda: repo)

    response = TestClient(create_app()).get(f"/analysis-runs/{run.run_id}/risk-score")
    assert response.status_code == 200
    assert response.json()["score"] == 47.53
    assert response.json()["breakdown"] == {"D1": 0, "D2": 30, "D3": 17.53, "EXT": 0}
    with repo.session_factory() as session:
        assert session.query(RiskScoreSnapshotRow).count() == 1


def test_registered_document_keeps_failure_with_existing_chunks(tmp_path):
    from types import SimpleNamespace

    from riskagent.documents import _asset_from_registered_row

    row = SimpleNamespace(
        raw_pdf_path=str(tmp_path / "unused.pdf"), document_id="doc_excerpt",
        original_filename="excerpt.pdf", content_type="application/pdf", file_sha256="fixture",
        file_size_bytes=1, status="failed", processing_error_code="fixture_error",
        processing_error_message="Fixture parse failure", processing_attempts=1,
        source_url=None, created_at="2026-11-25",
    )

    asset = _asset_from_registered_row(row, block_count=8)
    assert asset.processing_status == "failed"
    assert asset.indexed_chunk_count == 8


def test_evidence_note_counts_weak_support_and_review_without_double_counting():
    from types import SimpleNamespace

    from riskagent.reporting.flexible import report_evidence_note

    run = SimpleNamespace(
        findings=[
            *[SimpleNamespace(verification_status="supported", requires_human_review=False)] * 9,
            *[SimpleNamespace(verification_status="weakly_supported", requires_human_review=True)] * 5,
        ],
        events=[{"event_type": "report_synthesis_fallback"}],
    )
    note = report_evidence_note(run)

    assert "风险判断共 14 条" in note
    assert "supported（支持）9 条" in note
    assert "weakly_supported（弱支持）5 条" in note
    assert "待人工复核 5 条" in note
    assert "独立核实" in note
    assert "确定性合成" in note


def test_speculative_search_keeps_strongest_duplicate_before_limit():
    from riskagent.analysis_runs import _dedupe_rank_candidates

    candidates = [
        {"block_id": "same", "page_number": 8, "retrieval_score": 0.2},
        {"block_id": "other", "page_number": 8, "retrieval_score": 0.5},
        {"block_id": "same", "page_number": 8, "retrieval_score": 0.8},
    ]
    assert _dedupe_rank_candidates(candidates, limit=1)[0]["retrieval_score"] == 0.8
