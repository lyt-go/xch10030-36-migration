"""标准效期迁移域的端到端测试。

运行：cd backend && .venv/bin/python -m pytest tests/ -q
测试使用独立临时 sqlite（WORKBENCH_DB 在导入 app 前指定），每个用例前重置
canonical 迁移场景；不依赖外部服务。
"""
from __future__ import annotations

import os
import pathlib
import tempfile

_TMP_DIR = tempfile.mkdtemp(prefix="skill-migration-test-")
os.environ["WORKBENCH_DB"] = str(pathlib.Path(_TMP_DIR) / "workbench-test.sqlite3")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.migration.service import migration_service  # noqa: E402
from app.migration.validity import parse_day, select_applicable, switch_schedule  # noqa: E402
from app.migration.scenario import OLD_CODE, NEW_CODE  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_scenario():
    migration_service.reset_scenario()
    yield


# ── 纯规则：公告与生效分开 ──────────────────────────────────────────


def test_parse_day_and_switch_schedule_offsets():
    assert parse_day("2026-11-12 09:15") == parse_day("2026-11-12")
    sched = switch_schedule("2026-11-01", announce_offset_days=5,
                            effective_date="2026-11-16", effective_offset_days=0)
    assert sched["announce_milestone"] == "2026-11-06"
    assert sched["effective_milestone"] == "2026-11-16"


def test_announcement_does_not_make_new_version_applicable():
    versions = migration_service.version_windows("WW/T 0108")
    # 公告日 11-05、实施日 11-15：11-11 的旧班组考核只能命中 2018 版
    adopted = select_applicable(versions, "2026-11-11", "WW/T 0108")
    assert adopted is not None and adopted.version_code == OLD_CODE
    # 实施当日起新版适用、旧版废止
    adopted_eff = select_applicable(versions, "2026-11-15", "WW/T 0108")
    assert adopted_eff is not None and adopted_eff.version_code == NEW_CODE
    # 实施前一天仍是旧版
    assert select_applicable(versions, "2026-11-14", "WW/T 0108").version_code == OLD_CODE


# ── 场景总览 ────────────────────────────────────────────────────────


def test_health_reports_18_modules():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["modules"] == 18


def test_scenario_overview_all_checks_pass():
    resp = client.get("/api/standard-migration/scenario")
    assert resp.status_code == 200
    data = resp.json()
    assert data["all_checks_pass"] is True
    assert len(data["checks"]) >= 8
    assert data["order"]["order_no"] == "SVM-2026-001"
    assert data["order"]["read_path"] == "legacy"
    assert data["timeline_days"]["晚到成绩"] == "2026-11-12（12日）"


def test_alias_prefixes_all_serve_scenario():
    for prefix in ("/api/standard-migration", "/api/standard_migration", "/api/migration"):
        resp = client.get(f"{prefix}/scenario")
        assert resp.status_code == 200, prefix
        assert resp.json()["all_checks_pass"] is True, prefix
    root = client.get("/api/standard_migration")
    assert root.status_code == 200
    assert any(o["order_no"] == "SVM-2026-001" for o in root.json()["items"])


# ── 效期核对接口 ─────────────────────────────────────────────────


def test_verify_old_team_session_uses_old_version_despite_announcement():
    resp = client.get("/api/standard-migration/verify", params={"training_id": 6})
    assert resp.status_code == 200
    v = resp.json()
    assert v["adopted_version_code"] == OLD_CODE
    assert v["new_clauses_required"] is False
    assert v["announced_but_not_effective"] is True
    assert v["must_not_mark_deficient_on_new_clauses"] is True
    assert "不得按新条款认定欠训" in v["verdict"]
    # 快照里三段日期齐全
    basis = v["adopted_version"]
    assert basis["effective_date"] == "2018-09-01"
    assert basis["repeal_date"] == "2026-11-15"


def test_verify_date_boundaries():
    before = client.get("/api/standard-migration/verify", params={"date": "2026-11-12"}).json()
    assert before["adopted_version_code"] == OLD_CODE
    assert before["new_clauses_required"] is False
    after = client.get("/api/standard-migration/verify", params={"date": "2026-11-20"}).json()
    assert after["adopted_version_code"] == NEW_CODE
    assert after["new_clauses_required"] is True


def test_verify_missing_date_is_business_error():
    resp = client.get("/api/standard-migration/verify")
    body = resp.json()
    assert body["ok"] is False and "考核完成日期" in body["message"]


# ── 回执与版本查回 ─────────────────────────────────────────────────


def test_receipts_queryable_by_associated_version():
    old = client.get("/api/standard-migration/receipts", params={"version_code": OLD_CODE}).json()
    new = client.get("/api/standard-migration/receipts", params={"version_code": NEW_CODE}).json()
    assert old["total"] == 2
    assert new["total"] == 1
    nos = {r["receipt_no"] for r in old["items"]}
    assert {"REC-20261104-A", "REC-20261112-OLD"} <= nos


def test_old_team_receipt_keeps_basis_and_original_effectiveness():
    resp = client.get("/api/standard-migration/receipts/REC-20261112-OLD")
    assert resp.status_code == 200
    r = resp.json()["item"]
    assert r["adopted_version_code"] == OLD_CODE
    assert r["basis_snapshot"]["version_code"] == OLD_CODE
    assert r["basis_snapshot"]["effective_date"] == "2018-09-01"
    assert r["basis_snapshot"]["repeal_date"] == "2026-11-15"
    assert r["effectiveness_snapshot"]["announced_but_not_effective"] is True
    assert r["effectiveness_snapshot"]["late_submission_days"] == 1
    assert r["original_submission"]["request_no"] == "SCORE-20261112-07"
    assert r["judgment"]["new_clauses_required"] is False


def test_missing_receipt_404():
    assert client.get("/api/standard-migration/receipts/NO-SUCH").status_code == 404


# ── 回滚与证据保全 ─────────────────────────────────────────────────


def test_recover_bundle_contains_received_assessment_and_confirmed_material():
    resp = client.get("/api/standard-migration/evidence/recover")
    bundle = resp.json()
    assert bundle["all_checks_pass"] is True
    receipt_nos = {r["receipt_no"] for r in bundle["received_assessments"]}
    assert "REC-20261104-A" in receipt_nos
    confirmed = bundle["confirmed_repeal_materials"]
    assert any(m["material_no"] == "RM-2026-001" and m["confirmer"] == "周敏"
               and m["confirm_status"] == "已确认" for m in confirmed)


def test_switch_then_late_score_ingest_triggers_rollback_and_preserves_evidence():
    # 1) 切到新版读取路径
    sw = client.post("/api/standard-migration/orders/1/switch",
                     json={"to": "new", "actor": "测试管理员"})
    assert sw.json()["ok"] is True
    assert client.get("/api/standard-migration/orders/1").json()["order"]["read_path"] == "new"

    rollback_events_before = len(
        client.get("/api/standard-migration/events", params={"type": "ROLLBACK"}).json()["items"])

    # 2) 晚到的 12 日成绩请求（考核日 11-11 < 实施日 11-15）入库
    ing = client.post("/api/standard-migration/scores/ingest", json={
        "request_no": "SCORE-TEST-D12-01",
        "training_id": None,
        "team": "测试旧班组",
        "assessed_on": "2026-11-11",
        "submitted_at": "2026-11-12 10:00:00",
        "score": "88",
        "channel": "测试补录",
    }).json()
    assert ing["ok"] is True
    assert ing["rollback"] is not None and ing["rollback"]["triggered"] is True
    assert ing["verdict"]["adopted_version_code"] == OLD_CODE
    assert ing["receipt"]["basis_snapshot"]["version_code"] == OLD_CODE

    # 3) 迁移单已回滚
    order = client.get("/api/standard-migration/orders/1").json()["order"]
    assert order["read_path"] == "legacy"
    assert order["status"] == "已回滚"

    # 4) 回滚事件台账新增一条且指向触发请求
    events = client.get("/api/standard-migration/events", params={"type": "ROLLBACK"}).json()["items"]
    assert len(events) == rollback_events_before + 1
    assert any(e["ref_no"] == "SCORE-TEST-D12-01" for e in events)

    # 5) 切换前已收件考核与已确认废止材料原样可查
    old_receipts = client.get("/api/standard-migration/receipts",
                               params={"version_code": OLD_CODE}).json()["items"]
    nos = {r["receipt_no"] for r in old_receipts}
    assert "REC-20261104-A" in nos and "REC-20261112-OLD" in nos
    mats = client.get("/api/standard-migration/repeal-materials").json()["items"]
    rm1 = next(m for m in mats if m["material_no"] == "RM-2026-001")
    assert rm1["confirm_status"] == "已确认" and rm1["confirmer"] == "周敏"

    # 6) 幂等：同一请求重复入库不重复触发回滚
    again = client.post("/api/standard-migration/scores/ingest",
                        json={"request_no": "SCORE-TEST-D12-01", "assessed_on": "2026-11-11"}).json()
    assert again["duplicate"] is True
    events_after = client.get("/api/standard-migration/events",
                             params={"type": "ROLLBACK"}).json()["items"]
    assert len(events_after) == len(events)


def test_manual_rollback_returns_preserved_evidence_checks():
    client.post("/api/standard-migration/orders/1/switch", json={"to": "new"})
    rb = client.post("/api/standard-migration/orders/1/rollback",
                     json={"trigger_ref": "MANUAL-TEST", "actor": "测试员"}).json()
    assert rb["ok"] is True
    assert rb["order"]["read_path"] == "legacy"
    assert rb["evidence_preserved"]["all_checks_pass"] is True
    assert rb["evidence_preserved"]["receipts"] >= 3
    assert rb["evidence_preserved"]["confirmed_materials"] >= 1


def test_post_effective_ingest_under_legacy_does_not_rollback():
    ing = client.post("/api/standard-migration/scores/ingest", json={
        "request_no": "SCORE-TEST-AFTER-1",
        "assessed_on": "2026-11-20",
        "submitted_at": "2026-11-21 09:00:00",
        "score": "90",
    }).json()
    assert ing["ok"] is True
    assert ing["rollback"] is None
    assert ing["verdict"]["adopted_version_code"] == NEW_CODE
    assert client.get("/api/standard-migration/orders/1").json()["order"]["read_path"] == "legacy"


def test_ingest_requires_assessed_date():
    resp = client.post("/api/standard-migration/scores/ingest", json={"request_no": "X"})
    body = resp.json()
    assert body["ok"] is False and "考核完成日期" in body["message"]


# ── 废止材料人工确认 ────────────────────────────────────────────────


def test_confirm_repeal_material_workflow():
    pending = client.get("/api/standard-migration/repeal-materials",
                         params={"confirm_status": "待确认"}).json()["items"]
    target = next(m for m in pending if m["material_no"] == "RM-2026-002")
    bad = client.post(f"/api/standard-migration/repeal-materials/{target['id']}/confirm",
                      json={"confirmer": ""}).json()
    assert bad["ok"] is False
    ok = client.post(f"/api/standard-migration/repeal-materials/{target['id']}/confirm",
                     json={"confirmer": "李馆长", "note": "原件核验无误"}).json()
    assert ok["ok"] is True and ok["item"]["confirm_status"] == "已确认"
    assert ok["item"]["confirmer"] == "李馆长"
    confirmed = client.get("/api/standard-migration/repeal-materials",
                           params={"confirm_status": "已确认"}).json()["total"]
    assert confirmed == 2
    ev = client.get("/api/standard-migration/events", params={"type": "REPEAL_CONFIRMED"}).json()["items"]
    assert any(e["ref_no"] == "RM-2026-002" and e["actor"] == "李馆长" for e in ev)


# ── 技艺培训工作台动作与迁移单联动 ─────────────────────────────────


def test_seeded_skill_rows_carry_migration_links():
    row = client.get("/api/skill_training/6").json()
    assert row["回执编号"] == "REC-20261112-OLD"
    assert row["采用标准版本"] == OLD_CODE
    assert row["考核完成日期"] == "2026-11-11"
    assert row["status"] == "考核通过"
    # 旧班组没有被标记异常或欠新条款
    assert row["abnormal"] is False


def _create_linked_training(day: str = "2026-11-11", topic: str = "迁移动作测试班") -> int:
    resp = client.post("/api/skill_training", json={"values": {
        "培训主题": topic, "培训对象": "测试班组3人", "培训讲师": "测试讲师",
        "培训日期": "2026-11-10", "考核完成日期": day,
        "迁移单编号": "SVM-2026-001", "采用标准版本": OLD_CODE,
    }})
    body = resp.json()
    assert body["ok"] is True, body
    return body["entry"]["id"]


def test_skill_action_assess_creates_version_snapshot_receipt():
    tid = _create_linked_training()
    action = client.post(f"/api/skill_training/{tid}/actions", json={"action": "考核评分"})
    body = action.json()
    assert body["ok"] is True, body
    assert "已考核评分" in body["message"]
    entry = body["entry"]
    assert entry["status"] == "考核通过"
    receipt_no = entry["回执编号"]
    assert receipt_no
    receipt = client.get(f"/api/standard-migration/receipts/{receipt_no}").json()["item"]
    assert receipt["adopted_version_code"] == OLD_CODE
    assert receipt["basis_snapshot"]["effective_date"] == "2018-09-01"
    # 重复执行不重复出回执
    again = client.post(f"/api/skill_training/{tid}/actions", json={"action": "考核评分"}).json()
    assert again["ok"] is True
    assert again["entry"]["回执编号"] == receipt_no


def test_skill_action_retrain_uses_historical_version():
    tid = _create_linked_training(topic="补训动作测试班")
    body = client.post(f"/api/skill_training/{tid}/actions",
                       json={"action": "安排补训", "remark": "4.2单项"}).json()
    assert body["ok"] is True, body
    entry = body["entry"]
    assert entry["status"] == "需补训"
    assert entry["补训依据版本"] == OLD_CODE
    retrains = client.get("/api/standard-migration/retrains").json()["items"]
    assert any(t["training_id"] == tid and t["version_code"] == OLD_CODE for t in retrains)


def test_unlinked_skill_action_keeps_generic_behavior():
    resp = client.post("/api/skill_training", json={"values": {
        "培训主题": "普通培训班", "培训对象": "无", "培训讲师": "老师"}}).json()
    tid = resp["entry"]["id"]
    body = client.post(f"/api/skill_training/{tid}/actions", json={"action": "组织培训"}).json()
    assert body["ok"] is True
    assert body["entry"]["status"] == "培训中"


def test_unknown_module_still_404():
    assert client.get("/api/no_such_module").status_code == 404


# ── 迁移单 / 版本登记的新建链路 ────────────────────────────────────


def test_create_order_with_versions_and_verify():
    payload = {
        "order_no": "SVM-TEST-001",
        "title": "测试标准族迁移单",
        "family_code": "WW/T 9999",
        "old_version_code": "WW/T 9999-2019",
        "new_version_code": "WW/T 9999-2027",
        "versions": [
            {"version_code": "WW/T 9999-2019", "family_code": "WW/T 9999",
             "name": "测试规范", "effective_date": "2019-01-01", "repeal_date": "2027-06-01",
             "clauses": [{"clause_id": "OLD-1", "title": "旧条款"}]},
            {"version_code": "WW/T 9999-2027", "family_code": "WW/T 9999",
             "name": "测试规范", "effective_date": "2027-06-01", "replaces": "WW/T 9999-2019",
             "museum_notice_date": "2027-05-01",
             "clauses": [{"clause_id": "NEW-1", "title": "新条款"}]},
        ],
    }
    created = client.post("/api/standard-migration/orders", json=payload).json()
    assert created["ok"] is True
    detail = client.get("/api/standard-migration/orders/SVM-TEST-001").json()
    assert len(detail["versions"]) == 2
    v_old = client.get("/api/standard-migration/verify",
                       params={"order_no": "SVM-TEST-001", "date": "2027-05-20"}).json()
    # 已公告（5-01）但未实施（6-01）→ 旧版
    assert v_old["adopted_version_code"] == "WW/T 9999-2019"
    v_new = client.get("/api/standard-migration/verify",
                       params={"order_no": "SVM-TEST-001", "date": "2027-06-01"}).json()
    assert v_new["adopted_version_code"] == "WW/T 9999-2027"


# ── 资源风格兼容别名 ───────────────────────────────────────────────


def test_root_post_create_accepts_values_wrapper():
    resp = client.post("/api/standard_migration", json={"values": {
        "order_no": "SVM-ROOT-001", "title": "根路径建单", "family_code": "WW/T 7777"}})
    body = resp.json()
    assert body["ok"] is True
    assert body["order"]["order_no"] == "SVM-ROOT-001"


def test_catchall_order_detail_alias_and_actions_alias():
    detail = client.get("/api/standard-migration/1")
    assert detail.status_code == 200
    assert detail.json()["order"]["order_no"] == "SVM-2026-001"

    sw = client.post("/api/standard_migration/1/actions", json={"action": "切换新版读取路径"})
    assert sw.json()["ok"] is True
    assert client.get("/api/standard-migration/1").json()["order"]["read_path"] == "new"

    rb = client.post("/api/migration/1/actions", json={"action": "回滚", "remark": "别名回滚"})
    assert rb.json()["ok"] is True
    assert client.get("/api/standard-migration/1").json()["order"]["read_path"] == "legacy"

    bad = client.post("/api/standard-migration/1/actions", json={"action": "不存在的动作"})
    assert bad.json()["ok"] is False


def test_catchall_does_not_shadow_static_routes():
    assert client.get("/api/standard-migration/scenario").json()["all_checks_pass"] is True
    assert client.get("/api/standard-migration/receipts").json()["total"] == 3
    assert client.get("/api/standard-migration/events").json()["total"] >= 10


def test_legacy_standard_registry_migration_compatible():
    resp = client.get("/api/standard-migration/legacy-standards")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 6  # standard_reg 种子 6 条存量文献
    by_code = {item["standard_code"]: item for item in data["items"]}
    # 旧记录没有公告日证据：保持 None，不臆造
    assert by_code["WW/T 0012-2008"]["announce_date"] is None
    assert by_code["WW/T 0012-2008"]["phase_as_of"] == "已废止（旧记录状态）"
    assert by_code["GB/T XXXXX-2026"]["migrated_effective_date"] == "2027-01-01"
    # 反向追踪：WW/T 0063-2015 被修复验收记录 #2 的验收标准引用
    refs = by_code["WW/T 0063-2015"]["references"]
    assert any(r["module"] == "restore_accept" and r["record_id"] == 2 for r in refs)
    # 三个前缀都能访问
    assert client.get("/api/standard_migration/legacy-standards").json()["total"] == 6
