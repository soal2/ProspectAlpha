import json
from pathlib import Path
import time

import pytest
from fastapi.testclient import TestClient

from riskagent.agents import debate as debate_module
from riskagent.agents.exceptions import DebateLLMError
from riskagent.analysis_runs import AnalysisRunCreate, RiskFinding, RunEvidence, _screening_analysis
from riskagent.api.main import create_app
from riskagent.risk_rules import RiskRuleRepository


def test_screening_analysis_keeps_unresolved_audit_context():
    rendered = _screening_analysis(
        {
            "rules_read": 30,
            "screening_observations": [
                {
                    "title": "关联交易金额重大",
                    "evaluation_result": "insufficient_evidence",
                    "reasoning_summary": "第 576 页披露关联方交易，但仍缺少占总收入比例。",
                }
            ],
        }
    )

    assert "已核查 30 条规则" in rendered
    assert "第 576 页" in rendered
    assert "待补充组合证据" in rendered
    assert "不构成风险判断" in rendered


def test_analysis_run_uses_rule_snapshot_and_evidence(tmp_path, analysis_repo_factory):
    rule_repo = RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml")
    repo = analysis_repo_factory(
        rule_repository=rule_repo,
        path=tmp_path / "runs.yaml",
    )

    run = repo.create_and_run(
        AnalysisRunCreate(
            company_name="测试 IPO",
            document_id="doc_test",
            document_text="公司存在关联交易、赎回安排，经营活动现金流持续为负。",
            structured_data={"经营活动现金流": "连续两期为负"},
        )
    )

    assert run.status == "completed"
    assert run.rule_snapshot["totals"]["rule_count"] == rule_repo.load().totals["rule_count"]
    assert run.findings
    rule_findings = [finding for finding in run.findings if finding.origin == "rule"]
    assert rule_findings
    assert all(finding.rule_id and finding.rule_id.startswith("HKIPO-") for finding in rule_findings)
    evidence_ids = {item.evidence_id for item in run.evidence}
    admitted_ids = {
        item.finding_id
        for item in run.verification_results
        if item.status in {"supported", "weakly_supported"}
    }
    assert all(
        set(finding.evidence_ids) <= evidence_ids
        for finding in run.findings
        if finding.finding_id in admitted_ids
    )


def test_analysis_api_creates_ready_run_then_start_completes(
    tmp_path, monkeypatch, analysis_repo_factory
):
    monkeypatch.setenv("ANALYSIS_API_EXECUTION_MODE", "inline")
    monkeypatch.setenv("ANALYSIS_RUNS_PATH", str(tmp_path / "runs.yaml"))
    monkeypatch.setenv("RISK_RULES_PATH", str(Path(__file__).parents[1] / "configs" / "risk_rules.yaml"))
    monkeypatch.setenv("USE_DATABASE", "0")
    repo = analysis_repo_factory(
        rule_repository=RiskRuleRepository(
            Path(__file__).parents[1] / "configs" / "risk_rules.yaml"
        ),
        path=tmp_path / "runs.yaml",
        evidence_library_path=tmp_path / "evidence.yaml",
    )
    monkeypatch.setattr("riskagent.api.analysis._repo", lambda: repo)
    client = TestClient(create_app())

    response = client.post(
        "/analysis-runs",
        json={
            "company_name": "测试 IPO",
            "document_id": "doc_test",
            "document_text": "招股书披露对赌和赎回安排，同时存在供应商集中度风险。",
            "structured_data": {"供应商集中度": "Top5 采购占比 80%"},
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["rule_snapshot"]["totals"]["rule_count"] == (
        RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml")
        .load()
        .totals["rule_count"]
    )
    assert payload["findings"] == []

    run_id = payload["run_id"]
    started = client.post(f"/analysis-runs/{run_id}/start").json()
    assert started["status"] == "awaiting_industry_confirmation"
    assert started["industry_profile"]["frozen"] is False
    confirmed = client.post(
        f"/analysis-runs/{run_id}/industry-profile/confirm",
        json={},
    ).json()
    assert confirmed["industry_profile"]["frozen"] is True
    for _ in range(200):
        current = client.get(f"/analysis-runs/{run_id}").json()
        if current["status"] == "completed":
            break
        time.sleep(0.1)
    else:
        raise AssertionError("analysis run did not complete")
    findings = client.get(f"/analysis-runs/{run_id}/findings").json()["findings"]
    assert findings
    evidence = client.get(f"/analysis-runs/{run_id}/evidence").json()
    report = client.get(f"/analysis-runs/{run_id}/report").json()
    summary, = client.get("/analysis-runs").json()
    assert summary["status"] == "completed"
    assert summary["evidence_count"] == len(evidence)
    assert summary["corroborated_count"] == 0  # One prospectus, several cited passages.
    assert summary["external_evidence_count"] == 0
    assert summary["report_risk_level"] == report["overall_risk_level"]


def test_analysis_options_returns_minimal_real_choices(monkeypatch):
    monkeypatch.setenv("USE_DATABASE", "0")
    monkeypatch.setenv("RISK_RULES_PATH", str(Path(__file__).parents[1] / "configs" / "risk_rules.yaml"))
    client = TestClient(create_app())

    response = client.get("/analysis-options")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"risk_rule_sets", "agents", "analysis_depths"}
    assert payload["risk_rule_sets"][0]["rule_set_id"] == "hk_ipo_prospectus_risk_framework_v1"
    assert "rules" not in payload["risk_rule_sets"][0]
    # The expert roster evolves; the contract is that the core twelve stay
    # available and every advertised agent is uniquely named.
    agent_names = {agent["agent_name"] for agent in payload["agents"]}
    assert {
        "shen_beichen_orchestrator_agent",
        "xiao_zeming_quality_agent",
        "zhou_shenyan_redteam_agent",
        "su_zhiji_business_agent",
        "jiang_hengzhi_market_agent",
        "gu_lingsheng_market_agent",
        "qin_bingwen_financial_agent",
        "lu_guanlan_market_agent",
        "wen_shouzheng_legal_agent",
        "ye_zhiyuan_business_agent",
        "cheng_zheng_evidence_agent",
        "bai_shice_market_agent",
    } <= agent_names
    assert len(agent_names) == len(payload["agents"])
    assert {item["depth"] for item in payload["analysis_depths"]} == {"quick", "standard", "deep"}


def test_analysis_create_rejects_legacy_preselected_expert_chain(monkeypatch):
    monkeypatch.setenv("USE_DATABASE", "0")
    client = TestClient(create_app())

    response = client.post(
        "/analysis-runs",
        json={
            "company_name": "测试 IPO",
            "document_text": "招股书正文",
            "selected_agent_names": ["financial_agent", "legal_agent"],
        },
    )

    assert response.status_code == 422


def test_analysis_run_persists_dynamic_strategy_agents_and_depth(
    tmp_path, analysis_repo_factory
):
    rule_repo = RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml")
    repo = analysis_repo_factory(
        rule_repository=rule_repo,
        selected_agents=("legal_agent",),
        path=tmp_path / "runs.yaml",
    )

    run = repo.create_and_run(
        AnalysisRunCreate(
            company_name="测试 IPO",
            document_id="doc_test",
            document_text="公司存在关联交易、赎回安排，经营活动现金流持续为负。",
            risk_rule_set_id="hk_ipo_prospectus_risk_framework_v1",
            analysis_depth="quick",
            max_findings=40,
        )
    )

    assert run.status == "completed"
    assert run.analysis_config["analysis_depth"] == "quick"
    assert run.analysis_config["max_findings"] == 8
    assert run.analysis_config["selected_agents"] == [
        {"agent_name": "legal_agent", "title": "Legal and compliance specialist"}
    ]
    assert {finding.agent_name for finding in run.findings} <= {"legal_agent"}


def test_dynamic_domain_skills_keep_rule_counts_and_skill_ids(
    tmp_path, analysis_repo_factory
):
    rule_repo = RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml")
    repo = analysis_repo_factory(
        rule_repository=rule_repo,
        selected_agents=("financial_agent", "legal_agent"),
        path=tmp_path / "runs.yaml",
    )

    run = repo.create_and_run(
        AnalysisRunCreate(
            company_name="Skill 测试 IPO",
            document_id="doc_test",
            document_text="风险因素\n公司存在关联交易、赎回安排，经营活动现金流持续为负。",
            analysis_depth="standard",
        )
    )

    assert run.status == "completed"
    assert all(finding.skill_id for finding in run.findings)
    assert {finding.skill_id for finding in run.findings}.issubset(
        {"financial_risk_skill", "legal_compliance_skill", "hidden-risk-discovery"}
    )
    assert {item["skill_id"] for item in run.module_results}.issuperset(
        {"financial_risk_skill", "legal_compliance_skill"}
    )
    assert all(
        item["rules_read"] > 0
        for item in run.module_results
        if item["module_id"] != "hidden_risk_discovery"
    )
    hidden_module = next(
        item for item in run.module_results if item["module_id"] == "hidden_risk_discovery"
    )
    assert hidden_module["rules_read"] == 0
    assert any(event["event_type"] == "peer_request_sent" for event in run.events)
    reports = [event for event in run.events if event["event_type"] == "agent_reported"]
    assert len(reports) == len(run.module_results)
    assert all("汇报结论" in event["summary"] for event in reports)
    trace = repo.trace(run.run_id)
    assert trace.flow
    assert all("A2A runtime state changed" not in item.text for item in trace.flow)


def test_invalid_strategy_pauses_and_api_selection_resumes(
    tmp_path, monkeypatch, analysis_repo_factory
):
    def invalid_strategy(**_kwargs):
        raise ValueError("invalid structured strategy")

    repo = analysis_repo_factory(
        rule_repository=RiskRuleRepository(
            Path(__file__).parents[1] / "configs" / "risk_rules.yaml"
        ),
        strategy_provider=invalid_strategy,
        path=tmp_path / "runs.yaml",
        evidence_library_path=tmp_path / "evidence.yaml",
    )
    monkeypatch.setenv("USE_DATABASE", "0")
    monkeypatch.setenv("ANALYSIS_API_EXECUTION_MODE", "inline")
    monkeypatch.setattr("riskagent.api.analysis._repo", lambda: repo)
    client = TestClient(create_app())

    created = client.post(
        "/analysis-runs",
        json={
            "company_name": "人工恢复 IPO",
            "document_id": "doc_test",
            "document_text": "公司存在关联交易和赎回安排。",
        },
    ).json()
    proposed = client.post(f"/analysis-runs/{created['run_id']}/start")

    assert proposed.status_code == 200
    assert proposed.json()["status"] == "awaiting_industry_confirmation"
    paused = client.post(
        f"/analysis-runs/{created['run_id']}/industry-profile/confirm",
        json={},
    )

    assert paused.status_code == 200
    assert paused.json()["status"] == "awaiting_expert_selection"
    assert "invalid structured strategy" in paused.json()["interrupt_reason"]

    duplicate = client.post(
        f"/analysis-runs/{created['run_id']}/expert-selection",
        json={"agent_names": ["legal_agent", "legal_agent"]},
    )
    assert duplicate.status_code == 409

    resumed = client.post(
        f"/analysis-runs/{created['run_id']}/expert-selection",
        json={"agent_names": ["legal_agent"]},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert resumed.json()["strategy_plan"]["selected_agents"] == ["legal_agent"]
    signatures = [
        (
            item.get("created_at"),
            item["event_type"],
            item["actor_name"],
            item["title"],
        )
        for item in resumed.json()["events"]
    ]
    assert len(signatures) == len(set(signatures))


def test_run_debate_stage_emits_structured_failure_event_on_DebateLLMError(
    tmp_path, monkeypatch, analysis_repo_factory
):
    """When debate phase fails entirely, the pipeline degrades gracefully AND emits
    a structured debate_round_failed event carrying phase/failed/total/detail fields.
    """

    def raise_debate_llm_error(**_kwargs):
        raise DebateLLMError(
            phase="arbitration",
            failed=1,
            total=1,
            detail="LLMTransientError: simulated arbiter timeout",
        )

    monkeypatch.setattr(debate_module, "run_debate_phase_sync", raise_debate_llm_error)

    rule_repo = RiskRuleRepository(
        Path(__file__).parents[1] / "configs" / "risk_rules.yaml"
    )
    repo = analysis_repo_factory(
        rule_repository=rule_repo,
        path=tmp_path / "runs.yaml",
    )

    run = repo.create_and_run(
        AnalysisRunCreate(
            company_name="Debate 失败 IPO",
            document_text="公司存在关联交易、赎回安排，经营活动现金流持续为负。",
        )
    )

    # Pipeline should still complete via degradation.
    assert run.status == "completed"

    debate_failures = [
        event
        for event in run.events
        if event.get("event_type") == "debate_round_failed"
    ]
    assert len(debate_failures) == 1
    payload = debate_failures[0].get("payload") or {}
    assert payload["phase"] == "arbitration"
    assert payload["failed"] == 1
    assert payload["total"] == 1
    assert "simulated arbiter timeout" in payload["detail"]
    assert "phase" in payload and "failed" in payload and "total" in payload


def test_completed_run_archives_report_into_knowledge_library(tmp_path, analysis_repo_factory):
    from sqlalchemy import select

    from riskagent.models import ReportLibraryRow

    rule_repo = RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml")
    repo = analysis_repo_factory(
        rule_repository=rule_repo,
        path=tmp_path / "runs.yaml",
    )

    run = repo.create_and_run(
        AnalysisRunCreate(
            company_name="测试 IPO",
            document_text="公司存在关联交易、赎回安排，经营活动现金流持续为负。",
            structured_data={"经营活动现金流": "连续两期为负"},
        )
    )

    assert run.status == "completed"
    assert run.report is not None

    with repo.session_factory() as session:
        row = session.scalar(
            select(ReportLibraryRow).where(ReportLibraryRow.source_run_id == run.run_id)
        )
        assert row is not None
        assert row.report_id == run.report.report_id
        assert row.company_name == "测试 IPO"
        assert row.finding_count == len(run.findings)
        assert row.markdown == run.report.markdown
        assert row.sections and all("title" in item and "text" in item for item in row.sections)

    archive_events = [
        event for event in run.events if event.get("actor_name") == "report_library"
    ]
    assert archive_events and archive_events[0]["event_type"] == "tool_completed"

    # Idempotent: re-archiving the same run must not duplicate rows.
    repo._archive_report(run)
    with repo.session_factory() as session:
        rows = session.scalars(select(ReportLibraryRow)).all()
        assert len(rows) == 1


def test_analysis_delete_removes_run_report_and_promoted_evidence(
    tmp_path, monkeypatch, analysis_repo_factory
):
    from sqlalchemy import select

    from riskagent.models import ReportLibraryRow

    repo = analysis_repo_factory(
        rule_repository=RiskRuleRepository(
            Path(__file__).parents[1] / "configs" / "risk_rules.yaml"
        ),
        path=tmp_path / "runs.yaml",
        evidence_library_path=tmp_path / "evidence.yaml",
    )
    run = repo.create_and_run(
        AnalysisRunCreate(
            company_name="待删除 IPO",
            document_text="公司存在关联交易、赎回安排，经营活动现金流持续为负。",
        )
    )
    monkeypatch.setattr("riskagent.api.analysis._repo", lambda: repo)
    client = TestClient(create_app())

    response = client.delete(f"/analysis-runs/{run.run_id}")

    assert response.status_code == 204
    assert client.get(f"/analysis-runs/{run.run_id}").status_code == 404
    assert all(
        item.get("source_run_id") != run.run_id
        for item in repo._load_evidence_library()
    )
    with repo.session_factory() as session:
        assert session.scalar(
            select(ReportLibraryRow).where(ReportLibraryRow.source_run_id == run.run_id)
        ) is None


def test_knowledge_reports_api_lists_and_fetches_archived_reports(monkeypatch, tmp_path):
    import riskagent.api.knowledge as knowledge_module
    from sqlalchemy.orm import sessionmaker

    from riskagent.database import Base, make_engine
    from riskagent.models import ReportLibraryRow

    engine = make_engine(f"sqlite:///{tmp_path / 'knowledge.db'}")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    monkeypatch.setattr(knowledge_module, "SessionLocal", session_factory)
    monkeypatch.setattr(knowledge_module, "init_db", lambda: None)

    with session_factory() as session:
        session.add(
            ReportLibraryRow(
                report_id="report_test123",
                source_run_id="run_test123",
                company_name="测试 IPO",
                document_id="doc_abc",
                rule_set_id="hk_ipo_risk_rules_v1",
                overall_risk_level="中",
                finding_count=6,
                markdown="# 报告\n\n## 财务风险分析\n\n内容",
                sections=[{"title": "财务风险分析", "text": "内容"}],
                created_at="2026-07-14T00:00:00+00:00",
            )
        )
        session.commit()

    client = TestClient(create_app())
    listed = client.get("/knowledge/reports")
    assert listed.status_code == 200
    summaries = listed.json()
    assert len(summaries) == 1
    assert summaries[0]["report_id"] == "report_test123"
    assert summaries[0]["section_count"] == 1
    assert "markdown" not in summaries[0]

    detail = client.get("/knowledge/reports/report_test123")
    assert detail.status_code == 200
    body = detail.json()
    assert body["markdown"].startswith("# 报告")
    assert body["sections"] == [{"title": "财务风险分析", "text": "内容"}]

    assert client.get("/knowledge/reports/missing").status_code == 404


def test_incomplete_analysis_api_does_not_freeze_score(monkeypatch, analysis_repo_factory):
    repo = analysis_repo_factory(
        rule_repository=RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml"),
    )
    run = repo.create_draft(AnalysisRunCreate(company_name="02631 测试", stock_code="2631.HK"))
    run.status = "awaiting_industry_confirmation"
    assert run.findings == run.module_results == []
    monkeypatch.setattr("riskagent.api.analysis._repo", lambda: repo)
    repo._save_run(run)
    score_calls = []
    monkeypatch.setattr(
        "riskagent.api.analysis.backtest_service.score_for_analysis_run",
        lambda candidate: score_calls.append(candidate.run_id) or {"score": 0.0},
    )

    response = TestClient(create_app()).post(f"/analysis-runs/{run.run_id}/risk-score")

    assert response.status_code == 409
    assert "incomplete" in response.json()["detail"]
    assert "absence of findings does not indicate low risk" in response.json()["detail"]
    assert not score_calls


@pytest.mark.parametrize("use_database", [False, True])
def test_cutoff_is_unknown_until_explicitly_supplied(analysis_repo_factory, tmp_path, use_database):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from riskagent.analysis_runs import AnalysisRunInputPatch

    engine = create_engine(f"sqlite:///{tmp_path / 'runs.sqlite'}")
    repo = analysis_repo_factory(
        use_database=use_database,
        session_factory=sessionmaker(bind=engine),
        rule_repository=RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml"),
    )
    run = repo.create_draft(AnalysisRunCreate(company_name="截止日期测试"))
    assert repo.get(run.run_id).data_cutoff_date is None
    repo.update_inputs(run.run_id, AnalysisRunInputPatch(data_cutoff_date="2025-06-30"))
    assert repo.get(run.run_id).data_cutoff_date == "2025-06-30"
    repo.update_inputs(run.run_id, AnalysisRunInputPatch(data_cutoff_date=None))
    assert repo.get(run.run_id).data_cutoff_date is None


def test_default_list_omits_full_events_and_preserves_detail(tmp_path, monkeypatch, analysis_repo_factory):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from riskagent.models import AnalysisRunRow

    engine = create_engine(f"sqlite:///{tmp_path / 'summary.db'}")
    AnalysisRunRow.__table__.create(engine)
    repo = analysis_repo_factory(
        rule_repository=RiskRuleRepository(Path(__file__).parents[1] / "configs" / "risk_rules.yaml"),
        use_database=True,
        session_factory=sessionmaker(engine),
    )
    monkeypatch.setattr("riskagent.api.analysis._repo", lambda: repo)
    client = TestClient(create_app())
    runs = []
    for index in range(7):
        run = repo.create_draft(AnalysisRunCreate(company_name=f"Issuer {index}"))
        run.events.append({"event_type": "test_event", "payload": {"text": "x" * 320_000}})
        repo._save_run(run)
        runs.append(run)

    run = runs[0]
    run.evidence = [
        RunEvidence(
            evidence_id=evidence_id,
            finding_id="finding",
            document_block_id=evidence_id,
            document_id=document_id,
            section_path="risk factors",
            text="synthetic disclosure",
            verifier_status="supported",
        )
        for evidence_id, document_id in (
            ("citation_1", "filing"), ("citation_2", "filing"), ("citation_3", "independent")
        )
    ]
    run.findings = [
        RiskFinding(
            finding_id=f"finding_{index}", dimension_code="FIN", rule_type="rule",
            category="risk", title="synthetic finding", severity="medium", confidence=0.8,
            trigger_condition="", evaluation_result="triggered", reasoning_summary="",
            evidence_ids=evidence_ids,
        )
        for index, evidence_ids in enumerate(
            (["citation_1", "citation_2", "unresolved"], ["citation_1", "citation_3"])
        )
    ]
    repo._save_run(run)

    response = client.get("/analysis-runs")
    assert response.status_code == 200
    assert len(response.json()) == 7
    print(f"Seven synthetic runs, summary bytes: {len(response.content)}")
    assert len(response.content) < 2_256_085 / 10
    for row in response.json():
        assert "events" not in row
        has_evidence = row["run_id"] == run.run_id
        assert row["evidence_count"] == (3 if has_evidence else 0)
        assert row["corroborated_count"] == (1 if has_evidence else 0)
        assert row["report_risk_level"] is None

    detail = client.get(f"/analysis-runs/{runs[0].run_id}")
    assert detail.status_code == 200
    assert detail.json()["events"] == runs[0].events
    legacy = client.get("/analysis-runs?include_events=true")
    assert legacy.status_code == 200
    assert len(response.content) < len(legacy.content) / 10
    assert legacy.json()[-1]["events"] == runs[0].events

    finished = runs[0]
    finished.status = "completed"
    finished.current_stage = "completed"
    repo._save_run(finished)
    stream = client.get(f"/analysis-runs/{finished.run_id}/stream?progress=true")
    frames = [
        json.loads(line.removeprefix("data: "))
        for line in stream.text.splitlines()
        if line.startswith("data: ")
    ]
    assert [frame["type"] for frame in frames if "type" in frame] == ["progress", "done"]
    assert frames[-2]["progress"]["status"] == "completed"
    assert frames[-1]["run"]["events"] == finished.events
