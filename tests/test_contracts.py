"""Contract tests for data validation, FastAPI routes, OpenAPI schema, and evidence anti-tampering."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from experiment_copilot.api.main import create_app
from experiment_copilot.api.schemas import AnalysisRequest, CopilotRequest, Evidence
from experiment_copilot.config import (
    AppConfig,
    DomainValidationError,
    EvidenceVerificationError,
)
from experiment_copilot.copilot.evidence import EvidenceVerifier, build_verified_evidence
from experiment_copilot.copilot.router import CopilotOrchestrator
from experiment_copilot.copilot.tools import ToolRegistry
from experiment_copilot.data.asos import validate_checkpoints_df
from experiment_copilot.data.demo import DEMO_BATCH_ID, generate_demo_batch
from experiment_copilot.data.repository import InMemoryRepository
from experiment_copilot.decision.service import DecisionService


@pytest.fixture()
def demo_repo() -> InMemoryRepository:
    payload = generate_demo_batch(seed=2026)
    repo = InMemoryRepository(data_source="demo")
    repo.load_batch(payload.batch, payload.checkpoints, payload.plans)
    return repo


@pytest.fixture()
def client(demo_repo: InMemoryRepository) -> TestClient:
    cfg = AppConfig(data_mode="demo", ai_api_key=None)
    app = create_app(repo=demo_repo, config=cfg)
    return TestClient(app)


def test_idempotent_batch_loading_and_blocking_quality_checks(demo_repo: InMemoryRepository) -> None:
    payload = generate_demo_batch(seed=2026)
    assert demo_repo.load_batch(payload.batch, payload.checkpoints, payload.plans) is False

    # Blocking checks: duplicate PK, non-finite mean, negative count, negative variance
    base = pd.DataFrame(
        [
            {
                "experiment_id": "e1",
                "arm_id": "v1",
                "metric_id": "m1",
                "look": 1,
                "n_c": 100,
                "n_t": 100,
                "mean_c": 0.2,
                "mean_t": 0.2,
                "var_c": 0.16,
                "var_t": 0.16,
            }
        ]
    )
    with pytest.raises(DomainValidationError):
        validate_checkpoints_df(pd.concat([base, base], ignore_index=True))

    bad_inf = base.copy()
    bad_inf.loc[0, "mean_t"] = float("inf")
    with pytest.raises(DomainValidationError):
        validate_checkpoints_df(bad_inf)

    bad_neg_n = base.copy()
    bad_neg_n.loc[0, "n_c"] = -1
    with pytest.raises(DomainValidationError):
        validate_checkpoints_df(bad_neg_n)

    bad_neg_v = base.copy()
    bad_neg_v.loc[0, "var_c"] = -0.01
    with pytest.raises(DomainValidationError):
        validate_checkpoints_df(bad_neg_v)


def test_rest_endpoints_and_openapi_contract(client: TestClient) -> None:
    openapi = client.get("/openapi.json").json()
    expected_paths = {
        "/healthz",
        "/v1/experiments",
        "/v1/experiments/{experiment_id}/series",
        "/v1/design",
        "/v1/diagnose",
        "/v1/copilot/decide",
    }
    assert expected_paths.issubset(set(openapi["paths"].keys()))

    # /healthz
    h = client.get("/healthz")
    assert h.status_code == 200
    assert h.json()["ready"] is True
    assert h.json()["data_source"] == "demo"

    # /v1/experiments
    exps = client.get("/v1/experiments", params={"batch_id": DEMO_BATCH_ID, "offset": 0, "limit": 50})
    assert exps.status_code == 200
    body = exps.json()
    assert body["total"] >= 8
    assert len(body["items"]) == body["total"]

    # Unknown batch -> 404
    assert client.get("/v1/experiments", params={"batch_id": "missing_batch"}).status_code == 404

    # /v1/experiments/{id}/series respects as_of_look
    ser = client.get(
        "/v1/experiments/demo_multi_01/series",
        params={"batch_id": DEMO_BATCH_ID, "arm_id": "variant_1", "metric_id": "metric_1", "as_of_look": 7},
    )
    assert ser.status_code == 200
    pts = ser.json()["points"]
    assert len(pts) == 7
    assert max(p["look"] for p in pts) == 7

    # /v1/design valid & invalid (extra field rejected with 422)
    des = client.post(
        "/v1/design",
        json={"kind": "binary", "baseline": 0.20, "alpha": 0.05, "power": 0.80, "mde": 0.01, "daily_total": 10000},
    )
    assert des.status_code == 200
    assert des.json()["n_per_arm"] > 0 and des.json()["days"] > 0

    des_extra = client.post(
        "/v1/design",
        json={"kind": "binary", "baseline": 0.20, "mde": 0.01, "unexpected_field": 123},
    )
    assert des_extra.status_code == 422
    assert des_extra.json()["code"] == "VALIDATION_ERROR"


def test_diagnose_and_copilot_routes(client: TestClient) -> None:
    # 1. GO on demo_multi_01 variant_1 at look 20
    resp_go = client.post(
        "/v1/diagnose",
        json={
            "batch_id": DEMO_BATCH_ID,
            "experiment_id": "demo_multi_01",
            "arm_id": "variant_1",
            "metric_id": "metric_1",
            "plan_id": "plan_demo_multi_01_v1",
            "version": 1,
            "as_of_look": 20,
        },
    )
    assert resp_go.status_code == 200
    assert resp_go.json()["action"] == "GO"
    assert resp_go.json()["reason_code"] == "PRIMARY_PASS"

    # 2. SRM_FAIL returns 200 with BLOCK (never 5xx!)
    resp_srm = client.post(
        "/v1/diagnose",
        json={
            "batch_id": DEMO_BATCH_ID,
            "experiment_id": "demo_srm_fail",
            "arm_id": "variant_1",
            "metric_id": "metric_1",
            "plan_id": "plan_demo_srm_fail",
            "version": 1,
            "as_of_look": 20,
        },
    )
    assert resp_srm.status_code == 200
    assert resp_srm.json()["action"] == "BLOCK"
    assert resp_srm.json()["reason_code"] == "SRM_FAIL"

    # 3. Plan ownership conflict returns 409
    resp_409 = client.post(
        "/v1/diagnose",
        json={
            "batch_id": DEMO_BATCH_ID,
            "experiment_id": "demo_harm_01",
            "arm_id": "variant_1",
            "metric_id": "metric_1",
            "plan_id": "plan_demo_srm_fail",
            "version": 1,
            "as_of_look": 20,
        },
    )
    assert resp_409.status_code == 409

    # 4. Copilot offline decide returns verified card
    card = client.post(
        "/v1/copilot/decide",
        json={
            "question": "请判断实验 demo_multi_01 能否全量上线？",
            "mode": "offline",
            "analysis": {
                "batch_id": DEMO_BATCH_ID,
                "experiment_id": "demo_multi_01",
                "arm_id": "variant_1",
                "metric_id": "metric_1",
                "plan_id": "plan_demo_multi_01_v1",
                "version": 1,
                "as_of_look": 20,
            },
        },
    )
    assert card.status_code == 200
    c_body = card.json()
    assert c_body["action"] == "GO"
    assert len(c_body["evidence"]) >= 4

    # 5. Copilot online mode without API key must explicitly return 503 (never fallback to offline)
    online_err = client.post(
        "/v1/copilot/decide",
        json={
            "question": "在线模式分析实验",
            "mode": "online",
            "analysis": {
                "batch_id": DEMO_BATCH_ID,
                "experiment_id": "demo_multi_01",
                "arm_id": "variant_1",
                "metric_id": "metric_1",
                "plan_id": "plan_demo_multi_01_v1",
                "version": 1,
                "as_of_look": 20,
            },
        },
    )
    assert online_err.status_code == 503


def test_evidence_tampering_rejected_and_audited(demo_repo: InMemoryRepository) -> None:
    service = DecisionService(demo_repo)
    registry = ToolRegistry(service)
    verifier = EvidenceVerifier()
    orchestrator = CopilotOrchestrator(service, demo_repo, AppConfig(data_mode="demo"))

    req_analysis = AnalysisRequest(
        batch_id=DEMO_BATCH_ID,
        experiment_id="demo_multi_01",
        arm_id="variant_1",
        metric_id="metric_1",
        plan_id="plan_demo_multi_01_v1",
        version=1,
        as_of_look=20,
    )
    env = registry.execute(
        tool_name="diagnose_experiment",
        arguments=req_analysis.model_dump(),
        trace_id="tr_test",
        confirmed_analysis=req_analysis,
    )
    valid_ev = build_verified_evidence(env)

    # Tamper numeric value -> MUST FAIL
    tampered = list(valid_ev)
    for i, ev in enumerate(tampered):
        if ev.path == "/effect":
            tampered[i] = Evidence(
                call_id=ev.call_id,
                path=ev.path,
                unit=ev.unit,
                raw=ev.raw + Decimal("0.0001"),
                display=ev.display,
            )
            break

    with pytest.raises(EvidenceVerificationError):
        verifier.verify_card(
            envelopes={env.call_id: env},
            primary_envelope=env,
            proposed_action=env.payload["action"],
            proposed_reason_code=env.payload["reason_code"],
            proposed_scope=env.payload["scope"],
            proposed_review_only=env.payload["review_only"],
            evidence=tampered,
        )

    # Missing required path -> MUST FAIL
    with pytest.raises(EvidenceVerificationError):
        verifier.verify_card(
            envelopes={env.call_id: env},
            primary_envelope=env,
            proposed_action=env.payload["action"],
            proposed_reason_code=env.payload["reason_code"],
            proposed_scope=env.payload["scope"],
            proposed_review_only=env.payload["review_only"],
            evidence=valid_ev[:-1],
        )

    # Foreign call_id via orchestrator -> raises EvidenceVerificationError AND logs REJECTED audit
    foreign_ev = [
        Evidence(call_id="call_forged", path=ev.path, unit=ev.unit, raw=ev.raw, display=ev.display)
        for ev in valid_ev
    ]
    before_audits = len(demo_repo.list_decision_audits())
    with pytest.raises(EvidenceVerificationError):
        orchestrator.decide(
            CopilotRequest(question="test tamper", mode="offline", analysis=req_analysis),
            tampered_evidence_override=foreign_ev,
        )
    audits = demo_repo.list_decision_audits()
    assert len(audits) == before_audits + 1
    assert audits[-1].status == "REJECTED"
