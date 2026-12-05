"""技艺培训领域服务：字段、状态和动作来自业务配置。

在通用骨架之上，``考核评分`` 与 ``安排补训`` 会先经过标准效期迁移单核对：
按该场考核的实际完成日追到当时确已生效的标准版本，固化培训回执与标准依据
快照；公告已发布但实施日未到的场次，仍适用旧版，不认定为欠新条款。
与迁移单无关的培训记录保持基类通用行为，兼容旧证据。
"""
from __future__ import annotations

from typing import Any

from app.migration.service import MigrationError, migration_service
from app.services.base import BaseModuleService
from app.store import store


class SkillTrainingService(BaseModuleService):
    MODULE = "skill_training"
    ENTITY = "培训记录"
    OPERATION_TERM = "组织培训"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "培训主题", "培训对象", "培训讲师", "培训内容", "培训时长", "考核结果",
        "培训日期", "备注说明",
        # 标准效期迁移留痕字段（旧记录缺省为空，不影响既有列表与导出）
        "考核完成日期", "提交日期", "成绩请求编号", "迁移单编号", "采用标准版本",
        "回执编号", "补训依据版本",
    ]
    REQUIRED_FIELDS = ["培训主题", "培训对象", "培训讲师"]
    STATUS_ORDER = ["待培训", "培训中", "已完成", "考核通过", "需补训"]
    ACTION_RULES = {"组织培训": "培训中", "开展培训": "已完成", "考核评分": "考核通过", "安排补训": "需补训"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "考核评分":
            return self._assess_with_migration(entry_id)
        if action == "安排补训":
            return self._retrain_with_migration(entry_id)
        return super().run_action(entry_id, action)

    def _linked_to_migration(self, entry: dict[str, Any]) -> bool:
        if str(entry.get("迁移单编号") or "").strip():
            return True
        code = str(entry.get("采用标准版本") or "").strip()
        return bool(code and migration_service.get_version(code))

    def _assess_with_migration(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        # 未关联迁移域的旧培训记录：走通用状态流转，保持兼容。
        if not self._linked_to_migration(entry):
            return super().run_action(entry_id, "考核评分")
        try:
            result = migration_service.complete_assessment(
                entry_id, actor="技艺培训工作台·考核评分")
        except MigrationError as exc:
            return None, str(exc)
        row = store.find(self.MODULE, entry_id)
        return row, f"{self.ENTITY}已考核评分；{result['message']}"

    def _retrain_with_migration(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if not self._linked_to_migration(entry):
            return super().run_action(entry_id, "安排补训")
        try:
            result = migration_service.arrange_retrain(
                entry_id, actor="技艺培训工作台·安排补训")
        except MigrationError as exc:
            return None, str(exc)
        row = store.find(self.MODULE, entry_id)
        return row, f"{self.ENTITY}已安排补训；{result['message']}"
