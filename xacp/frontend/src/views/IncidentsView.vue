<script setup lang="ts">
/**
 * §10.9 异常中心 — 按优先级 (P0-P3) 分派、确认、暂停自动化、执行恢复、
 * 填写处理说明、关闭、重新打开。状态机: OPEN → ACKNOWLEDGED → RESOLVED，
 * RESOLVED → REOPENED → OPEN。
 */
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref } from 'vue'

import api from '@/api'
import type { Incident } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatTime, relativeTime, shortId } from '@/utils/format'

const app = useAppStore()
const severityFilter = ref('')
const statusFilter = ref('')

const list = useAsyncList<Incident>(() =>
  api.incidents.list(severityFilter.value || undefined, statusFilter.value || undefined, app.currentAccountId ?? undefined),
)

const rows = computed(() => list.data.value)
const openCount = computed(() => rows.value.filter((i) => i.status === 'OPEN' || i.status === 'ACKNOWLEDGED').length)
const p0Count = computed(() => rows.value.filter((i) => i.severity === 'P0').length)

async function acknowledge(row: Incident): Promise<void> {
  await runAction(() => api.incidents.acknowledge(row.id), '已确认异常', list.refresh)
}

const assignVisible = ref(false)
const assignTarget = ref<Incident | null>(null)
const assignee = ref('')

function openAssign(row: Incident): void {
  assignTarget.value = row
  assignee.value = row.assigned_to ?? ''
  assignVisible.value = true
}

async function submitAssign(): Promise<void> {
  if (!assignTarget.value || !assignee.value) return
  await runAction(
    () => api.incidents.assign(assignTarget.value!.id, assignee.value),
    '已分派',
    () => {
      assignVisible.value = false
      list.refresh()
    },
  )
}

async function pauseAutomation(row: Incident): Promise<void> {
  if (!row.account_id) {
    ElMessage.warning('该异常未关联账号，无法暂停自动化')
    return
  }
  await ElMessageBox.confirm('将对该账号触发熔断，暂停全部自动化。确认继续？', '暂停自动化', { type: 'warning' })
  await runAction(
    () => api.accounts.circuitOpen(row.account_id!, { reason: `incident ${row.id}` }),
    '已熔断账号自动化',
    list.refresh,
  )
}

// --- 解决 / 重开 ---
const resolveVisible = ref(false)
const resolveTarget = ref<Incident | null>(null)
const resolution = ref('')

function openResolve(row: Incident): void {
  resolveTarget.value = row
  resolution.value = ''
  resolveVisible.value = true
}

async function submitResolve(): Promise<void> {
  if (!resolveTarget.value) return
  await runAction(
    () => api.incidents.resolve(resolveTarget.value!.id, resolution.value),
    '异常已关闭',
    () => {
      resolveVisible.value = false
      list.refresh()
    },
  )
}

async function reopen(row: Incident): Promise<void> {
  await runAction(() => api.incidents.reopen(row.id), '异常已重新打开', list.refresh)
}

// --- 详情 ---
const detailVisible = ref(false)
const detailTarget = ref<Incident | null>(null)

function openDetail(row: Incident): void {
  detailTarget.value = row
  detailVisible.value = true
}
</script>

<template>
  <div class="page">
    <PageHeader title="异常中心" subtitle="按优先级分派、确认、处置与恢复" spec="§10.9">
      <template #actions>
        <el-select v-model="severityFilter" placeholder="全部优先级" clearable style="width: 150px">
          <el-option label="P0 致命" value="P0" />
          <el-option label="P1 严重" value="P1" />
          <el-option label="P2 一般" value="P2" />
          <el-option label="P3 轻微" value="P3" />
        </el-select>
        <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 150px">
          <el-option label="OPEN" value="OPEN" />
          <el-option label="ACKNOWLEDGED" value="ACKNOWLEDGED" />
          <el-option label="RESOLVED" value="RESOLVED" />
          <el-option label="REOPENED" value="REOPENED" />
        </el-select>
        <el-button :loading="list.loading.value" @click="list.refresh">刷新</el-button>
      </template>
    </PageHeader>

    <div class="stat-row">
      <el-alert v-if="p0Count" type="error" show-icon :closable="false" :title="`存在 ${p0Count} 个 P0 致命异常，需立即处理`" style="flex: 1" />
      <el-alert v-else-if="openCount" type="warning" show-icon :closable="false" :title="`${openCount} 个异常待处理`" style="flex: 1" />
      <el-alert v-else type="success" show-icon :closable="false" title="当前无待处理异常" style="flex: 1" />
    </div>

    <div class="panel">
      <el-table v-loading="list.loading.value" :data="rows" size="small" stripe>
        <el-table-column label="优先级" width="100">
          <template #default="{ row }"><StateTag :value="row.severity" kind="severity" /></template>
        </el-table-column>
        <el-table-column label="类型" width="220">
          <template #default="{ row }"><span class="mono">{{ row.type }}</span></template>
        </el-table-column>
        <el-table-column label="标题" min-width="220">
          <template #default="{ row }">
            <div>{{ row.title }}</div>
            <div class="muted mono">{{ row.account_id ? shortId(row.account_id) : '—' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="140">
          <template #default="{ row }"><StateTag :value="row.status" /></template>
        </el-table-column>
        <el-table-column label="处理人" width="120">
          <template #default="{ row }">{{ row.assigned_to || '未分派' }}</template>
        </el-table-column>
        <el-table-column label="创建" width="160">
          <template #default="{ row }">{{ relativeTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="320" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status === 'OPEN'" link size="small" type="primary" @click="acknowledge(row)">确认</el-button>
            <el-button link size="small" @click="openAssign(row)">分派</el-button>
            <el-button link size="small" type="warning" @click="pauseAutomation(row)">暂停自动化</el-button>
            <el-button v-if="row.status !== 'RESOLVED' && row.status !== 'REOPENED'" link size="small" type="success" @click="openResolve(row)">解决</el-button>
            <el-button v-if="row.status === 'RESOLVED'" link size="small" @click="reopen(row)">重开</el-button>
            <el-button link size="small" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无异常" /></template>
      </el-table>
    </div>

    <el-dialog v-model="assignVisible" title="分派异常" width="460px">
      <el-form label-width="80px">
        <el-form-item label="异常"><span class="mono">{{ shortId(assignTarget?.id) }}</span></el-form-item>
        <el-form-item label="处理人">
          <el-input v-model="assignee" placeholder="处理人标识" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button type="primary" @click="submitAssign">分派</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resolveVisible" title="关闭异常" width="520px">
      <el-form label-width="80px">
        <el-form-item label="异常"><span class="mono">{{ shortId(resolveTarget?.id) }}</span></el-form-item>
        <el-form-item label="处理说明">
          <el-input v-model="resolution" type="textarea" :rows="4" placeholder="填写根因与处置说明" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="resolveVisible = false">取消</el-button>
        <el-button type="primary" @click="submitResolve">关闭并归档</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" title="异常详情" width="720px">
      <el-descriptions v-if="detailTarget" :column="2" border size="small">
        <el-descriptions-item label="优先级"><StateTag :value="detailTarget.severity" kind="severity" /></el-descriptions-item>
        <el-descriptions-item label="状态"><StateTag :value="detailTarget.status" /></el-descriptions-item>
        <el-descriptions-item label="类型">{{ detailTarget.type }}</el-descriptions-item>
        <el-descriptions-item label="标题">{{ detailTarget.title }}</el-descriptions-item>
        <el-descriptions-item label="关联账号">{{ detailTarget.account_id || '—' }}</el-descriptions-item>
        <el-descriptions-item label="关联订单">{{ detailTarget.order_id || '—' }}</el-descriptions-item>
        <el-descriptions-item label="处理人">{{ detailTarget.assigned_to || '未分派' }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatTime(detailTarget.created_at) }}</el-descriptions-item>
      </el-descriptions>
      <JsonBlock :value="detailTarget?.details_jsonb" label="详情" />
    </el-dialog>
  </div>
</template>
