"""Speculative finding promotion contract tests.

The promotion channel must never manufacture verified conclusions: relevance is
capped below the 0.68 strong-evidence gate and every promoted finding requires
human review.
"""

from __future__ import annotations

from riskagent.analysis_runs import (
    _speculative_findings_from_retrieval,
    _verify_findings,
)


def _events_with_chunks(*texts: str) -> list[dict]:
    return [
        {
            "event_type": "retrieval_query_completed",
            "payload": {
                "chunks": [
                    {
                        "chunk_id": f"chunk_{index}",
                        "document_id": "doc_1",
                        "page_number": index + 10,
                        "section_path": "风险因素",
                        "text": text,
                        "bbox": [1.0, 2.0, 3.0, 4.0],
                        "retrieval_score": 0.9,
                    }
                    for index, text in enumerate(texts)
                ]
            },
        }
    ]


def test_promotes_keyword_matched_candidate_to_weakly_supported_speculative_finding():
    events = _events_with_chunks("投资者可要求公司赎回股份并对赌估值调整。")

    result = _speculative_findings_from_retrieval(events, bound_block_ids=set(), budget=3)

    assert result is not None
    findings, evidence = result
    assert findings[0].requires_human_review is True
    assert findings[0].evaluation_result == "speculative_retrieval_match"
    # Relevance is capped below the 0.68 strong gate → can never be "supported".
    assert all(0.55 <= item.relevance_score <= 0.67 for item in evidence)
    verification = _verify_findings(findings, evidence)
    assert verification[0].status == "weakly_supported"


def test_skips_already_bound_blocks_and_respects_budget():
    events = _events_with_chunks("赎回条款", "关联交易披露", "前五大客户集中")

    result = _speculative_findings_from_retrieval(
        events, bound_block_ids={"chunk_0"}, budget=2
    )

    findings, _ = result
    assert [item.finding_id for item in findings] == ["finding_s001", "finding_s002"]


def test_returns_none_without_keyword_match_or_budget():
    plain = _events_with_chunks("公司业务持续增长。")
    assert _speculative_findings_from_retrieval(plain, bound_block_ids=set(), budget=3) is None

    matched = _events_with_chunks("赎回条款")
    assert (
        _speculative_findings_from_retrieval(matched, bound_block_ids=set(), budget=0)
        is None
    )


def test_supplemental_evidence_accepts_speculative_rule_ids(tmp_path):
    """Speculative findings use synthetic SPEC-* rule ids that are not in the catalog.

    Evidence supplement and hybrid search must keep retrieving with the finding
    text instead of raising KeyError and aborting the live debate stage.
    """

    from pathlib import Path
    from types import SimpleNamespace

    from riskagent.analysis_runs import (
        AnalysisRun,
        AnalysisRunCreate,
        AnalysisRunRepository,
        RiskFinding,
    )
    from riskagent.retrieval import ChunkSearchResult
    from riskagent.risk_rules import RiskRuleRepository

    class _Docs:
        def get(self, document_id: str) -> SimpleNamespace:
            return SimpleNamespace(document_id=document_id, page_count=1, filename="x.pdf")

    def retrieve(*, query: str, document_id: str, **_kwargs):
        return [
            ChunkSearchResult(
                chunk_id="chunk_spec_001",
                document_id=document_id,
                doc_key="test",
                chunk_type="text",
                text=f"前五大客户合计占比披露。查询：{query}",
                page_idx=8,
                source_file="test.pdf",
                source_item_indices=[0],
                bbox_refs=[{"page_idx": 8, "bbox": [1, 2, 3, 4], "source_item_index": 0}],
                merged_bboxes=[{"page_idx": 8, "bbox": [1, 2, 3, 4]}],
                image_path=None,
                mineru_img_path=None,
                table_html=None,
                metadata={"section_path": "风险因素"},
                score=0.81,
            )
        ]

    repo = AnalysisRunRepository(
        path=tmp_path / "runs.yaml",
        rule_repository=RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml"),
        document_repository=_Docs(),
        use_database=False,
        chunk_retriever=retrieve,
        industry_profiler=lambda **_kwargs: None,
        hypothesis_generator=lambda **_kwargs: [],
    )
    finding = RiskFinding(
        finding_id="finding_s001",
        agent_name="evidence_extractor",
        skill_id="evidence_audit_skill",
        rule_set_id="retrieval-candidates",
        rule_version="1.0",
        rule_id="SPEC-客户/供应商集中度",
        dimension_code="retrieval_candidate",
        rule_type="qualitative_disclosure",
        category="客户/供应商集中度",
        title="待核实客户/供应商集中度信号（检索命中）",
        severity="medium",
        confidence=0.5,
        trigger_condition="客户集中",
        evaluation_result="speculative_retrieval_match",
        reasoning_summary="招股书原文命中客户/供应商集中度关键词。",
        matched_terms=["客户集中"],
        requires_human_review=True,
    )
    run = AnalysisRun(
        run_id="run_spec_supplement",
        company_name="天岳先进",
        status="expert_debate",
        current_stage="expert_debate",
        created_at="2026-11-24T00:00:00+00:00",
        rule_snapshot={},
        input_summary={},
        findings=[finding],
        input_payload=AnalysisRunCreate(
            company_name="天岳先进",
            document_id="doc_spec",
            confirm_defaults=True,
        ),
    )

    evidence = repo._retrieve_supplemental_evidence(
        run,
        finding_id="finding_s001",
        query="客户集中度 前五大客户",
    )
    assert evidence, "synthetic SPEC rule ids must still retrieve supplemental chunks"
    assert evidence[0].finding_id == "finding_s001"
    assert evidence[0].document_block_id == "chunk_spec_001"

    repo._save_run(run)
    hybrid = repo._hybrid_search(run.run_id, finding)
    assert hybrid
    assert hybrid[0]["block_id"] == "chunk_spec_001"
