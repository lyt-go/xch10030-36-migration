#!/usr/bin/env python3
"""对运行中的后端做标准效期迁移场景的端到端走查（仅用标准库 urllib）。

用法：.venv/bin/python scripts/e2e_live_check.py [base_url]
默认 http://127.0.0.1:8011。会先调用 /scenario/reset 恢复 canonical 数据，
然后演示“切换新版路径 → 晚到12日成绩入库触发回滚 → 证据仍可找回”的完整链路。
"""
from __future__ import annotations

import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8011"


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{BASE}{path}", data=data, method=method,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check(name: str, condition: bool, detail: str = "") -> None:
    print(("PASS" if condition else "FAIL"), "-", name, detail)
    if not condition:
        raise SystemExit(f"断言失败：{name} {detail}")


def main() -> None:
    ov = call("POST", "/api/standard-migration/scenario/reset")
    check("canonical 场景 9 项检查全过", ov["all_checks_pass"],
          f"{sum(c['pass'] for c in ov['checks'])}/{len(ov['checks'])}")

    v6 = call("GET", "/api/standard-migration/verify?training_id=6")
    check("旧班组(培训6)核对采用 2018 版", v6["adopted_version_code"] == "WW/T 0108-2018")
    check("公告未生效→不要求新条款", v6["new_clauses_required"] is False
          and v6["must_not_mark_deficient_on_new_clauses"] is True)

    # 三个前缀等价
    for prefix in ("/api/standard-migration", "/api/standard_migration", "/api/migration"):
        s = call("GET", f"{prefix}/scenario")
        check(f"前缀可用 {prefix}", s["ok"] is True)

    # 技艺培训工作台动作（种子记录已有关联回执 → 复用）
    act = call("POST", "/api/skill_training/6/actions", {"action": "考核评分"})
    check("技艺培训「考核评分」动作成功", act["ok"] is True, act.get("message", ""))
    check("动作后记录仍为考核通过且回执关联不变",
          act["entry"]["status"] == "考核通过"
          and act["entry"]["回执编号"] == "REC-20261112-OLD")

    # 演练切换 + 晚到成绩触发回滚
    sw = call("POST", "/api/standard-migration/orders/1/switch",
              {"to": "new", "actor": "E2E演练"})
    check("切换到新版读取路径", sw["ok"] and sw["order"]["read_path"] == "new")

    ing = call("POST", "/api/standard-migration/scores/ingest", {
        "request_no": "SCORE-E2E-D12",
        "assessed_on": "2026-11-11",
        "submitted_at": "2026-11-12 10:30:00",
        "team": "E2E旧班组", "score": "86",
        "channel": "e2e 补录",
    })
    check("晚到12日成绩入库成功", ing["ok"] is True, ing.get("message", ""))
    check("入库自动触发回滚", bool(ing["rollback"] and ing["rollback"]["triggered"]))
    check("入库回执按 2018 版快照", ing["receipt"]["adopted_version_code"] == "WW/T 0108-2018")

    order = call("GET", "/api/standard-migration/orders/1")
    check("迁移单读路径已恢复 legacy", order["order"]["read_path"] == "legacy")

    bundle = call("GET", "/api/standard-migration/evidence/recover")
    check("回滚证据包检查全过", bundle["all_checks_pass"])
    nos = {r["receipt_no"] for r in bundle["received_assessments"]}
    check("切换前已收件考核 REC-20261104-A 可按原提交找回", "REC-20261104-A" in nos)
    mats = bundle["confirmed_repeal_materials"]
    check("人工确认废止材料 RM-2026-001 保留",
          any(m["material_no"] == "RM-2026-001" and m["confirmer"] == "周敏" for m in mats))

    old_v = call("GET", "/api/standard-migration/receipts?version_code=WW/T%200108-2018")
    new_v = call("GET", "/api/standard-migration/receipts?version_code=WW/T%200108-2026")
    check("按关联版本查回回执（旧版>=3含演练件，新版1）",
          old_v["total"] >= 3 and new_v["total"] == 1,
          f"old={old_v['total']} new={new_v['total']}")

    # 幂等
    again = call("POST", "/api/standard-migration/scores/ingest",
                 {"request_no": "SCORE-E2E-D12", "assessed_on": "2026-11-11"})
    check("同一成绩请求重复入库幂等", again["duplicate"] is True)

    # 补训核对
    rt = call("POST", "/api/standard-migration/sessions/retrain", {"training_id": 8})
    check("安排补训按旧版条款核对",
          rt.get("ok") is True and rt["task"]["version_code"] == "WW/T 0108-2018",
          json.dumps(rt, ensure_ascii=False)[:200])

    print("\n全部 E2E 断言通过 ✅")


if __name__ == "__main__":
    main()
