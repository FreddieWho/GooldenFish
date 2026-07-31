<script setup lang="ts">
/**
 * 对账与告警（§9.11 / §17.3 / §18.7）— 对账运行、异常列表与解决；告警列表与测试；
 * 故障注入列表 / 注入 / 撤销 / 过期。
 */
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref } from 'vue'

import api from '@/api'
import type { AlertRecord, FaultInjection, ReconciliationException } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatTime, relativeTime, shortId } from '@/utils/format'

const app = useAppStore()
const activeTab = ref('reconciliation')

// --- 对账 ---
const exceptions = useAsyncList<ReconciliationException>(() =>
  api.reconciliation.exceptions(app.currentAccountId ?? undefined, undefined),
)
const unresolvedCount = computed(() => exceptions.data.value.filter((e) => !e.resolved).length)

async function resolveException(row: ReconciliationException): Promise<void> {
  await runAction(
    () => api.reconciliation.resolve(row.id, '人工核实并已处置'),
    '异常已标记为已解决',
    exceptions.refresh,
  )
}

const runVisible = ref(false)
const runAccountId = ref('')
const runText = ref('')
const runResult = ref<unknown>(null)

function openRun(): void {
  runAccountId.value = app.currentAccountId ?? ''
  runText.value = ''
  runResult.value = null
  runVisible.value = true
}

async function submitRun(): Promise<void> {
  if (!runAccountId.value) {
    ElMessage.warning('请选择账号')
    return
  }
  let platformOrders: Record<string, unknown>[]
  try {
    platformOrders = JSON.parse(runText.value || '[]')
    if (!Array.isArray(platformOrders)) throw new Error('必须是数组')
  } catch (e) {
    ElMessage.error(`平台订单快照 JSON 解析失败：${(e as Error).message}`)
    return
  }
  try {
    runResult.value = await api.reconciliation.run(runAccountId.value, platformOrders)
    ElMessage.success('对账完成')
    await exceptions.refresh()
  } catch (e) {
    runResult.value = { error: (e as Error).message }
  }
}

// --- 告警 ---
const alerts = useAsyncList<AlertRecord>(() => api.alerts.list(undefined, undefined))
const alertVisible = ref(false)
const alertForm = ref({ severity: 'P3', title: '测试告警', body: '来自控制平面测试', channel: 'email' })

async function testAlert(): Promise<void> {
  await runAction(
    () =>
      api.alerts.test({
        severity: alertForm.value.severity,
        title: alertForm.value.title,
        body: alertForm.value.body,
        channels: [alertForm.value.channel],
      }),
    '测试告警已派发',
    alerts.refresh,
  )
}

// --- 故障注入 ---
const faults = useAsyncList<FaultInjection>(() => api.faults.list(true))
const injectVisible = ref(false)
const injectForm = ref({
  fault_type: 'ADAPTER_TIMEOUT',
  target: 'mock',
  scope: 'account',
  ttl_seconds: 300,
  config: '{}',
})

async function injectFault(): Promise<void> {
  let config: Record<string, unknown> = {}
  try {
    config = JSON.parse(injectForm.value.config || '{}')
  } catch {
    ElMessage.error('配置 JSON 解析失败')
    return
  }
  await runAction(
    () =>
      api.faults.inject({
        fault_type: injectForm.value.fault_type,
        target: injectForm.value.target,
        scope: injectForm.value.scope,
        account_id: app.currentAccountId,
        config,
        ttl_seconds: injectForm.value.ttl_seconds,
      }),
    '故障已注入（仅对模拟事件生效）',
    () => {
      injectVisible.value = false
      faults.refresh()
    },
  )
}

async function revokeFault(row: FaultInjection): Promise<void> {
  await runAction(() => api.faults.revoke(row.id), '故障已撤销', faults.refresh)
}

async function expireDue(): Promise<void> {
  await runAction(() => api.faults.expireDue(), '已清理过期故障', faults.refresh)
}
</script>

<template>
  <div class="page">
    <PageHeader title="对账与告警" subtitle="状态一致性、告警派发与故障注入（仅模拟事件）" spec="§9.11 / §17.3 / §18.7">
      <template #actions>
        <el-button :loading="exceptions.loading.value || alerts.loading.value || faults.loading.value" @click="() => { exceptions.refresh(); alerts.refresh(); faults.refresh() }">刷新</el-button>
      </template>
    </PageHeader>

    <el-tabs v-model="activeTab">
      <!-- 对账 -->
      <el-tab-pane label="对账异常" name="reconciliation">
        <el-alert v-if="unresolvedCount" type="warning" show-icon :closable="false" :title="`${unresolvedCount} 个对账异常待解决`" style="margin-bottom: 12px" />
        <div class="toolbar">
          <el-button type="primary" @click="openRun">运行对账</el-button>
        </div>
        <div class="panel">
          <el-table v-loading="exceptions.loading.value" :data="exceptions.data.value" size="small" stripe>
            <el-table-column label="异常类型" width="160"><template #default="{ row }"><span class="mono">{{ row.exception_type }}</span></template></el-table-column>
            <el-table-column label="对象" min-width="180">
              <template #default="{ row }">
                <div class="mono">{{ row.entity_id }}</div>
                <div class="muted">{{ row.entity_type }}</div>
              </template>
            </el-table-column>
            <el-table-column label="本地" width="130"><template #default="{ row }"><StateTag :value="row.local_state" /></template></el-table-column>
            <el-table-column label="平台" width="130"><template #default="{ row }"><StateTag :value="row.platform_state" /></template></el-table-column>
            <el-table-column label="说明" min-width="200"><template #default="{ row }">{{ row.detail || '—' }}</template></el-table-column>
            <el-table-column label="状态" width="120"><template #default="{ row }"><StateTag :value="row.resolved ? 'RESOLVED' : 'OPEN'" /></template></el-table-column>
            <el-table-column label="检测" width="150"><template #default="{ row }">{{ relativeTime(row.detected_at) }}</template></el-table-column>
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button v-if="!row.resolved" link size="small" type="success" @click="resolveException(row)">解决</el-button>
              </template>
            </el-table-column>
            <template #empty><el-empty description="暂无对账异常" /></template>
          </el-table>
        </div>
      </el-tab-pane>

      <!-- 告警 -->
      <el-tab-pane label="告警" name="alerts">
        <div class="toolbar">
          <el-button type="primary" @click="alertVisible = true">测试派发</el-button>
        </div>
        <div class="panel">
          <el-table v-loading="alerts.loading.value" :data="alerts.data.value" size="small" stripe>
            <el-table-column label="优先级" width="100"><template #default="{ row }"><StateTag :value="row.severity" kind="severity" /></template></el-table-column>
            <el-table-column label="标题" min-width="220"><template #default="{ row }">{{ row.title }}</template></el-table-column>
            <el-table-column label="渠道" width="120"><template #default="{ row }">{{ row.channel }}</template></el-table-column>
            <el-table-column label="目标" width="160"><template #default="{ row }"><span class="mono">{{ row.target || '—' }}</span></template></el-table-column>
            <el-table-column label="状态" width="120"><template #default="{ row }"><StateTag :value="row.status" /></template></el-table-column>
            <el-table-column label="派发" width="160"><template #default="{ row }">{{ row.sent_at ? formatTime(row.sent_at) : '未派发' }}</template></el-table-column>
            <template #empty><el-empty description="暂无告警" /></template>
          </el-table>
        </div>
      </el-tab-pane>

      <!-- 故障注入 -->
      <el-tab-pane label="故障注入" name="faults">
        <div class="toolbar">
          <el-button type="primary" @click="injectVisible = true">注入故障</el-button>
          <el-button @click="expireDue">清理过期</el-button>
        </div>
        <div class="panel">
          <el-table v-loading="faults.loading.value" :data="faults.data.value" size="small" stripe>
            <el-table-column label="类型" width="200"><template #default="{ row }"><span class="mono">{{ row.fault_type }}</span></template></el-table-column>
            <el-table-column label="目标" width="140"><template #default="{ row }">{{ row.target || '—' }}</template></el-table-column>
            <el-table-column label="范围" width="100"><template #default="{ row }">{{ row.scope }}</template></el-table-column>
            <el-table-column label="配置" min-width="200"><template #default="{ row }"><span class="muted mono">{{ shortId(row.id) }}</span></template></el-table-column>
            <el-table-column label="过期" width="160"><template #default="{ row }">{{ row.expires_at ? relativeTime(row.expires_at) : '—' }}</template></el-table-column>
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button link size="small" type="danger" @click="revokeFault(row)">撤销</el-button>
              </template>
            </el-table-column>
            <template #empty><el-empty description="当前无活跃故障注入" /></template>
          </el-table>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="runVisible" title="运行对账" width="640px">
      <el-form label-width="80px">
        <el-form-item label="账号">
          <el-select v-model="runAccountId" placeholder="选择账号" filterable style="width: 100%">
            <el-option v-for="a in app.accounts" :key="a.id" :label="a.name" :value="a.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="平台快照">
          <el-input v-model="runText" type="textarea" :rows="8" placeholder='[{"platform_order_id":"...","state":"PAID"}]' />
        </el-form-item>
      </el-form>
      <JsonBlock v-if="runResult" :value="runResult" label="对账结果" />
      <template #footer>
        <el-button @click="runVisible = false">关闭</el-button>
        <el-button type="primary" @click="submitRun">执行对账</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="alertVisible" title="测试派发告警" width="520px">
      <el-form label-width="80px">
        <el-form-item label="优先级">
          <el-select v-model="alertForm.severity" style="width: 100%">
            <el-option label="P0" value="P0" /><el-option label="P1" value="P1" />
            <el-option label="P2" value="P2" /><el-option label="P3" value="P3" />
          </el-select>
        </el-form-item>
        <el-form-item label="标题"><el-input v-model="alertForm.title" /></el-form-item>
        <el-form-item label="内容"><el-input v-model="alertForm.body" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="渠道"><el-input v-model="alertForm.channel" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="alertVisible = false">取消</el-button>
        <el-button type="primary" @click="testAlert">派发</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="injectVisible" title="注入故障（仅模拟事件）" width="560px">
      <el-alert type="info" :closable="false" show-icon title="故障注入仅作用于受控的模拟/测试事件，不会影响真实平台交互。" style="margin-bottom: 12px" />
      <el-form label-width="90px">
        <el-form-item label="故障类型">
          <el-select v-model="injectForm.fault_type" style="width: 100%">
            <el-option label="ADAPTER_TIMEOUT 适配器超时" value="ADAPTER_TIMEOUT" />
            <el-option label="PROCESS_CRASH 进程中断" value="PROCESS_CRASH" />
            <el-option label="TOKEN_EXPIRED 令牌失效" value="TOKEN_EXPIRED" />
            <el-option label="DUPLICATE_EVENT 重复事件" value="DUPLICATE_EVENT" />
            <el-option label="PAYMENT_EVENT 付款事件" value="PAYMENT_EVENT" />
            <el-option label="REFUND_EVENT 退款事件" value="REFUND_EVENT" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标"><el-input v-model="injectForm.target" /></el-form-item>
        <el-form-item label="范围"><el-input v-model="injectForm.scope" /></el-form-item>
        <el-form-item label="TTL(秒)"><el-input-number v-model="injectForm.ttl_seconds" :min="10" :max="86400" /></el-form-item>
        <el-form-item label="配置 JSON"><el-input v-model="injectForm.config" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="injectVisible = false">取消</el-button>
        <el-button type="primary" @click="injectFault">注入</el-button>
      </template>
    </el-dialog>
  </div>
</template>
