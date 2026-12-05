"""标准效期迁移的纯日期规则层。

这里只做与存储、HTTP 无关的时间判断，核心原则只有一条：

**公告与生效分开判断。** 公告（含馆内公告）只代表新条款被公开/知悉，
不代表标准已经生效；某一场考核可适用哪一版条款，只取决于该场考核
实际完成日落在哪个版本的 ``[实施日, 废止日)`` 有效区间内。

日期一律使用 ``YYYY-MM-DD`` 字符串（也兼容带时间的 ISO 字符串，取前 10 位）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterable

# 版本生命周期阶段
PHASE_BEFORE_ANNOUNCE = "公告前"
PHASE_ANNOUNCED_NOT_EFFECTIVE = "已公告未实施"
PHASE_EFFECTIVE = "现行有效"
PHASE_REPEALED = "已废止"

# 培训段划分（迁移单上用来回答“三个日期分别作用于哪段培训”）
SEGMENT_BEFORE_NOTICE = "公告前培训段"
SEGMENT_NOTICE_TO_EFFECTIVE = "公告至实施前培训段（已公告·未生效）"
SEGMENT_AFTER_EFFECTIVE = "实施后培训段（新版生效·旧版废止）"


def parse_day(value: Any) -> date | None:
    """把 ``YYYY-MM-DD`` / ``YYYY-MM-DD HH:MM`` / ISO 时间解析成 date；空值返回 None。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text or text in ("-", "待定", "无"):
        return None
    head = text.replace("T", " ")[:10]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(head, fmt).date()
        except ValueError:
            continue
    return None


def parse_dt(value: Any) -> datetime | None:
    """解析事件时间，兼容 ``YYYY-MM-DD HH:MM`` 与 ISO。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[: len(fmt) + (2 if "%S" in fmt else 0)].strip()
                                     if "%H" in fmt else text[:10], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None


def add_days(day: date | str | None, offset: int) -> date | None:
    base = parse_day(day)
    return base + timedelta(days=offset) if base else None


@dataclass(frozen=True)
class VersionWindow:
    """一个标准版本的三段日期窗口与条款。"""

    version_code: str
    family_code: str
    name: str
    effective_date: str | None = None
    publish_date: str | None = None          # 官方发布/公告日
    museum_notice_date: str | None = None    # 馆内公告日（可能早于实施日）
    repeal_date: str | None = None           # 旧版废止日；新版为空
    replaces: str | None = None
    version_label: str = ""
    publisher: str = ""
    clauses: list[dict[str, Any]] = field(default_factory=list)
    id: int | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "VersionWindow":
        clauses = row.get("clauses")
        if clauses is None:
            import json

            raw = row.get("clauses_json") or "[]"
            try:
                clauses = json.loads(raw)
            except (TypeError, ValueError):
                clauses = []
        return cls(
            id=row.get("id"),
            version_code=str(row.get("version_code", "")),
            family_code=str(row.get("family_code", "")),
            name=str(row.get("name", "")),
            effective_date=row.get("effective_date") or None,
            publish_date=row.get("publish_date") or None,
            museum_notice_date=row.get("museum_notice_date") or None,
            repeal_date=row.get("repeal_date") or None,
            replaces=row.get("replaces") or None,
            version_label=row.get("version_label") or "",
            publisher=row.get("publisher") or "",
            clauses=list(clauses or []),
        )

    # ── 日期判断 ───────────────────────────────────────────────────
    def notice_day(self) -> date | None:
        """馆内公告优先，缺省回退官方发布日。"""
        return parse_day(self.museum_notice_date) or parse_day(self.publish_date)

    def effective_day(self) -> date | None:
        return parse_day(self.effective_date)

    def repeal_day(self) -> date | None:
        return parse_day(self.repeal_date)

    def announced_on(self, day: date) -> bool:
        notice = self.notice_day()
        return notice is not None and day >= notice

    def effective_on_or_before(self, day: date) -> bool:
        eff = self.effective_day()
        return eff is not None and day >= eff

    def repealed_on(self, day: date) -> bool:
        rep = self.repeal_day()
        return rep is not None and day >= rep

    def phase_on(self, day: date) -> str:
        """该版本在某一天所处的生命周期阶段。"""
        if self.repealed_on(day):
            return PHASE_REPEALED
        if self.effective_on_or_before(day):
            return PHASE_EFFECTIVE
        if self.announced_on(day):
            return PHASE_ANNOUNCED_NOT_EFFECTIVE
        return PHASE_BEFORE_ANNOUNCE

    def applies_on(self, day: date) -> bool:
        """考核完成日 ``day`` 是否落在本版本的有效适用区间。

        区间为 ``[实施日, 废止日)``：实施当日起适用；废止当日起不再适用
        （废止通常与替代新版的实施同日）。公告不参与适用判断。
        """
        if not self.effective_on_or_before(day):
            return False
        rep = self.repeal_day()
        if rep is not None and day >= rep:
            return False
        return True

    def basis_snapshot(self) -> dict[str, Any]:
        """回执上永久保留的“当时采用的标准依据 + 原生效信息”。"""
        return {
            "version_code": self.version_code,
            "family_code": self.family_code,
            "name": self.name,
            "version_label": self.version_label,
            "publisher": self.publisher,
            "publish_date": self.publish_date,
            "museum_notice_date": self.museum_notice_date,
            "announce_date": self.museum_notice_date or self.publish_date,
            "effective_date": self.effective_date,
            "repeal_date": self.repeal_date,
            "replaces": self.replaces,
            "clauses": self.clauses,
        }


def select_applicable(
    versions: Iterable[VersionWindow],
    day: date | str,
    family_code: str | None = None,
) -> VersionWindow | None:
    """选出考核完成日当天真正“已生效且未废止”的版本。

    同一标准族存在多个版本时，取适用区间内实施日最晚的那一版（即最新适用版）。
    """
    target = parse_day(day)
    if target is None:
        return None
    candidates = [
        v for v in versions
        if v.applies_on(target) and (family_code is None or v.family_code == family_code)
    ]
    if not candidates:
        return None
    return sorted(candidates, key=lambda v: v.effective_day() or date.min)[-1]


def segment_for(day: date | str, order: "MigrationOrderLike") -> str:
    """按迁移单上的公告日 / 实施日把培训场次归入三段之一。"""
    target = parse_day(day)
    notice = parse_day(getattr(order, "announce_date", None))
    effective = parse_day(getattr(order, "effective_date", None))
    if target is None:
        return SEGMENT_BEFORE_NOTICE
    if effective is not None and target >= effective:
        return SEGMENT_AFTER_EFFECTIVE
    if notice is not None and target >= notice:
        return SEGMENT_NOTICE_TO_EFFECTIVE
    return SEGMENT_BEFORE_NOTICE


class MigrationOrderLike:
    """segment_for 需要的最小迁移单结构（repository 行可直接适配）。"""

    def __init__(self, announce_date: str | None, effective_date: str | None):
        self.announce_date = announce_date
        self.effective_date = effective_date


def verify_session(
    versions: Iterable[VersionWindow],
    *,
    assessed_on: date | str,
    family_code: str | None = None,
    order_no: str | None = None,
    order_announce_date: str | None = None,
    order_effective_date: str | None = None,
    current_read_path: str | None = None,
) -> dict[str, Any]:
    """对一场考核做标准效期核对，返回可直接落回执/接口的判定结果。

    关键结论 ``new_clauses_required`` 只由“考核完成日是否已到新版实施日”决定，
    与公告时间、提交时间、当前读取路径均无关。
    """
    day = parse_day(assessed_on)
    windows = list(versions)
    family = family_code or (windows[0].family_code if windows else None)
    adopted = select_applicable(windows, day, family) if day else None

    family_versions = [v for v in windows if family is None or v.family_code == family]
    new_version = next(
        (v for v in family_versions if v.replaces and (
            adopted is None or v.version_code != adopted.version_code)),
        None,
    )
    # 迁移单明确指定的新版优先：实施日最晚且替代旧版的那一版。
    replacing = [v for v in family_versions if v.replaces]
    if replacing:
        new_version = sorted(replacing, key=lambda v: v.effective_day() or date.min)[-1]
    old_version = next(
        (v for v in family_versions
         if new_version is not None and v.version_code == new_version.replaces),
        adopted,
    ) if new_version else adopted

    announced_but_not_effective = bool(
        new_version and day and new_version.announced_on(day)
        and not new_version.effective_on_or_before(day)
    )
    new_in_force = bool(new_version and day and new_version.applies_on(day))

    if adopted is None:
        verdict = "无已生效版本可适用：需人工核对标准依据（旧证据兼容登记）"
        clause_titles: list[dict[str, Any]] = []
        is_deficient_new = False
    else:
        clause_titles = list(adopted.clauses)
        if new_version and adopted.version_code == new_version.version_code:
            verdict = f"考核完成日 {day} 新版 {adopted.version_code} 已实施，适用新版条款"
        elif announced_but_not_effective:
            verdict = (
                f"考核完成日 {day} 时新版 {new_version.version_code} 已公告"
                f"（馆内公告 {new_version.museum_notice_date or new_version.publish_date}）"
                f"但实施日 {new_version.effective_date} 尚未到达；"
                f"本场考核仍适用 {adopted.version_code}，不得按新条款认定欠训"
            )
            is_deficient_new = False
        else:
            verdict = f"考核完成日 {day} 适用 {adopted.version_code}（实施日 {adopted.effective_date}）"
            is_deficient_new = False

    order_like = MigrationOrderLike(
        order_announce_date or (new_version.museum_notice_date or new_version.publish_date
                                if new_version else None),
        order_effective_date or (new_version.effective_date if new_version else None),
    )
    segment = segment_for(day, order_like) if day else None

    # 读取路径与真实适用版本不一致时，给出回滚守卫信号（仅“新路径 + 旧场次”危险方向）。
    path_mismatch = None
    rollback_guard = False
    if current_read_path == "new" and adopted is not None and new_version is not None:
        if adopted.version_code != new_version.version_code and not new_in_force:
            path_mismatch = {
                "read_path": "new",
                "resolved_version": adopted.version_code,
                "new_version": new_version.version_code,
                "reason": "当前读取路径指向尚未实施的新版，而该场考核完成于新版实施日之前",
            }
            rollback_guard = True

    return {
        "order_no": order_no,
        "family_code": family,
        "assessed_on": day.isoformat() if day else assessed_on,
        "segment": segment,
        "announcement_and_effectiveness_separated": True,
        "new_version": new_version.basis_snapshot() if new_version else None,
        "old_version": old_version.basis_snapshot() if old_version else None,
        "adopted_version": adopted.basis_snapshot() if adopted else None,
        "adopted_version_code": adopted.version_code if adopted else None,
        "applicable_clauses": clause_titles,
        "new_clauses_required": bool(
            new_version and day and new_version.applies_on(day)
            and adopted is not None and adopted.version_code == new_version.version_code
        ),
        "announced_but_not_effective": announced_but_not_effective,
        "must_not_mark_deficient_on_new_clauses": bool(
            announced_but_not_effective or (adopted is not None and new_version
                                           and adopted.version_code != new_version.version_code)
        ),
        "current_read_path": current_read_path,
        "path_mismatch": path_mismatch,
        "rollback_guard": rollback_guard,
        "verdict": verdict,
        "rule_trace": [
            f"解析考核完成日 assessed_on={day.isoformat() if day else assessed_on}",
            f"公告判断：新版公告日="
            f"{(new_version.museum_notice_date or new_version.publish_date) if new_version else None}"
            f"，当日已公告={bool(new_version and day and new_version.announced_on(day))}",
            f"生效判断：新版实施日={new_version.effective_date if new_version else None}，"
            f"当日已生效={new_in_force}",
            f"区间适用：[实施日, 废止日) 命中版本="
            f"{adopted.version_code if adopted else None}",
            "结论：公告不提前产生适用力，按考核完成日追到实际确已生效的版本",
        ],
    }


def switch_schedule(
    announce_date: date | str | None,
    *,
    announce_offset_days: int = 0,
    effective_date: date | str | None = None,
    effective_offset_days: int = 0,
) -> dict[str, str | None]:
    """计算迁移单的两个数据切换里程碑。

    - 公告切换点 = 公告日 + ``announce_offset_days``（题目场景为公告当日/第5日口径）；
    - 实施切换点 = 实施日 + ``effective_offset_days``。
    """
    announce = parse_day(announce_date)
    effective = parse_day(effective_date)
    return {
        "announce_milestone": (announce + timedelta(days=announce_offset_days)).isoformat()
        if announce else None,
        "effective_milestone": (effective + timedelta(days=effective_offset_days)).isoformat()
        if effective else None,
        "announce_offset_days": str(announce_offset_days),
        "effective_offset_days": str(effective_offset_days),
    }
