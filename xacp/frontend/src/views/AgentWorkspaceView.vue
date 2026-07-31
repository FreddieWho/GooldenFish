<script setup lang="ts">
/**
 * §10.12 Agent Workspace — 展示并控制 Agent Run：任务 / 状态 / 计划步骤 / 当前步骤 /
 * Workspace·仓库·Commit / 已调用工具 / 命令·退出码·运行时长 / 证据完整性 /
 * 待审批项 / 暂停·继续·终止·隔离。默认遮盖敏感原文，凭证命中需醒目标记。
 */
import { ElMessage } from 'element-plus'
import { computed, ref, watch } from 'vue'

import api from '@/api'
import type { AgentRun, AgentStep, ApprovalRequest, ToolInvocation } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { formatTime, relativeTime, shortId, truncate } from '@/utils/format'

const runs = useAsyncList<AgentRun>(() => api.agentRuns.list(undefined, undefined, 50))

const selectedId = ref<string | null>(null)
const run = ref<AgentRun | null>(null)
const steps = ref<AgentStep[]>([])
const invocations = ref<ToolInvocation[]>([])
const evidence = ref<unknown>(null)
const pendingApprovals = ref<ApprovalRequest[]>([])
const loadingDetail = ref(false)

const SENSITIVE = /(cookie|token|secret|password|credential|authorization|session|phone|mobile)/i
const hasCredentialHit = computed(() =>
  invocations.value.some(
    (i) =>
      SENSITIVE.test(JSON.stringify(i.input_jsonb ?? {})) ||
      SENSITIVE.test(JSON.stringify(i.output_jsonb ?? {})),
  ),
)

const currentStep = computed(
  () => steps.value.find((s) => s.state === 'RUNNING') ?? steps.value.find((s) => s.state !== 'COMPLETED' && s.state !== 'SKIPPED') ?? null,
)

async function selectRun(id: string): Promise<void> {
  selectedId.value = id
  loadingDetail.value = true
  try {
    const [r, s, inv, ev, ap] = await Promise.all([
      api.agentRuns.get(id),
      api.agentRuns.steps(id),
      api.agentRuns.invocations(id),
      api.agentRuns.evidence(id),
      api.approvals.list('PENDING', undefined, 100),
    ])
    run.value = r
    steps.value = s
    invocations.value = inv
    evidence.value = ev
    pendingApprovals.value = ap.filter((a) => a.resource_id === id || a.resource_type === 'agent_run')
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loadingDetail.value = false
  }
}

watch(
  () => runs.data.value,
  (xs) => {
    if (!selectedId.value && xs.length) void selectRun(xs[0].id)
  },
  { immediate: true },
)

function refreshDetail(): void {
  if (selectedId.value) void selectRun(selectedId.value)
  runs.refresh()
}

async function control(action: 'pause' | 'resume' | 'cancel'): Promise<void> {
  if (!selectedId.value) return
  const map = { pause: api.agentRuns.pause, resume: api.agentRuns.resume, cancel: api.agentRuns.cancel }
  await runAction(() => map[action](selectedId.value!), '操作已提交', refreshDetail)
}

async function requestValidation(): Promise<void> {
  if (!selectedId.value) return
  await runAction(() => api.agentRuns.requestValidation(selectedId.value!), '已请求人工校验产物', refreshDetail)
}

async function isolate(): Promise<void> {
  if (!selectedId.value) return
  await runAction(
    () => api.agentRuns.pause(selectedId.value!),
    'Agent Run 已隔离（暂停并阻止产物发布）',
    refreshDetail,
  )
}
</script>

<template>
  <div class="page">
    <PageHeader title="Agent Workspace" subtitle="展示并控制 Agent Run 全生命周期；产物发布前需人工校验与审批" spec="§10.12">
      <template #actions>
        <el-button :loading="runs.loading.value" @click="refreshDetail">刷新</el-button>
      </template>
    </PageHeader>

    <div class="split">
      <el-card shadow="never" class="left">
        <div class="muted mb">Agent Run 列表</div>
        <el-menu :default-active="selectedId ?? ''" @select="(i: string) => void selectRun(i)">
          <el-menu-item v-for="r in runs.data.value" :key="r.id" :index="r.id">
            <div class="run-item">
              <span><StateTag :value="r.state" /></span>
              <span class="mono small">{{ shortId(r.id) }}</span>
              <span class="muted small">{{ r.task_type }}</span>
            </div>
          </el-menu-item>
        </el-menu>
        <el-empty v-if="!runs.data.value.length" description="暂无 Agent Run" />
      </el-card>

      <div class="right" v-loading="loadingDetail">
        <template v-if="run">
          <el-alert v-if="hasCredentialHit" type="error" show-icon :closable="false" title="检测到凭证命中，已阻止产物发布，请人工处理" style="margin-bottom: 12px" />

          <div class="stat-row">
            <div class="stat"><div class="label">状态</div><StateTag :value="run.state" /></div>
            <div class="stat"><div class="label">风险等级</div><StateTag :value="run.risk_level" kind="risk" /></div>
            <div class="stat"><div class="label">执行器</div><div class="value sm">{{ run.executor_type }}</div></div>
            <div class="stat"><div class="label">任务版本</div><div class="value sm">v{{ run.task_version }}</div></div>
            <div class="stat"><div class="label">开始</div><div class="value sm">{{ run.started_at ? relativeTime(run.started_at) : '—' }}</div></div>
          </div>

          <el-card shadow="never" class="mt" header="任务 / Workspace">
            <el-descriptions :column="2" border size="small">
              <el-descriptions-item label="任务类型">{{ run.task_type }}</el-descriptions-item>
              <el-descriptions-item label="请求者">{{ run.requested_by || '—' }}</el-descriptions-item>
              <el-descriptions-item label="Workspace"><span class="mono">{{ run.workspace_ref || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="失败原因">{{ run.failure_reason || '—' }}</el-descriptions-item>
            </el-descriptions>
            <JsonBlock :value="run.model_info_jsonb" label="模型信息" />
            <JsonBlock :value="run.resource_limits_jsonb" label="资源限制" />
            <JsonBlock :value="run.network_policy_jsonb" label="网络策略" />
          </el-card>

          <el-card shadow="never" class="mt" header="计划步骤">
            <el-timeline>
              <el-timeline-item
                v-for="s in steps"
                :key="s.id"
                :timestamp="`#${s.sequence_no} ${s.step_type}`"
                :type="s.state === 'COMPLETED' ? 'success' : s.state === 'FAILED' ? 'danger' : s.state === 'RUNNING' ? 'primary' : 'info'"
              >
                <div>{{ s.description || '—' }}</div>
                <div class="muted small">
                  状态 <StateTag :value="s.state" /> · 工具 <span class="mono">{{ s.tool_id || '—' }}</span>
                  · 退出码 {{ s.exit_code ?? '—' }} · {{ s.started_at ? formatTime(s.started_at) : '' }}
                </div>
                <JsonBlock v-if="s.output_jsonb" :value="s.output_jsonb" label="输出" />
              </el-timeline-item>
            </el-timeline>
            <el-empty v-if="!steps.length" description="暂无步骤" />
          </el-card>

          <el-card shadow="never" class="mt" header="已调用工具">
            <el-table :data="invocations" size="small" stripe>
              <el-table-column label="工具" min-width="160"><template #default="{ row }"><span class="mono">{{ row.tool_registry_id }}</span></template></el-table-column>
              <el-table-column label="执行者" width="140"><template #default="{ row }">{{ row.actor_type || '—' }}</template></el-table-column>
              <el-table-column label="状态" width="120"><template #default="{ row }"><StateTag :value="row.state" /></template></el-table-column>
              <el-table-column label="风险决策" min-width="200"><template #default="{ row }"><span class="muted">{{ truncate(JSON.stringify(row.risk_decision_jsonb ?? {}), 60) }}</span></template></el-table-column>
            </el-table>
            <el-empty v-if="!invocations.length" description="暂无工具调用" />
          </el-card>

          <el-card shadow="never" class="mt" header="证据完整性">
            <JsonBlock :value="evidence" :label="`Evidence Bundle: ${run.evidence_bundle_id || '—'}`" />
          </el-card>

          <el-card v-if="pendingApprovals.length" shadow="never" class="mt" header="待审批项">
            <el-table :data="pendingApprovals" size="small" stripe>
              <el-table-column label="类型" min-width="200"><template #default="{ row }"><span class="mono">{{ row.request_type }}</span></template></el-table-column>
              <el-table-column label="风险" width="100"><template #default="{ row }"><StateTag :value="row.risk_class" kind="risk" /></template></el-table-column>
              <el-table-column label="有效期" width="160"><template #default="{ row }">{{ row.expires_at ? formatTime(row.expires_at) : '—' }}</template></el-table-column>
            </el-table>
          </el-card>

          <div class="toolbar mt">
            <el-button :disabled="run.state === 'PAUSED' || run.state === 'CANCELLED'" @click="control('pause')">暂停</el-button>
            <el-button :disabled="run.state !== 'PAUSED'" @click="control('resume')">继续</el-button>
            <el-button type="danger" :disabled="run.state === 'CANCELLED'" @click="control('cancel')">终止</el-button>
            <el-button type="warning" @click="isolate">隔离</el-button>
            <el-button type="primary" @click="requestValidation">请求产物校验</el-button>
          </div>
        </template>
        <el-empty v-else description="请选择左侧 Agent Run" />
      </div>
    </div>
  </div>
</template>
