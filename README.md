# 文物修复保护档案系统

文物修复师、检测分析师和保护规划师共同管理可移动文物的检测评估、修复方案和预防性保护记录，核验修复效果后按年度汇总保护成果报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/MigrationView.vue      标准效期迁移中心
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装（含 migration.ts）
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/migration.py 标准效期迁移专用接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   ├── app/migration/           效期规则 / 仓库 / 工作流 / canonical 场景
│   ├── tests/test_migration.py  迁移域端到端测试（pytest + TestClient）
│   ├── scripts/e2e_live_check.py 对运行中服务的场景走查脚本
│   └── app/store.py          sqlite 数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

### 测试

```bash
cd backend
.venv/bin/pip install -r requirements-dev.txt   # pytest、httpx
.venv/bin/python -m pytest tests/ -q             # 26 项迁移域测试
# 或在仓库根目录：make test-backend
```

对已启动的服务做完整场景走查：

```bash
cd backend && .venv/bin/python scripts/e2e_live_check.py http://127.0.0.1:8000
```

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 文物登记 | `artifact_register` | 藏品档案 | 藏品编号、藏品名称、年代 |
| 病害评估 | `damage_assess` | 评估记录 | 关联藏品、病害类型、病害程度 |
| 材料分析 | `material_analysis` | 分析报告 | 分析样品、分析方法、成分结果 |
| 修复方案 | `restore_plan` | 方案文档 | 关联藏品、修复目标、修复工艺 |
| 修复实施 | `restore_process` | 实施记录 | 关联方案、操作步骤、使用材料 |
| 修复验收 | `restore_accept` | 验收记录 | 关联方案、验收项目、验收标准 |
| 环境监控 | `env_monitor` | 环境记录 | 监测区域、温度、湿度 |
| 虫霉防治 | `pest_control` | 防治记录 | 监测区域、虫害种类、霉变程度 |
| 展览筹划 | `exhibit_plan` | 展览项目 | 展览名称、展览主题、借展文物 |
| 外借管理 | `loan_out` | 借展档案 | 藏品编号、借用单位、借展项目 |
| 运输记录 | `transport_record` | 运输档案 | 运输任务、文物清单、运输方式 |
| 保险管理 | `insurance_policy` | 保单档案 | 关联文物、保险公司、保险金额 |
| 数字化项目 | `digitize_project` | 采集任务 | 关联藏品、采集方式、分辨率 |
| 技艺培训 | `skill_training` | 培训记录 | 培训主题、培训对象、培训讲师（含效期迁移留痕字段） |
| 学术成果 | `research_pub` | 研究成果 | 成果标题、研究领域、作者 |
| 年度报告 | `annual_report` | 保护年报 | 报告年份、保护项目、完成数量 |
| 设备校准 | `equipment_calib` | 计量档案 | 设备名称、设备型号、校准参数 |
| 标准管理 | `standard_reg` | 标准文献 | 标准编号、标准名称、发布机构 |

## 标准效期迁移（存量日期迁移单）

针对“标准存量日期迁移”新增的独立领域，入口在前端左侧导航
**标准效期迁移**（路由 `/standard-migration`），后端前缀
`/api/standard-migration`（同时等价挂载 `/api/standard_migration` 与 `/api/migration`）。

### 核心规则

1. **公告与生效分开判断。** 公告（含馆内公告）只表示新条款被公开/知悉，
   不产生适用力；一场考核适用哪一版条款，只看**考核实际完成日**是否落在
   该版本的有效区间 `[实施日, 废止日)` 内，与公告时间、提交时间、当前读取路径无关。
2. **旧证据兼容。** 已完成培训的回执是只读证据，永久保存当时采用的标准依据
   快照（编号、名称、公告/实施/废止日期、条款）与原生效信息、原始提交内容；
   旧的 `standard_reg` 记录与未关联迁移单的培训动作仍走通用骨架。
3. **切换与回滚只动读取路径和台账。** 回滚不删除、不改写切换时已收件的考核
   回执和经人确认的废止材料；这些证据可按原提交、按关联标准版本查回。
4. **完成考核 / 安排补训都先核对迁移单。** 技艺培训工作台的「考核评分」
   「安排补训」动作会调用同一套核对逻辑，把适用版本与回执编号写回培训记录；
   补训依据的是原考核场次当时确已生效的版本，新条款不溯及历史场次。

### Canonical 场景（2026-11，启动即播种，可 `POST /scenario/reset` 重置）

| 日期 | 事件 | 作用的培训段 |
| --- | --- | --- |
| 2026-11-05（公告5日） | 馆内公告 `WW/T 0108-2026` 新条款；09:30 场次 REC-20261104-A 成绩收件；10:00 按迁移单切换新版读取路径 | 公告前段：培训 #7（考核完成 11-04）适用 `WW/T 0108-2018` |
| 2026-11-06 | 旧版废止材料 `RM-2026-001` 经周敏人工确认 | 证据保全对象 |
| 2026-11-11 | 旧班组（培训 #6）完成考核，适用当时已生效的 2018 版全部条款 | 公告至实施前段：已公告、未生效，**不认定欠新条款** |
| 2026-11-12（12日成绩） | 旧班组晚一天提交的成绩请求 `SCORE-20261112-07` 入库；守卫发现考核日早于实施日且读路径在新版，**自动触发回滚**；回执 `REC-20261112-OLD` 按 2018 版固化；培训 #8 据此安排 `2018-4.2` 补训 | 同段历史考核与待补训 |
| 2026-11-15（实施15日） | `WW/T 0108-2026` 正式实施，`WW/T 0108-2018` 同日废止 | 实施后段：培训 #9（11-20 考核）适用 2026 版含新条款 `2026-5.3`，回执 `REC-20261120-NEW` |

场景总览接口 `GET /api/standard-migration/scenario` 返回 9 项自动判定，
全部通过即说明上述口径在数据与接口上一致。

### 主要接口

| 方法与路径 | 作用 |
| --- | --- |
| `GET /scenario` / `POST /scenario/reset` | canonical 场景总览（检查项/时间线/证据包）/ 重置播种 |
| `GET /orders`、`POST /orders`、`GET /orders/{ref}` | 迁移单列表、建单（可带版本）、详情（含三段培训映射） |
| `POST /orders/{ref}/switch`、`POST /orders/{ref}/rollback` | 读取路径切换 / 回滚（写台账，不动证据） |
| `GET /versions`、`POST /versions`、`GET /versions/{code}` | 标准版本三段日期与条款 |
| `GET /verify?training_id=` 或 `&date=` | 一场考核的效期核对（采用版本、是否要求新条款、回滚守卫、规则轨迹） |
| `POST /sessions/assess`、`POST /sessions/retrain` | 迁移单核对下完成考核出回执 / 安排补训 |
| `GET /receipts?version_code=&training_id=`、`GET /receipts/{no}` | 回执列表（按关联版本查回）/ 回执完整快照 |
| `POST /scores/ingest` | 晚到成绩入库：幂等；危险方向（新路径+旧场次）自动回滚并出历史版本回执 |
| `GET /events` | 切换/回滚/入库/确认等事件台账 |
| `GET /repeal-materials`、`POST /repeal-materials/{id}/confirm` | 废止材料与人工确认 |
| `GET /evidence/recover` | 回滚后证据找回包（已收件考核 + 已确认废止材料 + 检查项） |
| `GET /retrains` | 待补训记录（含旧状态记录兼容） |
| `GET /{order_ref}`、`POST /{order_ref}/actions` | 资源风格兼容别名（动作名：`切换新版读取路径` / `回滚`） |

前端迁移中心页面提供：9 项判定看板、里程碑时间线、场次核对器（可重开考核页）、
回执版本筛选与快照弹窗、切换/回滚控制台、晚到成绩入库演练、事件台账、
废止材料人工确认与回滚证据核对。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断；
  迁移域的时间规则集中在 `app/migration/validity.py`，工作流在 `app/migration/service.py`。
