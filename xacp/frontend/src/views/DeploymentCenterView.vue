<script setup lang="ts">
/**
 * §10.15 Deployment Center — 生产版本、候选版本、Diff、测试与评估结果、安全发现、
 * 迁移计划、Canary 范围、健康指标、推广 / 暂停 / 回滚、部署后验收清单。
 */
import { ElMessage } from 'element-plus'
import { computed, ref, watch } from 'vue'

import api from '@/api'
import type { DeploymentCandidate } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { formatTime, relativeTime, shortId, truncate } from '@/utils/format'

const candidates = useAsyncList<DeploymentCandidate>(() => api.deployment.list(undefined, undefined, 100))

const selectedId = ref<string | null>(null)
const cand = ref<DeploymentCandidate | null>(null)
const loadingDetail = ref(false)

const productionVersion = computed(() => candidates.data.value.find((c) => c.state === 'PROMOTED') ?? null)

const canaryForm = ref({ scope_pct: 5, account_ids: '' })
const canaryVisible = ref(false)

const checklist = ref([
  { key: 'health', label: '健康指标恢复至基线', done: false },
  { key: 'orders', label: '订单事件正常持久化', done: false },
  { key: 'messages', label: '消息收发无丢失', done: false },
  { key: 'rollback', label: '回滚预案可立即执行', done: false },
  { key: 'alerts', label: '告警通道验证通过', done: false },
])

async function selectCand(id: string): Promise<void> {
  selectedId.value = id
  loadingDetail.value = true
  try {
    cand.value = await api.deployment.get(id)
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loadingDetail.value = false
  }
}

watch(
  () => candidates.data.value,
  (xs) => {
    if (!selectedId.value && xs.length) void selectCand(xs[0].id)
  },
  { immediate: true },
)

function refreshDetail(): void {
  if (selectedId.value) void selectCand(selectedId.value)
  candidates.refresh()
}

async function validate(): Promise<void> {
  if (!selectedId.value) return
  await runAction(() => api.deployment.validate(selectedId.value!), '校验完成', refreshDetail)
}

async function requestApproval(): Promise<void> {
  if (!selectedId.value || !cand.value) return
  const ap = await api.approvals.create({
    request_type: 'DEPLOY_PROMOTE',
    risk_class: 'R4',
    resource_type: 'deployment_candidate',
    resource_id: selectedId.value,
    requested_by: 'operator',
    requested_action: { candidate_id: selectedId.value, version: cand.value.version },
    required_approvals: 1,
    ttl_seconds: 3600,
  })
  await runAction(
    () => api.deployment.requestApproval(selectedId.value!, (ap as { id: string }).id),
    '已提交部署审批',
    refreshDetail,
  )
}

async function submitCanary(): Promise<void> {
  if (!selectedId.value) return
  const scope = {
    scope_pct: canaryForm.value.scope_pct,
    account_ids: canaryForm.value.account_ids.split(',').map((s) => s.trim()).filter(Boolean),
  }
  await runAction(() => api.deployment.canary(selectedId.value!, scope), '已启动 Canary', () => {
    canaryVisible.value = false
    refreshDetail()
  })
}

async function promote(): Promise<void> {
  if (!selectedId.value) return
  await runAction(() => api.deployment.promote(selectedId.value!), '已推广至生产', refreshDetail)
}

async function rollback(): Promise<void> {
  if (!selectedId.value) return
  await runAction(() => api.deployment.rollback(selectedId.value!), '已回滚', refreshDetail)
}

async function reject(): Promise<void> {
  if (!selectedId.value) return
  await runAction(() => api.deployment.reject(selectedId.value!, '人工拒绝'), '已拒绝', refreshDetail)
}

const checklistDone = computed(() => checklist.value.filter((c) => c.done).length)
</script>

<template>
  <div class="page">
    <PageHeader title="Deployment Center" subtitle="候选版本、Canary、推广与回滚，部署后验收清单" spec="§10.15">
      <template #actions>
        <el-button :loading="candidates.loading.value" @click="refreshDetail">刷新</el-button>
      </template>
    </PageHeader>

    <el-alert
      :type="productionVersion ? 'success' : 'info'"
      :closable="false"
      show-icon
      :title="productionVersion ? `当前生产版本：${productionVersion.version || shortId(productionVersion.id)} · ${relativeTime(productionVersion.promoted_at ?? productionVersion.created_at)}` : '尚无已推广的生产版本'"
      style="margin-bottom: 12px"
    />

    <div class="split">
      <el-card shadow="never" class="left">
        <div class="muted mb">候选版本</div>
        <el-menu :default-active="selectedId ?? ''" @select="(i: string) => void selectCand(i)">
          <el-menu-item v-for="c in candidates.data.value" :key="c.id" :index="c.id">
            <div class="run-item">
              <span><StateTag :value="c.state" /></span>
              <span class="small">{{ c.candidate_type }}</span>
              <span class="muted small mono">{{ c.version || shortId(c.id) }}</span>
            </div>
          </el-menu-item>
        </el-menu>
        <el-empty v-if="!candidates.data.value.length" description="暂无候选版本" />
      </el-card>

      <div class="right" v-loading="loadingDetail">
        <template v-if="cand">
          <div class="stat-row">
            <div class="stat"><div class="label">状态</div><StateTag :value="cand.state" /></div>
            <div class="stat"><div class="label">类型</div><div class="value sm">{{ cand.candidate_type }}</div></div>
            <div class="stat"><div class="label">版本</div><div class="value sm">{{ cand.version || '—' }}</div></div>
            <div class="stat"><div class="label">Commit</div><div class="value sm mono">{{ cand.source_commit ? shortId(cand.source_commit) : '—' }}</div></div>
            <div class="stat"><div class="label">创建</div><div class="value sm">{{ relativeTime(cand.created_at) }}</div></div>
          </div>

          <el-card shadow="never" class="mt" header="版本与产物">
            <el-descriptions :column="2" border size="small">
              <el-descriptions-item label="source_ref">{{ cand.source_ref || '—' }}</el-descriptions-item>
              <el-descriptions-item label="diff_ref"><span class="mono">{{ cand.diff_ref || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="sbom_ref"><span class="mono">{{ cand.sbom_ref || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="migration_plan"><span class="mono">{{ cand.migration_plan_ref || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="rollback_plan"><span class="mono">{{ cand.rollback_plan_ref || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="evaluation_run"><span class="mono">{{ cand.evaluation_run_id || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="approval_request"><span class="mono">{{ cand.approval_request_id || '—' }}</span></el-descriptions-item>
              <el-descriptions-item label="promoted_at">{{ cand.promoted_at ? formatTime(cand.promoted_at) : '—' }}</el-descriptions-item>
            </el-descriptions>
          </el-card>

          <el-card shadow="never" class="mt" header="安全发现 / Canary 范围">
            <JsonBlock :value="cand.security_findings_jsonb" label="security_findings" />
            <JsonBlock :value="cand.canary_scope_jsonb" label="canary_scope" />
          </el-card>

          <el-card shadow="never" class="mt" header="部署后验收清单">
            <el-checkbox-group v-model="checklist" class="check-col">
              <el-checkbox v-for="c in checklist" :key="c.key" v-model="c.done" :label="c.key" size="large">{{ c.label }}</el-checkbox>
            </el-checkbox-group>
            <el-alert
              :type="checklistDone === checklist.length ? 'success' : 'warning'"
              :closable="false"
              show-icon
              :title="`验收进度 ${checklistDone} / ${checklist.length}`"
            />
          </el-card>

          <div class="toolbar mt">
            <el-button type="primary" @click="validate">校验</el-button>
            <el-button @click="canaryVisible = true">灰度 Canary</el-button>
            <el-button type="warning" @click="requestApproval">提交审批</el-button>
            <el-button type="success" @click="promote">推广</el-button>
            <el-button type="danger" @click="rollback">回滚</el-button>
            <el-button @click="reject">拒绝</el-button>
          </div>
        </template>
        <el-empty v-else description="请选择左侧候选版本" />
      </div>
    </div>

    <el-dialog v-model="canaryVisible" title="灰度 Canary" width="520px">
      <el-form label-width="110px">
        <el-form-item label="灰度比例(%)"><el-input-number v-model="canaryForm.scope_pct" :min="1" :max="100" /></el-form-item>
        <el-form-item label="账号 ID 列表"><el-input v-model="canaryForm.account_ids" placeholder="逗号分隔，留空则按比例随机" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="canaryVisible = false">取消</el-button>
        <el-button type="primary" @click="submitCanary">启动</el-button>
      </template>
    </el-dialog>
  </div>
</template>
