"""标准效期迁移的 canonical 场景数据。

时间线统一落在 2026 年 11 月，数字与业务口径一一对应：

- 11-05（公告5日）：馆内公告 WW/T 0108-2026 新条款；同日 10:00 按迁移单把
  读取路径切到新版；09:30 切换前已有一场考核成绩收件（REC-20261104-A）。
- 11-06：旧版废止材料 RM-2026-001 经周敏人工确认。
- 11-11：旧班组完成考核（采用当时已生效的 WW/T 0108-2018）。
- 11-12（12日成绩，晚一天提交）：晚到成绩 SCORE-20261112-07 入库，迁移守卫
  发现考核日早于新版实施日而当前读路径在新版上，自动触发回滚。
- 11-15（实施15日）：WW/T 0108-2026 正式实施，WW/T 0108-2018 同日废止。
- 11-20：新条款首期考核按 2026 版出回执（REC-20261120-NEW）。
"""
from __future__ import annotations

import json
from typing import Any

ORDER_NO = "SVM-2026-001"
FAMILY = "WW/T 0108"
OLD_CODE = "WW/T 0108-2018"
NEW_CODE = "WW/T 0108-2026"

OLD_CLAUSES = [
    {"clause_id": "2018-3.1", "chapter": "第3章 考核组织",
     "title": "考核按场次组织，培训结束后登记考核完成日期与收件时间"},
    {"clause_id": "2018-4.1", "chapter": "第4章 实操评分",
     "title": "青铜器除锈与化学稳定化操作评分"},
    {"clause_id": "2018-4.2", "chapter": "第4章 实操评分",
     "title": "BTA保护处理与微晶蜡封护单项评分"},
    {"clause_id": "2018-6.1", "chapter": "第6章 成绩与回执",
     "title": "成绩回执须记载考核完成日期与当时采用的标准版本"},
]

NEW_CLAUSES = [
    {"clause_id": "2026-4.1", "chapter": "第4章 实操评分",
     "title": "青铜器除锈与化学稳定化操作评分（评分表修订）"},
    {"clause_id": "2026-5.3", "chapter": "第5章 新增要求",
     "title": "修复过程数字化记录与无损检测数据提交（2026版新增条款）"},
    {"clause_id": "2026-6.2", "chapter": "第6章 成绩与回执",
     "title": "回执须关联标准版本效期快照与标准效期迁移单编号"},
]

VERSIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "version_code": OLD_CODE,
        "family_code": FAMILY,
        "name": "文物修复技艺培训考核规范",
        "version_label": "2018版",
        "publisher": "国家文物局",
        "publish_date": "2018-05-20",
        "museum_notice_date": "2018-06-01",
        "effective_date": "2018-09-01",
        "repeal_date": "2026-11-15",
        "replaces": "",
        "clauses": OLD_CLAUSES,
    },
    {
        "id": 2,
        "version_code": NEW_CODE,
        "family_code": FAMILY,
        "name": "文物修复技艺培训考核规范",
        "version_label": "2026版",
        "publisher": "国家文物局",
        "publish_date": "2026-10-20",
        "museum_notice_date": "2026-11-05",
        "effective_date": "2026-11-15",
        "repeal_date": "",
        "replaces": OLD_CODE,
        "clauses": NEW_CLAUSES,
    },
]

SWITCH_POLICY = {
    "policy_name": "标准效期迁移读取路径切换时刻表",
    "announce_milestone": "2026-11-05",
    "announce_milestone_label": "公告5日（馆内公告新条款）",
    "announce_switch_offset_days": 0,
    "switch_on_announce": True,
    "effective_milestone": "2026-11-15",
    "effective_milestone_label": "实施15日（新版正式实施、旧版废止）",
    "effective_cutover_offset_days": 0,
    "rule": (
        "公告与生效分开判断：11-05 馆内公告后仅切换系统读取路径用于核对演示，"
        "不改变条款适用力；条款适用一律以考核完成日是否达到 2026-11-15 实施日为准。"
    ),
    "late_score_guard": "新读取路径下入库的成绩，若考核完成日早于新版实施日，"
                        "守卫自动回滚读取路径，并按实际生效旧版出具回执。",
}

ORDERS: list[dict[str, Any]] = [
    {
        "id": 1,
        "order_no": ORDER_NO,
        "title": "技艺培训考核标准 WW/T 0108 存量效期迁移单",
        "family_code": FAMILY,
        "old_version_code": OLD_CODE,
        "new_version_code": NEW_CODE,
        "status": "已回滚",
        "read_path": "legacy",
        "switch_policy": SWITCH_POLICY,
        "created_at": "2026-11-01 09:00:00",
        "updated_at": "2026-11-12 09:16:00",
        "created_by": "周敏（标准管理员）",
        "note": "迁移标准存量日期：公告(11-05)、实施(11-15)、废止(11-15)三段日期分别"
                "映射到公告前/公告至实施前/实施后三段培训；旧证据原样兼容。",
    },
]

# 回执：basis_snapshot / effectiveness / judgment 由服务层按规则生成更稳妥，
# 但 canonical 种子直接固化一份“当时采用”的快照，保证旧证据可独立查回。
def _old_basis() -> dict[str, Any]:
    return {
        "version_code": OLD_CODE,
        "family_code": FAMILY,
        "name": "文物修复技艺培训考核规范",
        "version_label": "2018版",
        "publisher": "国家文物局",
        "publish_date": "2018-05-20",
        "museum_notice_date": "2018-06-01",
        "announce_date": "2018-06-01",
        "effective_date": "2018-09-01",
        "repeal_date": "2026-11-15",
        "replaces": "",
        "clauses": OLD_CLAUSES,
        "snapshot_reason": "回执出具时按考核完成日 2026-11-11 命中 [2018-09-01, 2026-11-15) 适用区间",
    }


def _new_basis() -> dict[str, Any]:
    return {
        "version_code": NEW_CODE,
        "family_code": FAMILY,
        "name": "文物修复技艺培训考核规范",
        "version_label": "2026版",
        "publisher": "国家文物局",
        "publish_date": "2026-10-20",
        "museum_notice_date": "2026-11-05",
        "announce_date": "2026-11-05",
        "effective_date": "2026-11-15",
        "repeal_date": None,
        "replaces": OLD_CODE,
        "clauses": NEW_CLAUSES,
        "snapshot_reason": "考核完成日 2026-11-20 已达到实施日，适用 2026 版",
    }


RECEIPTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "receipt_no": "REC-20261104-A",
        "training_id": 7,
        "session_title": "文物修复技艺考核（11月5日切换日收件场次）",
        "team": "技艺培训一期班6人",
        "assessed_on": "2026-11-04",
        "submitted_at": "2026-11-05 09:30:00",
        "received_at": "2026-11-05 09:30:00",
        "issued_at": "2026-11-05 09:35:00",
        "score": "合格",
        "result": "通过",
        "order_no": ORDER_NO,
        "adopted_version_code": OLD_CODE,
        "read_path_at_issue": "legacy",
        "basis_snapshot": _old_basis(),
        "effectiveness_snapshot": {
            "assessed_on": "2026-11-04",
            "new_announced": False,
            "new_museum_notice_date": "2026-11-05",
            "new_effective_date": "2026-11-15",
            "old_effective": True,
            "old_repealed": False,
            "note": "考核完成于馆内公告前一天，旧版 2018 现行有效。",
        },
        "applicable_clauses": [c for c in OLD_CLAUSES if c["clause_id"] in
                               ("2018-3.1", "2018-4.1", "2018-6.1")],
        "judgment": {
            "verdict": "考核完成日 2026-11-04 适用 WW/T 0108-2018",
            "new_clauses_required": False,
            "must_not_mark_deficient_on_new_clauses": True,
            "rule_trace": [
                "考核完成日 2026-11-04 早于新版馆内公告日 2026-11-05",
                "旧版区间 [2018-09-01, 2026-11-15) 命中",
            ],
        },
        "original_submission": {
            "request_no": "SCORE-20261105-02",
            "channel": "馆内培训收件箱",
            "submitter": "一期班考核员",
            "submitted_at": "2026-11-05 09:30:00",
            "raw": {"培训场次": "11月5日切换日场次", "成绩册": "SCORE-20261105-02.xlsx",
                    "收件时读路径": "legacy"},
        },
        "status": "有效",
        "created_at": "2026-11-05 09:35:00",
    },
    {
        "id": 2,
        "receipt_no": "REC-20261112-OLD",
        "training_id": 6,
        "session_title": "青铜器修复技艺考核（2018版条款旧班组）",
        "team": "青铜修复旧班组8人",
        "assessed_on": "2026-11-11",
        "submitted_at": "2026-11-12 09:15:00",
        "received_at": "2026-11-12 09:15:00",
        "issued_at": "2026-11-12 09:17:00",
        "score": "合格(87分)",
        "result": "通过",
        "order_no": ORDER_NO,
        "adopted_version_code": OLD_CODE,
        "read_path_at_issue": "legacy（回滚后）",
        "basis_snapshot": _old_basis(),
        "effectiveness_snapshot": {
            "assessed_on": "2026-11-11",
            "new_announced": True,
            "new_museum_notice_date": "2026-11-05",
            "new_effective_date": "2026-11-15",
            "announced_but_not_effective": True,
            "old_effective": True,
            "old_repealed": False,
            "late_submission_days": 1,
            "note": "旧班组 11-11 完成考核，11-12 晚一天提交；此时新版已公告但未实施，"
                    "公告与生效分开判断，仍按 2018 版考核，不认定欠新条款。",
        },
        "applicable_clauses": OLD_CLAUSES,
        "judgment": {
            "verdict": "考核完成日 2026-11-11 时新版已公告未实施，仍适用 WW/T 0108-2018",
            "new_clauses_required": False,
            "announced_but_not_effective": True,
            "must_not_mark_deficient_on_new_clauses": True,
            "rollback_trigger_request": "SCORE-20261112-07",
            "rule_trace": [
                "公告判断：新版馆内公告日 2026-11-05 <= 2026-11-11，已公告",
                "生效判断：新版实施日 2026-11-15 > 2026-11-11，尚未生效",
                "提交日 2026-11-12 晚于考核完成日一天，但适用版本只看考核完成日",
                "旧版区间 [2018-09-01, 2026-11-15) 命中",
                "晚到成绩入库触发读路径回滚，回执按实际采用的 2018 版固化",
            ],
        },
        "original_submission": {
            "request_no": "SCORE-20261112-07",
            "channel": "旧班组纸质成绩册补录",
            "submitter": "徐志强(旧班组讲师)",
            "submitted_at": "2026-11-12 09:15:00",
            "assessment_completed_at": "2026-11-11",
            "late_days": 1,
            "raw": {"班组": "青铜修复旧班组8人", "成绩": "87/合格",
                    "随附": "2018版评分表签字件扫描", "入库时读路径": "new（切换态）"},
        },
        "status": "有效",
        "created_at": "2026-11-12 09:17:00",
    },
    {
        "id": 3,
        "receipt_no": "REC-20261120-NEW",
        "training_id": 9,
        "session_title": "技艺培训考核（WW/T 0108-2026 新条款首期）",
        "team": "技艺培训二期班5人",
        "assessed_on": "2026-11-20",
        "submitted_at": "2026-11-20 16:00:00",
        "received_at": "2026-11-20 16:00:00",
        "issued_at": "2026-11-20 16:05:00",
        "score": "通过(91分)",
        "result": "通过",
        "order_no": ORDER_NO,
        "adopted_version_code": NEW_CODE,
        "read_path_at_issue": "legacy（迁移单按场次效期解析）",
        "basis_snapshot": _new_basis(),
        "effectiveness_snapshot": {
            "assessed_on": "2026-11-20",
            "new_announced": True,
            "new_effective_date": "2026-11-15",
            "new_effective": True,
            "old_repealed": True,
            "repeal_date": "2026-11-15",
            "note": "考核日晚于实施日，新版已生效、旧版已废止，适用 2026 版全部条款含 5.3。",
        },
        "applicable_clauses": NEW_CLAUSES,
        "judgment": {
            "verdict": "考核完成日 2026-11-20 新版 WW/T 0108-2026 已实施，适用新版条款",
            "new_clauses_required": True,
            "must_not_mark_deficient_on_new_clauses": False,
            "rule_trace": [
                "2026-11-20 >= 实施日 2026-11-15，新版区间命中",
                "旧版废止日 2026-11-15 已过，旧版不再适用",
            ],
        },
        "original_submission": {
            "request_no": "SCORE-20261120-09",
            "channel": "培训考核系统",
            "submitter": "周敏",
            "submitted_at": "2026-11-20 16:00:00",
            "raw": {"场次": "2026版新条款首期", "成绩": "91/通过", "含新条款5.3评分": True},
        },
        "status": "有效",
        "created_at": "2026-11-20 16:05:00",
    },
]

INGESTIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "request_no": "SCORE-20261105-02",
        "order_no": ORDER_NO,
        "training_id": 7,
        "team": "技艺培训一期班6人",
        "assessed_on": "2026-11-04",
        "submitted_at": "2026-11-05 09:30:00",
        "received_at": "2026-11-05 09:30:00",
        "score": "合格",
        "result": "通过",
        "payload": {"source": "馆内培训收件箱", "filename": "SCORE-20261105-02.xlsx"},
        "resolved_version_code": OLD_CODE,
        "rollback_triggered": 0,
        "receipt_no": "REC-20261104-A",
        "ingested_at": "2026-11-05 09:32:00",
    },
    {
        "id": 2,
        "request_no": "SCORE-20261112-07",
        "order_no": ORDER_NO,
        "training_id": 6,
        "team": "青铜修复旧班组8人",
        "assessed_on": "2026-11-11",
        "submitted_at": "2026-11-12 09:15:00",
        "received_at": "2026-11-12 09:15:00",
        "score": "87",
        "result": "通过",
        "payload": {
            "source": "旧班组纸质成绩册补录",
            "late_days": 1,
            "assessment_completed_at": "2026-11-11",
            "attached_evidence": ["2018版评分表签字件扫描"],
        },
        "resolved_version_code": OLD_CODE,
        "rollback_triggered": 1,
        "receipt_no": "REC-20261112-OLD",
        "ingested_at": "2026-11-12 09:15:00",
    },
]

REPEAL_MATERIALS: list[dict[str, Any]] = [
    {
        "id": 1,
        "material_no": "RM-2026-001",
        "order_no": ORDER_NO,
        "version_code": OLD_CODE,
        "title": "关于废止《文物修复技艺培训考核规范（2018版）》的通知及馆内旧版条款清退清单",
        "submitted_at": "2026-11-05 16:20:00",
        "submitter": "周敏（标准管理员）",
        "evidence_ref": "evidence/repeal/WW-T-0108-2018-废止通知.pdf",
        "confirm_status": "已确认",
        "confirmer": "周敏",
        "confirmed_at": "2026-11-06 15:00:00",
        "confirm_note": "原件已人工核验，废止范围与替代版本 WW/T 0108-2026 的实施安排一致；"
                        "回滚不影响本材料按原提交找回。",
        "original_submission": {
            "material_no": "RM-2026-001",
            "files": ["WW-T-0108-2018-废止通知.pdf", "旧版条款清退清单.xlsx"],
            "submitted_at": "2026-11-05 16:20:00",
            "submitter": "周敏",
            "note": "切换当日下午按原渠道提交的废止材料",
        },
    },
    {
        "id": 2,
        "material_no": "RM-2026-002",
        "order_no": ORDER_NO,
        "version_code": OLD_CODE,
        "title": "旧版考核评分表回收登记（待人工确认）",
        "submitted_at": "2026-11-10 11:00:00",
        "submitter": "培训登记岗",
        "evidence_ref": "evidence/repeal/旧版评分表回收登记.xlsx",
        "confirm_status": "待确认",
        "confirmer": "",
        "confirmed_at": "",
        "confirm_note": "",
        "original_submission": {
            "material_no": "RM-2026-002",
            "files": ["旧版评分表回收登记.xlsx"],
            "submitted_at": "2026-11-10 11:00:00",
            "submitter": "培训登记岗",
        },
    },
]

EVENTS: list[dict[str, Any]] = [
    {"id": 1, "event_no": "EV-20261101-01", "order_no": ORDER_NO,
     "type": "ORDER_CREATED", "at": "2026-11-01 09:00:00", "actor": "周敏",
     "from_path": "", "to_path": "", "reason": "提出标准效期迁移单，迁移存量标准日期",
     "ref_type": "migration_order", "ref_no": ORDER_NO,
     "detail": {"scope": FAMILY, "old": OLD_CODE, "new": NEW_CODE}},
    {"id": 2, "event_no": "EV-20261105-01", "order_no": ORDER_NO,
     "type": "ANNOUNCED", "at": "2026-11-05 08:30:00", "actor": "周敏",
     "from_path": "", "to_path": "",
     "reason": "馆内公告 WW/T 0108-2026 新条款（公告5日），明确正式实施日 2026-11-15",
     "ref_type": "standard_version", "ref_no": NEW_CODE,
     "detail": {"museum_notice_date": "2026-11-05", "effective_date": "2026-11-15",
                "principle": "公告不等于生效"}},
    {"id": 3, "event_no": "EV-20261105-02", "order_no": ORDER_NO,
     "type": "RECEIVED_ASSESSMENT", "at": "2026-11-05 09:30:00", "actor": "培训登记岗",
     "from_path": "", "to_path": "",
     "reason": "切换前已收件考核成绩 SCORE-20261105-02，回执 REC-20261104-A",
     "ref_type": "receipt", "ref_no": "REC-20261104-A",
     "detail": {"request_no": "SCORE-20261105-02", "assessed_on": "2026-11-04"}},
    {"id": 4, "event_no": "EV-20261105-03", "order_no": ORDER_NO,
     "type": "SWITCH", "at": "2026-11-05 10:00:00", "actor": "周敏（迁移管理员）",
     "from_path": "legacy", "to_path": "new",
     "reason": "按迁移单“公告5日”时刻表切换到 2026 版新版读取路径",
     "ref_type": "migration_order", "ref_no": ORDER_NO,
     "detail": {"switch_basis": "museum_notice_date=2026-11-05", "target": NEW_CODE}},
    {"id": 5, "event_no": "EV-20261106-01", "order_no": ORDER_NO,
     "type": "REPEAL_CONFIRMED", "at": "2026-11-06 15:00:00", "actor": "周敏",
     "from_path": "", "to_path": "",
     "reason": "人工确认废止材料 RM-2026-001（旧版废止通知与清退清单）",
     "ref_type": "repeal_material", "ref_no": "RM-2026-001",
     "detail": {"confirmer": "周敏", "version_code": OLD_CODE}},
    {"id": 6, "event_no": "EV-20261112-01", "order_no": ORDER_NO,
     "type": "LATE_SCORE_INGEST", "at": "2026-11-12 09:15:00", "actor": "入库守卫",
     "from_path": "new", "to_path": "new",
     "reason": "晚到的12日成绩请求 SCORE-20261112-07 入库（旧班组11-11考核、晚一天提交）",
     "ref_type": "score_request", "ref_no": "SCORE-20261112-07",
     "detail": {"assessed_on": "2026-11-11", "new_effective_date": "2026-11-15",
                "resolved_version": OLD_CODE, "guard": "考核日早于实施日且读路径在新版"}},
    {"id": 7, "event_no": "EV-20261112-02", "order_no": ORDER_NO,
     "type": "ROLLBACK", "at": "2026-11-12 09:16:00", "actor": "迁移守卫（自动）",
     "from_path": "new", "to_path": "legacy",
     "reason": "晚到12日成绩入库触发回滚：恢复旧版读取路径，防止按未生效新条款误判旧班组",
     "ref_type": "score_request", "ref_no": "SCORE-20261112-07",
     "detail": {"trigger": "late_score_ingest", "preserved": [
         "REC-20261104-A", "REC-20261112-OLD", "RM-2026-001"]}},
    {"id": 8, "event_no": "EV-20261112-03", "order_no": ORDER_NO,
     "type": "RECEIPT_ISSUED", "at": "2026-11-12 09:17:00", "actor": "迁移服务",
     "from_path": "", "to_path": "",
     "reason": "按实际采用且确已生效的 WW/T 0108-2018 归档旧班组回执",
     "ref_type": "receipt", "ref_no": "REC-20261112-OLD",
     "detail": {"adopted_version": OLD_CODE, "snapshot_kept": True}},
    {"id": 9, "event_no": "EV-20261115-01", "order_no": ORDER_NO,
     "type": "EFFECTIVE", "at": "2026-11-15 00:00:00", "actor": "标准时效引擎",
     "from_path": "", "to_path": "",
     "reason": "WW/T 0108-2026 正式实施（实施15日），WW/T 0108-2018 同日废止",
     "ref_type": "standard_version", "ref_no": NEW_CODE,
     "detail": {"effective_date": "2026-11-15", "repeal_date_of_old": "2026-11-15"}},
    {"id": 10, "event_no": "EV-20261120-01", "order_no": ORDER_NO,
     "type": "RECEIPT_ISSUED", "at": "2026-11-20 16:05:00", "actor": "周敏",
     "from_path": "", "to_path": "",
     "reason": "新条款首期考核按 WW/T 0108-2026 出具回执 REC-20261120-NEW",
     "ref_type": "receipt", "ref_no": "REC-20261120-NEW",
     "detail": {"adopted_version": NEW_CODE, "new_clauses_required": True}},
]

RETRAINS: list[dict[str, Any]] = [
    {
        "id": 1,
        "task_no": "RT-2026-001",
        "training_id": 8,
        "order_no": ORDER_NO,
        "receipt_no": "REC-20261112-OLD",
        "version_code": OLD_CODE,
        "clause": "2018-4.2",
        "reason": "旧班组学员马晓军原考核 2018-4.2（BTA封护单项）未达标，"
                  "按考核当时已生效的 2018 版安排补训；2026 版新条款不溯及该场考核。",
        "status": "待补训",
        "created_at": "2026-11-13 10:00:00",
    },
]


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)
