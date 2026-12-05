<template>
  <section class="page mig-page" data-testid="migration-page">
    <header class="page-head">
      <div>
        <h2>标准效期迁移中心</h2>
        <p class="page-desc">
          迁移标准存量日期：公告、实施、废止分段作用于培训；公告与生效分开判断，
          回执永久保留考核当时采用的标准依据与原生效信息，切换回滚后证据按原提交与关联版本查回。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="migration-refresh" type="button" :disabled="busy" @click="refreshAll">刷新</button>
        <button class="btn primary" data-testid="migration-reset" type="button" :disabled="busy" @click="resetAll">
          重置 canonical 场景
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text mig-banner" role="alert" data-testid="migration-error">{{ errorMessage }}</p>
    <p v-if="notice" class="mig-notice" role="status" data-testid="migration-notice">{{ notice }}</p>
    <p v-if="loading" class="mig-muted">正在读取迁移单与台账…</p>

    <!-- 总体判定 -->
    <div v-if="scenario" class="mig-check-grid" data-testid="migration-checks">
      <article v-for="check in scenario.checks" :key="check.name"
               class="mig-check-card" :class="{ pass: check.pass, fail: !check.pass }"
               :data-testid="`check-${check.name.slice(0, 8)}`">
        <span class="mig-check-icon">{{ check.pass ? '✓' : '✗' }}</span>
        <span>{{ check.name }}</span>
      </article>
    </div>

    <!-- 迁移单头卡 + 里程碑 -->
    <div v-if="order" class="mig-order-card" data-testid="migration-order-card">
      <div class="mig-order-main">
        <div class="mig-order-title-row">
          <h3>{{ order.order_no }} · {{ order.title }}</h3>
          <span class="mig-badge" :class="order.read_path === 'new' ? 'badge-new' : 'badge-legacy'"
                data-testid="read-path-badge">
            当前读取路径：{{ order.read_path === 'new' ? '新版读取路径（2026版）' : '旧版读取路径（2018版）' }}
          </span>
          <span class="mig-badge badge-status">{{ order.status }}</span>
        </div>
        <p class="mig-muted">{{ order.note }}</p>
        <div class="mig-milestones" data-testid="milestone-timeline">
          <div v-for="m in milestones" :key="m.label" class="mig-milestone" :class="m.kind">
            <span class="mig-milestone-day">{{ m.day }}</span>
            <span class="mig-milestone-label">{{ m.label }}</span>
          </div>
        </div>
        <p class="mig-policy">{{ order.switch_policy?.rule }}</p>
      </div>
      <div class="mig-console">
        <h4>读取路径切换 / 回滚</h4>
        <div class="mig-console-btns">
          <button class="btn primary" data-testid="btn-switch-new" type="button" :disabled="busy"
                  @click="switchPath('new')">切换到新版读取路径</button>
          <button class="btn" data-testid="btn-rollback" type="button" :disabled="busy"
                  @click="rollbackPath">执行回滚（恢复旧版）</button>
        </div>
        <div class="mig-ingest-form" data-testid="late-score-form">
          <h4>晚到成绩请求入库（触发回滚守卫）</h4>
          <div class="mig-form-grid">
            <label><span>请求编号</span><input v-model="ingestForm.request_no" data-testid="ingest-request-no" /></label>
            <label><span>考核完成日</span><input v-model="ingestForm.assessed_on" data-testid="ingest-assessed-on" placeholder="YYYY-MM-DD" /></label>
            <label><span>提交/收件时间</span><input v-model="ingestForm.submitted_at" data-testid="ingest-submitted-at" /></label>
            <label><span>成绩</span><input v-model="ingestForm.score" data-testid="ingest-score" /></label>
            <label><span>班组</span><input v-model="ingestForm.team" data-testid="ingest-team" /></label>
          </div>
          <button class="btn primary" data-testid="btn-ingest-late" type="button" :disabled="busy" @click="submitIngest">
            入库并核对适用条款
          </button>
          <div v-if="ingestResult" class="mig-ingest-result" :class="{ triggered: ingestResult.rollback?.triggered }"
               data-testid="ingest-result">
            <p>{{ ingestResult.message }}</p>
            <p v-if="ingestResult.verdict">
              适用版本：<strong>{{ ingestResult.verdict.adopted_version_code }}</strong>
              ｜新条款要求：{{ ingestResult.verdict.new_clauses_required ? '是' : '否' }}
              <template v-if="ingestResult.rollback?.triggered">｜<strong>已自动回滚</strong></template>
              <template v-if="ingestResult.duplicate">｜重复请求，按原记录找回</template>
            </p>
          </div>
        </div>
      </div>
    </div>

    <!-- 重新打开考核页：核对真实历史标准 -->
    <section class="mig-panel" data-testid="assessment-verify-panel">
      <header class="mig-panel-head">
        <h3>技艺培训考核页 · 真实采用历史标准核对</h3>
        <p class="mig-muted">选择一场培训/考核，用迁移单核对该场可适用的条款，并追到实际采用、确已生效的版本。</p>
      </header>
      <div class="mig-verify-bar">
        <select v-model="selectedTrainingId" data-testid="verify-session-select" @change="runVerifyTraining">
          <option value="">— 选择技艺培训场次 —</option>
          <option v-for="t in trainings" :key="String(t.id)" :value="t.id">
            #{{ t.id }} {{ t['培训主题'] }}（{{ t['考核完成日期'] || t['培训日期'] || '日期待补' }}｜{{ t.status }}）
          </option>
        </select>
        <input v-model="verifyDate" data-testid="verify-date" placeholder="或输入考核完成日 YYYY-MM-DD" />
        <button class="btn primary" data-testid="btn-verify-date" type="button" @click="runVerifyDate">按日期核对</button>
        <button v-if="selectedTrainingId" class="btn" data-testid="btn-arrange-retrain" type="button"
                @click="arrangeRetrain(Number(selectedTrainingId))">为该场安排补训核对</button>
      </div>

      <div v-if="verify" class="mig-verdict" :class="verify.new_clauses_required ? 'verdict-new' : 'verdict-old'"
           data-testid="verify-result">
        <div class="mig-verdict-banner">
          <strong>核对结论：</strong>{{ verify.verdict }}
        </div>
        <div class="mig-verdict-grid">
          <div class="mig-verdict-item">
            <span>实际采用版本</span>
            <strong data-testid="verify-adopted">{{ verify.adopted_version_code || '无' }}</strong>
          </div>
          <div class="mig-verdict-item">
            <span>培训段</span><strong>{{ verify.segment || '—' }}</strong>
          </div>
          <div class="mig-verdict-item">
            <span>新版公告日 / 实施日</span>
            <strong>{{ verify.new_version?.museum_notice_date || verify.new_version?.publish_date || '—' }}
              / {{ verify.new_version?.effective_date || '—' }}</strong>
          </div>
          <div class="mig-verdict-item">
            <span>是否要求新条款</span>
            <strong data-testid="verify-new-required">{{ verify.new_clauses_required ? '是（新版已生效）' : '否（公告不等于生效）' }}</strong>
          </div>
          <div class="mig-verdict-item">
            <span>是否应认定欠新条款</span>
            <strong>{{ verify.must_not_mark_deficient_on_new_clauses ? '否，不得认定' : '按效期正常判定' }}</strong>
          </div>
          <div class="mig-verdict-item">
            <span>当前读取路径</span><strong>{{ verify.current_read_path || '—' }}</strong>
          </div>
        </div>
        <div class="mig-clause-list">
          <span class="mig-muted">该场适用条款：</span>
          <span v-for="c in verify.applicable_clauses" :key="c.clause_id" class="mig-clause-chip">
            {{ c.clause_id }} {{ c.title }}
          </span>
          <span v-if="!verify.applicable_clauses?.length" class="mig-muted">无已生效版本条款，转人工核对旧证据</span>
        </div>
        <ol class="mig-rule-trace" data-testid="verify-rule-trace">
          <li v-for="(line, i) in verify.rule_trace" :key="i">{{ line }}</li>
        </ol>
        <div v-if="verify.training" class="mig-training-brief">
          关联培训记录 #{{ verify.training.id }}：{{ verify.training['培训主题'] }}｜
          回执 {{ verify.training['回执编号'] || '尚未出具' }}｜
          已留痕版本 {{ verify.training['采用标准版本'] || '—' }}
        </div>
      </div>
      <p v-else class="mig-muted">尚未核对：请选择场次或输入考核完成日。</p>
    </section>

    <!-- 三段培训映射 -->
    <section v-if="segments.length" class="mig-panel" data-testid="segments-panel">
      <header class="mig-panel-head"><h3>公告 / 实施 / 废止分别作用于哪段培训</h3></header>
      <div class="mig-segment-grid">
        <article v-for="seg in segments" :key="seg.segment" class="mig-segment-card">
          <h4>{{ seg.segment }}</h4>
          <table class="data-table">
            <thead><tr><th>回执</th><th>考核完成日</th><th>采用版本</th><th>新条款</th></tr></thead>
            <tbody>
              <tr v-for="s in seg.sessions" :key="s.receipt_no" :data-testid="`segment-row-${s.receipt_no}`">
                <td><button class="link" type="button" @click="openReceipt(s.receipt_no)">{{ s.receipt_no }}</button></td>
                <td>{{ s.assessed_on }}</td>
                <td>{{ s.adopted_version_code }}</td>
                <td>{{ s.new_clauses_required ? '适用' : '不适用' }}</td>
              </tr>
            </tbody>
          </table>
        </article>
      </div>
    </section>

    <!-- 存量标准文献日期迁移（兼容 standard_reg 旧证据） -->
    <section v-if="legacy" class="mig-panel" data-testid="legacy-panel">
      <header class="mig-panel-head">
        <h3>存量标准文献日期迁移（标准管理模块旧记录兼容）</h3>
        <span class="mig-muted">基准日 {{ legacy.as_of }}｜共 {{ legacy.total }} 条；公告日缺失保持留空，不臆造</span>
      </header>
      <div class="table-scroll"><table class="data-table">
        <thead><tr><th>标准编号</th><th>标准名称</th><th>旧状态</th><th>迁移实施日</th><th>效期阶段</th><th>替代版本</th><th>被引用处</th></tr></thead>
        <tbody>
          <tr v-for="item in legacy.items" :key="item.id" :data-testid="`legacy-row-${item.standard_code}`">
            <td><span class="mig-version-chip">{{ item.standard_code }}</span></td>
            <td>{{ item.standard_name }}</td>
            <td>{{ item.legacy_status }}</td>
            <td>{{ item.migrated_effective_date || '—' }}</td>
            <td>{{ item.phase_as_of }}</td>
            <td>{{ item.replaces || '—' }}</td>
            <td>
              <span v-for="ref in item.references" :key="`${ref.module}-${ref.record_id}-${ref.field}`"
                    class="mig-ref-chip" :title="ref.context">
                {{ ref.module }}#{{ ref.record_id }}（{{ ref.field }}）
              </span>
              <span v-if="!item.references?.length" class="mig-muted">—</span>
            </td>
          </tr>
        </tbody>
      </table></div>
      <p class="mig-muted">{{ legacy.rule }}</p>
    </section>

    <!-- 回执档案 -->
    <section class="mig-panel" data-testid="receipts-panel">
      <header class="mig-panel-head">
        <h3>培训回执档案（保留当时标准依据与原生效信息）</h3>
        <div class="mig-filter-row">
          <button v-for="f in receiptFilters" :key="f.value" class="btn"
                  :class="{ primary: receiptFilter === f.value }" :data-testid="`receipt-filter-${f.key}`"
                  type="button" @click="changeReceiptFilter(f.value)">{{ f.label }}</button>
        </div>
      </header>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>回执编号</th><th>培训场次</th><th>班组/对象</th><th>考核完成日</th><th>提交时间</th>
            <th>采用标准版本</th><th>结果</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in receiptRows" :key="r.receipt_no" :data-testid="`receipt-row-${r.receipt_no}`">
            <td>{{ r.receipt_no }}</td>
            <td>{{ r.session_title }}</td>
            <td>{{ r.team }}</td>
            <td>{{ r.assessed_on }}</td>
            <td>{{ r.submitted_at }}</td>
            <td><span class="mig-version-chip">{{ r.adopted_version_code }}</span></td>
            <td>{{ r.result || r.score }}</td>
            <td class="row-actions"><button class="link" type="button" @click="openReceipt(r.receipt_no)">查看快照</button></td>
          </tr>
          <tr v-if="!receiptRows.length"><td colspan="8" class="empty-state">没有匹配的回执</td></tr>
        </tbody>
      </table></div>
      <p class="mig-muted">共 {{ receiptTotal }} 份回执；回执为只读证据，回滚不修改其快照。</p>
    </section>

    <!-- 待补训 -->
    <section v-if="retrains.length" class="mig-panel" data-testid="retrains-panel">
      <header class="mig-panel-head"><h3>待补训记录（按历史版本核对）</h3></header>
      <div class="table-scroll"><table class="data-table">
        <thead><tr><th>任务号</th><th>培训记录</th><th>依据回执</th><th>适用版本</th><th>条款</th><th>状态</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="t in retrains" :key="t.task_no" :data-testid="`retrain-row-${t.task_no}`">
            <td>{{ t.task_no }}</td>
            <td>#{{ t.training_id }} {{ t.training?.['培训主题'] || '' }}</td>
            <td>{{ t.receipt_no || '—' }}</td>
            <td><span class="mig-version-chip">{{ t.version_code || '—' }}</span></td>
            <td>{{ t.clause || '—' }}</td>
            <td>{{ t.status }}</td>
            <td>{{ t.reason }}</td>
          </tr>
        </tbody>
      </table></div>
    </section>

    <!-- 台账 + 废止材料 + 证据找回 -->
    <div class="mig-two-col">
      <section class="mig-panel" data-testid="events-panel">
        <header class="mig-panel-head"><h3>切换 / 回滚台账</h3></header>
        <ol class="mig-event-list">
          <li v-for="e in events" :key="e.event_no" :data-testid="`event-row-${e.event_no}`">
            <span class="mig-event-dot" :class="`event-${e.type}`"></span>
            <div class="mig-event-body">
              <div class="mig-event-top">
                <span class="mig-badge" :class="`event-badge-${e.type}`">{{ eventLabel(e.type) }}</span>
                <time>{{ e.at }}</time>
                <span class="mig-muted">{{ e.actor }}</span>
              </div>
              <p>{{ e.reason }}</p>
              <p v-if="e.from_path || e.to_path" class="mig-path">
                读路径：{{ e.from_path || '—' }} → {{ e.to_path || '—' }}
                <template v-if="e.ref_no">｜关联：{{ e.ref_no }}</template>
              </p>
            </div>
          </li>
        </ol>
      </section>

      <section class="mig-panel" data-testid="materials-panel">
        <header class="mig-panel-head"><h3>废止材料（人工确认）</h3>
          <label class="mig-confirmer"><span>确认人</span><input v-model="confirmer" data-testid="confirmer-name" /></label>
        </header>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>材料号</th><th>材料</th><th>提交时间</th><th>确认状态</th><th>确认人</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="m in materials" :key="m.material_no" :data-testid="`material-row-${m.material_no}`">
              <td>{{ m.material_no }}</td>
              <td>{{ m.title }}</td>
              <td>{{ m.submitted_at }}</td>
              <td><span class="mig-badge" :class="m.confirm_status === '已确认' ? 'badge-legacy' : 'badge-status'">{{ m.confirm_status }}</span></td>
              <td>{{ m.confirmer || '—' }}</td>
              <td class="row-actions">
                <button v-if="m.confirm_status !== '已确认'" class="link" type="button"
                        :data-testid="`confirm-material-${m.id}`" @click="confirmMaterial(m.id)">人工确认</button>
                <span v-else class="mig-muted">已留存</span>
              </td>
            </tr>
          </tbody>
        </table></div>

        <div v-if="recovery" class="mig-recovery" data-testid="recovery-bundle">
          <h4>回滚后证据找回核对</h4>
          <ul>
            <li v-for="c in recovery.checks" :key="c.check" :class="c.pass ? 'ok' : 'bad'">
              {{ c.pass ? '✓' : '✗' }} {{ c.check }}（{{ c.count }}）<span class="mig-muted">{{ c.ref_nos.join('、') }}</span>
            </li>
          </ul>
        </div>
      </section>
    </div>

    <!-- 回执详情弹窗 -->
    <div v-if="receiptDetail" class="modal-backdrop" data-testid="receipt-modal" @click.self="receiptDetail = null">
      <div class="modal mig-receipt-modal">
        <h3>培训回执 {{ receiptDetail.receipt_no }}</h3>
        <p class="mig-muted">{{ receiptDetail.session_title }}｜{{ receiptDetail.team }}｜状态 {{ receiptDetail.status }}</p>
        <dl class="mig-detail-dl">
          <dt>考核完成日</dt><dd>{{ receiptDetail.assessed_on }}</dd>
          <dt>提交/收件</dt><dd>{{ receiptDetail.submitted_at }}（收件 {{ receiptDetail.received_at }}）</dd>
          <dt>采用标准版本</dt><dd><strong>{{ receiptDetail.adopted_version_code }}</strong></dd>
          <dt>当时生效信息</dt>
          <dd><pre class="mig-json">{{ pretty(receiptDetail.effectiveness_snapshot) }}</pre></dd>
          <dt>标准依据快照</dt>
          <dd><pre class="mig-json">{{ pretty(receiptDetail.basis_snapshot) }}</pre></dd>
          <dt>适用条款</dt>
          <dd>
            <span v-for="c in receiptDetail.applicable_clauses" :key="c.clause_id" class="mig-clause-chip">
              {{ c.clause_id }} {{ c.title }}
            </span>
          </dd>
          <dt>判定留痕</dt>
          <dd><pre class="mig-json">{{ pretty(receiptDetail.judgment) }}</pre></dd>
          <dt>原始提交</dt>
          <dd><pre class="mig-json">{{ pretty(receiptDetail.original_submission) }}</pre></dd>
        </dl>
        <div class="page-actions">
          <button class="btn primary" type="button" data-testid="close-receipt-modal" @click="receiptDetail = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { migrationApi } from '@/api/migration'
import { listEntries } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const loading = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const notice = ref('')

const scenario = ref<Record<string, any> | null>(null)
const trainings = ref<EntryRow[]>([])
const selectedTrainingId = ref<number | ''>('')
const verify = ref<Record<string, any> | null>(null)
const verifyDate = ref('2026-11-11')

const receiptFilters = [
  { key: 'all', label: '全部回执', value: '' },
  { key: 'old', label: 'WW/T 0108-2018 旧版', value: 'WW/T 0108-2018' },
  { key: 'new', label: 'WW/T 0108-2026 新版', value: 'WW/T 0108-2026' },
]
const receiptFilter = ref('')
const receiptRows = ref<Record<string, any>[]>([])
const receiptTotal = ref(0)
const receiptDetail = ref<Record<string, any> | null>(null)
const confirmer = ref('周敏')

const ingestForm = ref({
  request_no: `SCORE-UI-${Math.floor(1000 + Math.random() * 9000)}`,
  assessed_on: '2026-11-11',
  submitted_at: '2026-11-12 09:15',
  score: '87',
  team: '旧班组（页面演练）',
})
const ingestResult = ref<Record<string, any> | null>(null)

const order = computed<Record<string, any> | null>(() => scenario.value?.order ?? null)
const events = computed<Record<string, any>[]>(() => scenario.value?.events ?? [])
const materials = computed<Record<string, any>[]>(() => scenario.value?.repeal_materials ?? [])
const recovery = computed<Record<string, any> | null>(() => scenario.value?.recovery ?? null)
const retrains = computed<Record<string, any>[]>(() => scenario.value?.retrains ?? [])
const segments = computed<Record<string, any>[]>(() => scenario.value?.training_segments ?? [])
const legacy = ref<Record<string, any> | null>(null)

const milestones = computed(() => [
  { day: '11-05', label: '馆内公告新条款（公告5日）', kind: 'm-notice' },
  { day: '11-05', label: '切换新版读取路径 10:00', kind: 'm-switch' },
  { day: '11-11', label: '旧班组完成考核', kind: 'm-assess' },
  { day: '11-12', label: '晚到成绩入库·触发回滚（12日）', kind: 'm-rollback' },
  { day: '11-15', label: '新版实施·旧版废止（实施15日）', kind: 'm-effective' },
  { day: '11-20', label: '新条款首期考核', kind: 'm-effective' },
])

function pretty(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function eventLabel(type: string): string {
  const map: Record<string, string> = {
    ORDER_CREATED: '迁移单建立',
    ANNOUNCED: '公告',
    RECEIVED_ASSESSMENT: '考核收件',
    SWITCH: '读取路径切换',
    REPEAL_CONFIRMED: '废止材料确认',
    LATE_SCORE_INGEST: '晚到成绩入库',
    LATE_SCORE: '晚到成绩入库',
    ROLLBACK: '回滚',
    RECEIPT_ISSUED: '回执归档',
    EFFECTIVE: '标准实施',
    RETRAIN_ARRANGED: '安排补训',
  }
  return map[type] ?? type
}

async function loadScenario() {
  loading.value = true
  errorMessage.value = ''
  try {
    scenario.value = await migrationApi.scenario()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '迁移场景读取失败'
  } finally {
    loading.value = false
  }
}

async function loadTrainings() {
  try {
    const page = await listEntries('skill_training')
    trainings.value = page.items
  } catch {
    trainings.value = []
  }
}

async function loadReceipts() {
  try {
    const params: Record<string, string> = {}
    if (receiptFilter.value) params.version_code = receiptFilter.value
    const res = await migrationApi.receipts(params)
    receiptRows.value = res.items
    receiptTotal.value = res.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执读取失败'
  }
}

async function refreshAll() {
  await Promise.all([loadScenario(), loadReceipts()])
}

function changeReceiptFilter(value: string) {
  receiptFilter.value = value
  void loadReceipts()
}

async function runVerifyTraining() {
  if (selectedTrainingId.value === '') {
    verify.value = null
    return
  }
  try {
    verify.value = await migrationApi.verify({ training_id: selectedTrainingId.value })
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '效期核对失败'
  }
}

async function runVerifyDate() {
  if (!verifyDate.value.trim()) return
  try {
    verify.value = await migrationApi.verify({ date: verifyDate.value.trim() })
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '效期核对失败'
  }
}

async function openReceipt(receiptNo: string) {
  try {
    const res = await migrationApi.receipt(receiptNo)
    receiptDetail.value = res.item
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执读取失败'
  }
}

async function switchPath(to: 'new' | 'legacy') {
  busy.value = true
  errorMessage.value = ''
  try {
    const res = await migrationApi.switchOrder(1, to, '页面操作人')
    if (res.ok === false) errorMessage.value = res.message
    else notice.value = res.message || '读取路径已切换'
    await refreshAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '切换失败'
  } finally {
    busy.value = false
  }
}

async function rollbackPath() {
  busy.value = true
  errorMessage.value = ''
  try {
    const res = await migrationApi.rollbackOrder(1, { actor: '页面回滚操作', trigger_ref: 'UI-MANUAL' })
    if (res.ok === false) errorMessage.value = res.message
    else notice.value = res.message || '已回滚'
    await refreshAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回滚失败'
  } finally {
    busy.value = false
  }
}

async function submitIngest() {
  busy.value = true
  errorMessage.value = ''
  try {
    const res = await migrationApi.ingestScore({ ...ingestForm.value })
    ingestResult.value = res
    if (res.ok === false) {
      errorMessage.value = res.message
    } else {
      notice.value = res.message || '成绩已入库'
      await refreshAll()
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '成绩入库失败'
  } finally {
    busy.value = false
  }
}

async function confirmMaterial(id: number) {
  busy.value = true
  errorMessage.value = ''
  try {
    const res = await migrationApi.confirmMaterial(id, confirmer.value.trim() || '页面确认人')
    if (res.ok === false) errorMessage.value = res.message
    else notice.value = res.message || '废止材料已确认'
    await refreshAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '确认失败'
  } finally {
    busy.value = false
  }
}

async function arrangeRetrain(trainingId: number) {
  busy.value = true
  errorMessage.value = ''
  try {
    const res = await migrationApi.arrangeRetrain(trainingId, { actor: '考核页补训核对' })
    if (res.ok === false) errorMessage.value = res.message
    else notice.value = res.message || '补训已安排'
    await loadScenario()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补训安排失败'
  } finally {
    busy.value = false
  }
}

async function resetAll() {
  busy.value = true
  errorMessage.value = ''
  try {
    scenario.value = await migrationApi.resetScenario()
    verify.value = null
    ingestResult.value = null
    selectedTrainingId.value = ''
    await loadReceipts()
    notice.value = '已重置为题目 canonical 场景（公告5日 / 12日晚到成绩回滚 / 实施15日）'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重置失败'
  } finally {
    busy.value = false
  }
}

async function loadLegacy() {
  try {
    legacy.value = await migrationApi.legacyStandards()
  } catch {
    legacy.value = null
  }
}

onMounted(() => {
  void loadScenario()
  void loadTrainings()
  void loadReceipts()
  void loadLegacy()
})
</script>

<style scoped>
.mig-page { padding-bottom: 40px; }
.mig-muted { color: var(--muted); font-size: 12px; }
.mig-banner { background: #fef3f2; border: 1px solid #fecdca; padding: 8px 12px; border-radius: 8px; }
.mig-notice { background: #ecfdf3; border: 1px solid #abefc6; color: #067647; padding: 8px 12px; border-radius: 8px; font-size: 13px; }

.mig-check-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 8px; margin: 12px 0; }
.mig-check-card { display: flex; gap: 8px; align-items: flex-start; background: #fff; border: 1px solid var(--border); border-left-width: 4px; border-radius: 8px; padding: 10px 12px; font-size: 12.5px; }
.mig-check-card.pass { border-left-color: #16a34a; }
.mig-check-card.fail { border-left-color: #dc2626; background: #fef2f2; }
.mig-check-icon { font-weight: 700; }
.mig-check-card.pass .mig-check-icon { color: #16a34a; }
.mig-check-card.fail .mig-check-icon { color: #dc2626; }

.mig-order-card { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(320px, 1fr); gap: 16px; background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px; margin: 12px 0; }
.mig-order-title-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mig-order-title-row h3 { margin: 0; font-size: 16px; }
.mig-badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; border: 1px solid var(--border); background: #f8fafc; white-space: nowrap; }
.badge-new { background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; }
.badge-legacy { background: #f0fdf4; border-color: #bbf7d0; color: #15803d; }
.badge-status { background: #fef3c7; border-color: #fde68a; color: #92400e; }
.mig-milestones { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
.mig-milestone { display: flex; flex-direction: column; gap: 2px; border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; background: #fafbfc; min-width: 120px; }
.mig-milestone-day { font-weight: 700; font-size: 15px; color: var(--brand); }
.mig-milestone-label { font-size: 11.5px; color: var(--muted); }
.mig-milestone.m-rollback { border-color: #fca5a5; background: #fef2f2; }
.mig-milestone.m-rollback .mig-milestone-day { color: #dc2626; }
.mig-milestone.m-effective { border-color: #86efac; background: #f0fdf4; }
.mig-policy { font-size: 12.5px; color: #334155; background: #f8fafc; border-radius: 8px; padding: 8px 10px; border: 1px dashed var(--border); }

.mig-console { border-left: 1px solid var(--border); padding-left: 16px; }
.mig-console h4, .mig-panel h3, .mig-recovery h4 { margin: 0 0 8px; font-size: 14px; }
.mig-console-btns { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.mig-ingest-form { border-top: 1px dashed var(--border); padding-top: 10px; }
.mig-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-bottom: 8px; }
.mig-form-grid label, .mig-confirmer { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.mig-form-grid input, .mig-verify-bar input, .mig-verify-bar select, .mig-confirmer input { border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; font-size: 13px; background: #fff; color: #1f2937; }
.mig-ingest-result { margin-top: 8px; padding: 8px 10px; border-radius: 8px; background: #f8fafc; border: 1px solid var(--border); font-size: 12.5px; }
.mig-ingest-result.triggered { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }

.mig-panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; margin: 14px 0; }
.mig-panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.mig-panel-head h3 { margin: 0; font-size: 15px; }
.mig-verify-bar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.mig-verify-bar select { min-width: 320px; flex: 1; max-width: 560px; }
.mig-verify-bar input { width: 180px; }
.mig-verdict { margin-top: 12px; border-radius: 10px; padding: 12px 14px; border: 1px solid var(--border); }
.mig-verdict.verdict-old { background: #f0fdf4; border-color: #bbf7d0; }
.mig-verdict.verdict-new { background: #eff6ff; border-color: #bfdbfe; }
.mig-verdict-banner { font-size: 13.5px; margin-bottom: 10px; }
.mig-verdict-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
.mig-verdict-item { display: flex; flex-direction: column; gap: 2px; background: rgb(255 255 255 / 70%); border-radius: 8px; padding: 8px 10px; font-size: 12.5px; }
.mig-verdict-item span { color: var(--muted); font-size: 11.5px; }
.mig-clause-list { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 10px 0; font-size: 12.5px; }
.mig-clause-chip { display: inline-block; background: #eef2ff; border: 1px solid #c7d2fe; color: #3730a3; border-radius: 6px; padding: 2px 8px; font-size: 12px; }
.mig-rule-trace { margin: 6px 0 0; padding-left: 20px; font-size: 12px; color: #475569; line-height: 1.7; }
.mig-training-brief { margin-top: 8px; font-size: 12.5px; color: #334155; background: #f8fafc; border-radius: 6px; padding: 6px 10px; }

.mig-segment-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
.mig-segment-card { border: 1px solid var(--border); border-radius: 10px; padding: 10px; }
.mig-segment-card h4 { margin: 0 0 8px; font-size: 13.5px; color: var(--brand); }
.mig-segment-card .data-table { font-size: 12px; }

.mig-filter-row { display: flex; gap: 6px; flex-wrap: wrap; }
.mig-version-chip { background: #f1f5f9; border: 1px solid var(--border); border-radius: 6px; padding: 1px 7px; font-size: 12px; white-space: nowrap; }
.mig-ref-chip { display: inline-block; background: #f0f9ff; border: 1px solid #bae6fd; color: #075985; border-radius: 6px; padding: 1px 6px; font-size: 11px; margin: 1px 3px 1px 0; white-space: nowrap; }

.mig-two-col { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: 14px; align-items: start; }
.mig-two-col .mig-panel { margin: 0 0 14px; }
.mig-event-list { list-style: none; margin: 0; padding: 0; max-height: 460px; overflow-y: auto; }
.mig-event-list li { display: flex; gap: 10px; padding: 8px 0; border-bottom: 1px solid #f0f2f5; }
.mig-event-dot { width: 10px; height: 10px; border-radius: 50%; background: #94a3b8; margin-top: 5px; flex-shrink: 0; }
.mig-event-dot.event-ROLLBACK { background: #dc2626; }
.mig-event-dot.event-SWITCH { background: #2563eb; }
.mig-event-dot.event-EFFECTIVE, .mig-event-dot.event-RECEIPT_ISSUED { background: #16a34a; }
.mig-event-dot.event-REPEAL_CONFIRMED { background: #d97706; }
.mig-event-body { min-width: 0; }
.mig-event-top { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12px; }
.mig-event-top time { color: var(--muted); }
.mig-event-body p { margin: 3px 0; font-size: 12.5px; }
.mig-path { color: #475569; }
.event-badge-ROLLBACK { background: #fef2f2; border-color: #fecaca; color: #b91c1c; }
.event-badge-SWITCH { background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; }
.event-badge-EFFECTIVE, .event-badge-RECEIPT_ISSUED { background: #f0fdf4; border-color: #bbf7d0; color: #15803d; }
.event-badge-REPEAL_CONFIRMED { background: #fffbeb; border-color: #fde68a; color: #92400e; }

.mig-confirmer { flex-direction: row; align-items: center; gap: 6px; }
.mig-confirmer input { width: 110px; padding: 5px 8px; }
.mig-recovery { margin-top: 12px; border-top: 1px dashed var(--border); padding-top: 10px; }
.mig-recovery ul { list-style: none; margin: 0; padding: 0; font-size: 12.5px; line-height: 1.9; }
.mig-recovery li.ok { color: #166534; }
.mig-recovery li.bad { color: #b91c1c; }

.mig-receipt-modal { width: min(760px, 100%); }
.mig-detail-dl { display: grid; grid-template-columns: 130px 1fr; gap: 8px 12px; margin: 10px 0; }
.mig-detail-dl dt { color: var(--muted); font-size: 12.5px; }
.mig-detail-dl dd { margin: 0; font-size: 13px; min-width: 0; }
.mig-json { background: #0f172a; color: #dbeafe; border-radius: 8px; padding: 10px; font-size: 11.5px; line-height: 1.5; max-height: 240px; overflow: auto; white-space: pre-wrap; word-break: break-all; margin: 0; }

@media (max-width: 1100px) {
  .mig-order-card, .mig-two-col { grid-template-columns: 1fr; }
  .mig-console { border-left: none; padding-left: 0; border-top: 1px solid var(--border); padding-top: 12px; }
}
</style>
