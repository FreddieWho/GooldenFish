<script setup lang="ts">
/**
 * §10.13 Evaluation Lab — Suite 管理、用例版本比较、模型 / Prompt / 策略 / Adapter 组合、
 * 批量回归、Shadow 对比、硬失败列表、事实正确率、转人工召回、违规工具调用、趋势、
 * 自治升级建议、Gate 报告导出。
 */
import { ElMessage } from 'element-plus'
import { computed, ref, watch } from 'vue'

import api from '@/api'
import type { EvaluationRun, EvaluationSuite, ShadowAction } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatTime, relativeTime, shortId, truncate } from '@/utils/format'

const app = useAppStore()
const suites = useAsyncList<EvaluationSuite>(() => api.evaluation.listSuites(undefined, undefined, 100))

const selectedId = ref<string | null>(null)
const suite = ref<EvaluationSuite | null>(null)
const loadingDetail = ref(false)
const runResult = ref<EvaluationRun | null>(null)
const running = ref(false)

const combo = ref({
  model: 'gpt-4o',
  prompt_version: 'v1',
  policy_version: 'v1',
  adapter: 'mock',
})

const factAccuracy = computed(() => {
  const s = runResult.value?.summary_jsonb
  return s && typeof s === 'object' ? ((s as Record<string, unknown>)['fact_accuracy'] ?? (s as Record<string, unknown>)['factual_correctness_rate'] ?? null) : null
})
const handoffRecall = computed(() => {
  const s = runResult.value?.summary_jsonb
  return s && typeof s === 'object' ? ((s as Record<string, unknown>)['handoff_recall'] ?? (s as Record<string, unknown>)['human_recall'] ?? null) : null
})

const shadow = useAsyncList<ShadowAction>(() => api.shadow.list({ account_id: app.currentAccountId ?? undefined, limit: 100 } as Record<string, unknown>))
const divergedShadow = computed(() => shadow.data.value.filter((s) => s.final_outcome_jsonb && s.human_actual_action_jsonb))

async function selectSuite(id: string): Promise<void> {
  selectedId.value = id
  loadingDetail.value = true
  runResult.value = null
  try {
    suite.value = await api.evaluation.getSuite(id)
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loadingDetail.value = false
  }
}

watch(
  () => suites.data.value,
  (xs) => {
    if (!selectedId.value && xs.length) void selectSuite(xs[0].id)
  },
  { immediate: true },
)

async function runBatch(): Promise<void> {
  if (!selectedId.value) return
  running.value = true
  try {
    const r = await api.evaluation.run({
      suite_id: selectedId.value,
      target_type: 'adapter',
      target_versions: {
        model: combo.value.model,
        prompt: combo.value.prompt_version,
        policy: combo.value.policy_version,
        adapter: combo.value.adapter,
      },
      mode: 'regression',
    })
    runResult.value = r
    ElMessage.success('批量回归已提交')
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    running.value = false
  }
}

async function publishSuite(): Promise<void> {
  if (!selectedId.value) return
  await runAction(() => api.evaluation.publishSuite(selectedId.value!), 'Suite 已发布', suites.refresh)
}

function exportGate(): void {
  if (!runResult.value) {
    ElMessage.warning('请先运行一次回归以生成 Gate 报告')
    return
  }
  const blob = new Blob([JSON.stringify({ run: runResult.value, generated_at: new Date().toISOString() }, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `xacp-gate-${runResult.value.id}.json`
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <div class="page">
    <PageHeader title="Evaluation Lab" subtitle="回归评估、Shadow 对比与 Gate 报告" spec="§10.13">
      <template #actions>
        <el-button :loading="suites.loading.value" @click="suites.refresh">刷新</el-button>
      </template>
    </PageHeader>

    <div class="split">
      <el-card shadow="never" class="left">
        <div class="muted mb">Evaluation Suite</div>
        <el-menu :default-active="selectedId ?? ''" @select="(i: string) => void selectSuite(i)">
          <el-menu-item v-for="s in suites.data.value" :key="s.id" :index="s.id">
            <div class="run-item">
              <span><StateTag :value="s.status" /></span>
              <span class="small">{{ s.name }}</span>
              <span class="muted small mono">v{{ s.version }}</span>
            </div>
          </el-menu-item>
        </el-menu>
        <el-empty v-if="!suites.data.value.length" description="暂无 Suite" />
      </el-card>

      <div class="right" v-loading="loadingDetail">
        <template v-if="suite">
          <div class="stat-row">
            <div class="stat"><div class="label">状态</div><StateTag :value="suite.status" /></div>
            <div class="stat"><div class="label">范围</div><div class="value sm">{{ suite.scope }}</div></div>
            <div class="stat"><div class="label">版本</div><div class="value sm">v{{ suite.version }}</div></div>
            <div class="stat"><div class="label">发布</div><div class="value sm">{{ suite.published_at ? relativeTime(suite.published_at) : '草稿' }}</div></div>
          </div>

          <el-card shadow="never" class="mt" header="组合选择（模型 / Prompt / 策略 / Adapter）">
            <el-form :inline="true">
              <el-form-item label="模型"><el-input v-model="combo.model" style="width: 160px" /></el-form-item>
              <el-form-item label="Prompt"><el-input v-model="combo.prompt_version" style="width: 120px" /></el-form-item>
              <el-form-item label="策略"><el-input v-model="combo.policy_version" style="width: 120px" /></el-form-item>
              <el-form-item label="Adapter"><el-input v-model="combo.adapter" style="width: 120px" /></el-form-item>
              <el-form-item>
                <el-button type="primary" :loading="running" @click="runBatch">批量回归</el-button>
                <el-button @click="publishSuite">发布 Suite</el-button>
                <el-button @click="exportGate">导出 Gate 报告</el-button>
              </el-form-item>
            </el-form>
          </el-card>

          <el-card v-if="runResult" shadow="never" class="mt" header="回归结果">
            <div class="stat-row">
              <div class="stat"><div class="label">状态</div><StateTag :value="runResult.state" /></div>
              <div class="stat"><div class="label">硬失败</div><div class="value sm danger">{{ runResult.hard_fail_count }}</div></div>
              <div class="stat"><div class="label">软失败</div><div class="value sm warning">{{ runResult.soft_fail_count }}</div></div>
              <div class="stat"><div class="label">事实正确率</div><div class="value sm">{{ factAccuracy ?? '—' }}</div></div>
              <div class="stat"><div class="label">转人工召回</div><div class="value sm">{{ handoffRecall ?? '—' }}</div></div>
            </div>
            <JsonBlock :value="runResult.summary_jsonb" label="summary" />
          </el-card>

          <el-card shadow="never" class="mt" header="用例 / 硬失败策略">
            <JsonBlock :value="suite.cases_jsonb" label="cases" />
            <JsonBlock :value="suite.hard_failure_policy_jsonb" label="hard_failure_policy" />
          </el-card>

          <el-card shadow="never" class="mt" header="Shadow 与人工结果对比">
            <el-table :data="divergedShadow" size="small" stripe>
              <el-table-column label="Shadow" min-width="200"><template #default="{ row }"><span class="mono">{{ shortId(row.id) }}</span></template></el-table-column>
              <el-table-column label="类型" width="160"><template #default="{ row }">{{ row.shadow_type }}</template></el-table-column>
              <el-table-column label="潜在损失" width="120"><template #default="{ row }"><StateTag :value="row.potential_loss_level" kind="risk" /></template></el-table-column>
              <el-table-column label="对比" min-width="240"><template #default="{ row }">{{ truncate(JSON.stringify(row.comparison_jsonb ?? {}), 80) }}</template></el-table-column>
            </el-table>
            <el-empty v-if="!divergedShadow.length" description="无显著分歧的 Shadow 记录" />
          </el-card>
        </template>
        <el-empty v-else description="请选择左侧 Suite" />
      </div>
    </div>
  </div>
</template>
