<script setup lang="ts">
/**
 * §10.2 总览 Dashboard — 账号状态、Adapter 健康、今日消息/订单/回复/交付、
 * 当前熔断、未处理异常、最近 24h 错误趋势、最近一次成功平台写操作、系统版本。
 */
import { computed, onMounted, ref } from 'vue'

import api from '@/api'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatCard from '@/components/StatCard.vue'
import StateTag from '@/components/StateTag.vue'
import { useAsyncList } from '@/composables/useAsyncList'
import type { AdapterInfo } from '@/api/types'
import { formatTime, relativeTime } from '@/utils/format'

const version = ref('—')
const summary = ref<Record<string, unknown>>({})
const loadingSummary = ref(false)

const accounts = useAsyncList(() => api.accounts.list(), { silent: true })
const incidents = useAsyncList(() => api.incidents.list(undefined, 'OPEN'), { silent: true })
const adapters = useAsyncList<AdapterInfo>(
  async () => {
    const names = await api.adapters.list()
    return Promise.all(names.map((n) => api.adapters.get(n)))
  },
  { silent: true },
)
const events = useAsyncList(() => api.events.list(undefined, undefined, 200), { silent: true })
const audits = useAsyncList(() => api.audit.list({ limit: 100 }), { silent: true })

const activeAccounts = computed(() => accounts.data.value.filter((a) => a.status === 'ACTIVE').length)
const automationOn = computed(() => accounts.data.value.filter((a) => a.automation_enabled).length)
const writeOn = computed(() => accounts.data.value.filter((a) => a.write_enabled).length)
const trippedAccounts = computed(
  () => accounts.data.value.filter((a) => ['DISABLED', 'RISK_CONTROLLED', 'BANNED'].includes(a.status)).length,
)

const p0p1 = computed(() => incidents.data.value.filter((i) => ['P0', 'P1'].includes(i.severity)).length)

function isToday(iso: string | null | undefined): boolean {
  if (!iso) return false
  const d = new Date(iso)
  const now = new Date()
  return d.toDateString() === now.toDateString()
}

const todayEvents = computed(() => events.data.value.filter((e) => isToday(e.created_at)))
const todayMessages = computed(() => todayEvents.value.filter((e) => e.event_type?.includes('MESSAGE')).length)
const todayOrderEvents = computed(() => todayEvents.value.filter((e) => e.event_type?.includes('ORDER')).length)
const failedEvents = computed(() => events.data.value.filter((e) => e.state === 'FAILED' || e.state === 'DEAD_LETTER'))

const todayAutoReplies = computed(
  () => audits.data.value.filter((a) => isToday(a.created_at) && a.action?.includes('REPLY')).length,
)
const todayTestFulfillments = computed(
  () => audits.data.value.filter((a) => isToday(a.created_at) && a.action?.includes('FULFILL')).length,
)

const lastSuccessfulWrite = computed(() => {
  const row = audits.data.value.find(
    (a) => a.result === 'SUCCESS' && /PUBLISH|SEND|CONFIRM|FULFILL|UNPUBLISH|PRICE/.test(a.action ?? ''),
  )
  return row ? `${row.action} · ${relativeTime(row.created_at)}` : '暂无记录'
})

/** 最近 24 小时按小时聚合的失败事件趋势。 */
const errorTrend = computed(() => {
  const buckets = new Array(24).fill(0)
  const now = Date.now()
  for (const e of failedEvents.value) {
    const t = new Date(e.created_at).getTime()
    const hoursAgo = Math.floor((now - t) / 3_600_000)
    if (hoursAgo >= 0 && hoursAgo < 24) buckets[23 - hoursAgo] += 1
  }
  return buckets
})

const trendMax = computed(() => Math.max(1, ...errorTrend.value))

/** Adapter 健康：能力矩阵覆盖度 + 绑定账号数（健康探针为 §10.8 的只读探针）。 */
const adapterRows = computed(() =>
  adapters.data.value.map((info) => {
    const caps = Object.values(info.capabilities ?? {})
    const supported = caps.filter(Boolean).length
    return {
      adapter_type: info.adapter_type,
      supported,
      total: caps.length,
      healthy: supported > 0,
      bound: accounts.data.value.filter((a) => a.adapter_type === info.adapter_type).length,
    }
  }),
)

const wsStatus = computed(() => {
  const recent = accounts.data.value.filter((a) => {
    if (!a.last_event_at) return false
    return Date.now() - new Date(a.last_event_at).getTime() < 10 * 60 * 1000
  })
  if (!accounts.data.value.length) return { text: '无账号', tone: 'default' as const }
  if (recent.length === accounts.data.value.length) return { text: '全部在线', tone: 'success' as const }
  if (recent.length === 0) return { text: '全部离线', tone: 'danger' as const }
  return { text: `${recent.length}/${accounts.data.value.length} 在线`, tone: 'warning' as const }
})

async function refreshAll(): Promise<void> {
  await Promise.all([
    accounts.refresh(),
    incidents.refresh(),
    adapters.refresh(),
    events.refresh(),
    audits.refresh(),
    loadSummary(),
  ])
}

async function loadSummary(): Promise<void> {
  loadingSummary.value = true
  try {
    summary.value = (await api.metrics.summary()) as unknown as Record<string, unknown>
  } catch {
    summary.value = {}
  } finally {
    loadingSummary.value = false
  }
}

onMounted(async () => {
  await loadSummary()
  try {
    const res = await fetch('/health')
    const j = await res.json()
    version.value = j?.version ?? '—'
  } catch {
    version.value = '不可用'
  }
})
</script>

<template>
  <div class="page">
    <PageHeader title="总览" spec="§10.2" subtitle="控制平面实时状态：账号、Adapter、事件流、异常与熔断">
      <template #actions>
        <el-tag type="info" effect="plain">系统版本 {{ version }}</el-tag>
        <el-button :loading="loadingSummary" @click="refreshAll">刷新</el-button>
      </template>
    </PageHeader>

    <div class="stat-grid">
      <StatCard label="账号总数" :value="accounts.data.value.length" :hint="`活跃 ${activeAccounts}`" />
      <StatCard label="自动化已开启" :value="automationOn" :hint="`可写账号 ${writeOn}`" tone="success" />
      <StatCard
        label="熔断 / 风控账号"
        :value="trippedAccounts"
        tone="danger"
        hint="DISABLED / RISK_CONTROLLED / BANNED"
      />
      <StatCard label="WebSocket" :value="wsStatus.text" :tone="wsStatus.tone" hint="10 分钟内有事件视为在线" />
      <StatCard label="今日消息事件" :value="todayMessages" />
      <StatCard label="今日订单事件" :value="todayOrderEvents" />
      <StatCard label="今日自动回复" :value="todayAutoReplies" />
      <StatCard label="今日测试交付" :value="todayTestFulfillments" />
      <StatCard label="未处理异常" :value="incidents.data.value.length" :hint="`P0/P1 ${p0p1}`" tone="warning" />
    </div>

    <div class="panel" style="margin-top: 14px">
      <p class="panel-title">最近 24 小时事件失败趋势</p>
      <div class="trend">
        <div
          v-for="(v, i) in errorTrend"
          :key="i"
          class="bar"
          :style="{ height: `${(v / trendMax) * 100}%` }"
          :title="`${23 - i} 小时前：${v} 次失败`"
        />
      </div>
      <div class="trend-axis muted">
        <span>24h 前</span><span>12h 前</span><span>现在</span>
      </div>
    </div>

    <div class="cols">
      <div class="panel">
        <p class="panel-title">Adapter 健康</p>
        <el-table :data="adapterRows" size="small" empty-text="暂无 Adapter">
          <el-table-column label="Adapter" min-width="150">
            <template #default="{ row }">{{ row.adapter_type }}</template>
          </el-table-column>
          <el-table-column label="已绑定账号" width="110">
            <template #default="{ row }">{{ row.bound }}</template>
          </el-table-column>
          <el-table-column label="能力覆盖" width="120">
            <template #default="{ row }">{{ row.supported }} / {{ row.total }}</template>
          </el-table-column>
          <el-table-column label="健康" width="90">
            <template #default="{ row }">
              <el-tag :type="row.healthy ? 'success' : 'danger'" size="small">
                {{ row.healthy ? '正常' : '异常' }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div class="panel">
        <p class="panel-title">账号状态</p>
        <el-table :data="accounts.data.value" size="small" empty-text="暂无账号">
          <el-table-column prop="name" label="账号" min-width="130" />
          <el-table-column label="状态" width="130">
            <template #default="{ row }"><StateTag :value="row.status" /></template>
          </el-table-column>
          <el-table-column label="最后事件" min-width="120">
            <template #default="{ row }">{{ relativeTime(row.last_event_at) }}</template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <div class="cols">
      <div class="panel">
        <p class="panel-title">未处理异常（按优先级）</p>
        <el-table :data="incidents.data.value.slice(0, 8)" size="small" empty-text="无未处理异常">
          <el-table-column label="级别" width="70">
            <template #default="{ row }"><StateTag :value="row.severity" kind="severity" /></template>
          </el-table-column>
          <el-table-column prop="type" label="类型" min-width="150" />
          <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
          <el-table-column label="时间" width="110">
            <template #default="{ row }">{{ relativeTime(row.created_at) }}</template>
          </el-table-column>
        </el-table>
      </div>

      <div class="panel">
        <p class="panel-title">最近一次成功平台写操作</p>
        <p class="mono">{{ lastSuccessfulWrite }}</p>
        <p class="panel-title" style="margin-top: 16px">指标摘要 /metrics/summary</p>
        <JsonBlock :value="summary" :mask="false" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-top: 14px;
}

@media (max-width: 1100px) {
  .cols {
    grid-template-columns: 1fr;
  }
}

.trend {
  display: flex;
  align-items: flex-end;
  gap: 4px;
  height: 110px;
  padding: 6px 0;
}

.bar {
  flex: 1;
  min-height: 2px;
  background: linear-gradient(180deg, #f87171, #ef4444);
  border-radius: 3px 3px 0 0;
}

.trend-axis {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  margin-top: 4px;
}
</style>
