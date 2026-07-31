<script setup lang="ts">
/**
 * §10.10 日志与审计 — 按账号 / 订单 / 会话 / 请求链路搜索；结构化日志、原始事件、
 * 操作审计；导出脱敏 JSON / CSV（敏感字段默认遮盖）。
 */
import { computed, ref } from 'vue'

import api from '@/api'
import type { AuditLog, RawEvent } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { downloadCsv, downloadJson, formatTime, relativeTime, shortId } from '@/utils/format'

const app = useAppStore()
const activeTab = ref('audit')
const accountId = ref('')
const keyword = ref('')
const targetType = ref('')
const targetId = ref('')

const auditList = useAsyncList<AuditLog>(() =>
  api.audit.list({
    account_id: accountId.value || undefined,
    target_type: targetType.value || undefined,
    target_id: targetId.value || undefined,
    action: keyword.value || undefined,
    limit: 200,
  }),
)

const eventList = useAsyncList<RawEvent>(() =>
  api.events.list(accountId.value || undefined, undefined, 200),
)

const filteredAudit = computed(() => {
  if (!keyword.value) return auditList.data.value
  const k = keyword.value.toLowerCase()
  return auditList.data.value.filter(
    (r) =>
      (r.action ?? '').toLowerCase().includes(k) ||
      (r.actor_id ?? '').toLowerCase().includes(k) ||
      (r.target_id ?? '').toLowerCase().includes(k),
  )
})

const filteredEvents = computed(() => {
  if (!keyword.value) return eventList.data.value
  const k = keyword.value.toLowerCase()
  return eventList.data.value.filter(
    (e) =>
      (e.event_type ?? '').toLowerCase().includes(k) ||
      JSON.stringify(e.payload_jsonb ?? {}).toLowerCase().includes(k),
  )
})

function search(): void {
  auditList.refresh()
  eventList.refresh()
}

function exportAuditJson(): void {
  downloadJson('xacp-audit.json', filteredAudit.value, true)
}
function exportAuditCsv(): void {
  downloadCsv(
    'xacp-audit.csv',
    filteredAudit.value.map((r) => ({
      time: r.created_at,
      actor_type: r.actor_type,
      actor_id: r.actor_id,
      action: r.action,
      target_type: r.target_type,
      target_id: r.target_id,
      result: r.result,
    })),
  )
}
function exportEventJson(): void {
  downloadJson('xacp-events.json', filteredEvents.value, true)
}
</script>

<template>
  <div class="page">
    <PageHeader title="日志与审计" subtitle="结构化日志、原始事件与操作审计；敏感字段默认遮盖，可导出脱敏 JSON / CSV" spec="§10.10" />

    <el-card class="filter-card" shadow="never">
      <el-form :inline="true" @submit.prevent="search">
        <el-form-item label="账号">
          <el-select v-model="accountId" placeholder="全部" clearable filterable style="width: 180px">
            <el-option v-for="a in app.accounts" :key="a.id" :label="a.name" :value="a.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键字">
          <el-input v-model="keyword" placeholder="动作 / actor / 事件类型" clearable style="width: 200px" />
        </el-form-item>
        <el-form-item label="目标类型">
          <el-input v-model="targetType" placeholder="order / item / …" clearable style="width: 150px" />
        </el-form-item>
        <el-form-item label="目标 ID">
          <el-input v-model="targetId" placeholder="目标对象 ID" clearable style="width: 200px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="auditList.loading.value" @click="search">搜索</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="操作审计" name="audit">
        <div class="toolbar">
          <el-button @click="exportAuditJson">导出脱敏 JSON</el-button>
          <el-button @click="exportAuditCsv">导出 CSV</el-button>
        </div>
        <div class="panel">
          <el-table v-loading="auditList.loading.value" :data="filteredAudit" size="small" stripe>
            <el-table-column label="时间" width="170"><template #default="{ row }">{{ formatTime(row.created_at) }}</template></el-table-column>
            <el-table-column label="执行者" width="160">
              <template #default="{ row }">
                <el-tag size="small" type="info">{{ row.actor_type }}</el-tag>
                <span class="muted mono">{{ row.actor_id ? shortId(row.actor_id) : '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="动作" width="200"><template #default="{ row }"><span class="mono">{{ row.action }}</span></template></el-table-column>
            <el-table-column label="目标" width="200">
              <template #default="{ row }">
                <span class="muted">{{ row.target_type || '—' }}</span>
                <span class="mono">{{ row.target_id ? shortId(row.target_id) : '' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="结果" width="120"><template #default="{ row }"><StateTag :value="row.result" /></template></el-table-column>
            <template #empty><el-empty description="无审计记录" /></template>
          </el-table>
        </div>
      </el-tab-pane>

      <el-tab-pane label="原始事件" name="events">
        <div class="toolbar">
          <el-button @click="exportEventJson">导出脱敏 JSON</el-button>
        </div>
        <div class="panel">
          <el-table v-loading="eventList.loading.value" :data="filteredEvents" size="small" stripe>
            <el-table-column label="接收时间" width="170"><template #default="{ row }">{{ relativeTime(row.created_at) }}</template></el-table-column>
            <el-table-column label="事件类型" width="220"><template #default="{ row }"><span class="mono">{{ row.event_type }}</span></template></el-table-column>
            <el-table-column label="适配器" width="140"><template #default="{ row }">{{ row.adapter_type || '—' }}</template></el-table-column>
            <el-table-column label="状态" width="130"><template #default="{ row }"><StateTag :value="row.state" /></template></el-table-column>
            <el-table-column label="去重键" min-width="180"><template #default="{ row }"><span class="muted mono">{{ row.dedupe_key || '—' }}</span></template></el-table-column>
            <el-table-column label="错误" min-width="200"><template #default="{ row }">{{ row.error || '—' }}</template></el-table-column>
            <template #empty><el-empty description="无原始事件" /></template>
          </el-table>
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>
