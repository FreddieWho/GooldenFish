<script setup lang="ts">
/**
 * §10.6 订单页 — 本地状态 vs 平台状态、付款/交付/退款、同步、重新查询、
 * 测试交付、人工补发（走审批）、阻断（升 P1 并熔断账号）、状态迁移、原始平台事件。
 */
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref, watch } from 'vue'

import api from '@/api'
import type { Order, OrderStateHistory } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatMoney, formatTime, relativeTime, shortId } from '@/utils/format'

const app = useAppStore()
const stateFilter = ref('')
const onlyDiverged = ref(false)

const list = useAsyncList<Order>(() =>
  app.currentAccountId
    ? api.orders.list(app.currentAccountId, stateFilter.value || undefined)
    : Promise.resolve([]),
)

watch(() => [app.currentAccountId, stateFilter.value], () => void list.refresh())

/** 本地状态与平台状态不一致即为“分歧”，需要对账（§9.11）。 */
function diverged(o: Order): boolean {
  return !!o.platform_state && o.platform_state !== o.state
}

const rows = computed(() => list.data.value.filter((o) => (onlyDiverged.value ? diverged(o) : true)))
const divergedCount = computed(() => list.data.value.filter(diverged).length)

async function sync(row: Order): Promise<void> {
  await runAction(() => api.orders.sync(row.id), '已重新查询平台状态', list.refresh)
}

async function testFulfill(row: Order): Promise<void> {
  await ElMessageBox.confirm(
    `确认对订单 ${shortId(row.id)} 执行测试交付？仅允许在已付款且为测试商品时进行。`,
    '测试交付',
    { type: 'warning' },
  )
  await runAction(() => api.orders.testFulfill(row.id), '测试交付已提交（幂等）', list.refresh)
}

// --- 对账 ---
const reconcileVisible = ref(false)
const reconcileOrder = ref<Order | null>(null)
const reconcilePlatformState = ref('')
const reconcileResult = ref<unknown>(null)

function openReconcile(row: Order): void {
  reconcileOrder.value = row
  reconcilePlatformState.value = row.platform_state ?? ''
  reconcileResult.value = null
  reconcileVisible.value = true
}

async function submitReconcile(): Promise<void> {
  if (!reconcileOrder.value) return
  try {
    reconcileResult.value = await api.orders.manualReconcile(
      reconcileOrder.value.id,
      reconcilePlatformState.value || undefined,
    )
    ElMessage.success('对账完成')
    await list.refresh()
  } catch (e) {
    reconcileResult.value = { error: (e as Error).message }
  }
}

// --- 人工补发（需审批 §10.14） ---
async function manualFulfill(row: Order): Promise<void> {
  await ElMessageBox.confirm(
    '人工补发属于真实写操作，将创建 R4 审批单，审批通过后方可执行。确认提交？',
    '人工补发',
    { type: 'warning' },
  )
  await runAction(
    () =>
      api.approvals.create({
        request_type: 'MANUAL_FULFILLMENT',
        risk_class: 'R4',
        resource_type: 'order',
        resource_id: row.id,
        requested_by: 'operator',
        requested_action: { order_id: row.id, amount: row.amount, note: '人工补发' },
        required_approvals: 1,
        ttl_seconds: 3600,
      }),
    '审批单已创建，请前往 Approval Center 处理',
  )
}

// --- 阻断 ---
async function block(row: Order): Promise<void> {
  await ElMessageBox.confirm(
    '阻断将创建 P1 异常并自动熔断该账号自动化，确认继续？',
    '阻断订单',
    { type: 'warning' },
  )
  await runAction(
    () =>
      api.incidents.create({
        severity: 'P1',
        type: 'ORDER_BLOCKED',
        title: `订单被人工阻断 · ${shortId(row.id)}`,
        account_id: row.account_id,
        order_id: row.id,
        details: { state: row.state, platform_state: row.platform_state, amount: row.amount },
        created_by: 'operator',
      }),
    '已阻断并创建 P1 异常，账号自动化已熔断',
    list.refresh,
  )
}

// --- 状态迁移 ---
const historyVisible = ref(false)
const historyRows = ref<OrderStateHistory[]>([])
const historyLoading = ref(false)
const historyOrder = ref<Order | null>(null)

async function openHistory(row: Order): Promise<void> {
  historyOrder.value = row
  historyVisible.value = true
  historyLoading.value = true
  try {
    historyRows.value = await api.orders.history(row.id)
  } catch {
    historyRows.value = []
  } finally {
    historyLoading.value = false
  }
}

// --- 原始平台事件 ---
const rawVisible = ref(false)
const rawPayload = ref<unknown>(null)

async function openRaw(row: Order): Promise<void> {
  rawVisible.value = true
  rawPayload.value = { loading: true }
  try {
    const evs = await api.events.list(row.account_id, undefined, 200)
    const related = evs.filter(
      (e) =>
        JSON.stringify(e.payload_jsonb ?? {}).includes(row.platform_order_id ?? row.id) ||
        (e.event_type ?? '').includes('ORDER'),
    )
    rawPayload.value = related.length ? related.slice(0, 20) : { note: '未找到关联原始事件' }
  } catch (e) {
    rawPayload.value = { error: (e as Error).message }
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="订单" subtitle="本地状态与平台状态一致性、交付与退款处置" spec="§10.6">
      <template #actions>
        <el-select v-model="stateFilter" placeholder="全部状态" clearable style="width: 180px">
          <el-option label="CREATED" value="CREATED" />
          <el-option label="PENDING_PAYMENT" value="PENDING_PAYMENT" />
          <el-option label="PAID" value="PAID" />
          <el-option label="FULFILLING" value="FULFILLING" />
          <el-option label="FULFILLED" value="FULFILLED" />
          <el-option label="COMPLETED" value="COMPLETED" />
          <el-option label="REFUNDING" value="REFUNDING" />
          <el-option label="CANCELLED" value="CANCELLED" />
        </el-select>
        <el-checkbox v-model="onlyDiverged">仅看状态分歧</el-checkbox>
        <el-button :loading="list.loading.value" @click="list.refresh">刷新</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="divergedCount"
      type="warning"
      show-icon
      :closable="false"
      :title="`存在 ${divergedCount} 笔订单本地状态与平台状态不一致，请执行对账`"
      style="margin-bottom: 12px"
    />
    <el-alert
      v-if="!app.currentAccountId"
      type="info"
      show-icon
      :closable="false"
      title="请先在顶部选择账号后查看订单"
      style="margin-bottom: 12px"
    />

    <div class="panel">
      <el-table v-loading="list.loading.value" :data="rows" size="small" stripe>
        <el-table-column label="订单" min-width="170">
          <template #default="{ row }">
            <div class="mono">{{ row.platform_order_id || shortId(row.id) }}</div>
            <div class="muted">{{ relativeTime(row.created_at) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="本地状态" width="140">
          <template #default="{ row }"><StateTag :value="row.state" /></template>
        </el-table-column>
        <el-table-column label="平台状态" width="150">
          <template #default="{ row }">
            <StateTag :value="row.platform_state" />
            <el-tag v-if="diverged(row)" size="small" type="danger" effect="dark" style="margin-left: 4px">分歧</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="金额" width="100">
          <template #default="{ row }">{{ formatMoney(row.amount, row.currency) }}</template>
        </el-table-column>
        <el-table-column label="付款" width="150">
          <template #default="{ row }">{{ row.paid_at ? formatTime(row.paid_at) : '未付款' }}</template>
        </el-table-column>
        <el-table-column label="交付" width="150">
          <template #default="{ row }">{{ row.fulfilled_at ? formatTime(row.fulfilled_at) : '未交付' }}</template>
        </el-table-column>
        <el-table-column label="退款" width="120">
          <template #default="{ row }"><StateTag :value="row.refund_state" /></template>
        </el-table-column>
        <el-table-column label="商品 / 买家" min-width="160">
          <template #default="{ row }">
            <div class="mono">{{ row.platform_item_id || '—' }}</div>
            <div class="muted mono">{{ row.buyer_platform_id || '—' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="最后同步" width="120">
          <template #default="{ row }">{{ relativeTime(row.last_synced_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="360" fixed="right">
          <template #default="{ row }">
            <el-button link size="small" @click="sync(row)">重新查询</el-button>
            <el-button link size="small" type="primary" @click="openReconcile(row)">对账</el-button>
            <el-button link size="small" @click="testFulfill(row)">测试交付</el-button>
            <el-button link size="small" type="warning" @click="manualFulfill(row)">人工补发</el-button>
            <el-button link size="small" type="danger" @click="block(row)">阻断</el-button>
            <el-button link size="small" @click="openHistory(row)">迁移</el-button>
            <el-button link size="small" @click="openRaw(row)">原始事件</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无订单" /></template>
      </el-table>
    </div>

    <el-dialog v-model="reconcileVisible" title="人工对账" width="620px">
      <el-form label-width="120px">
        <el-form-item label="订单">
          <span class="mono">{{ reconcileOrder?.platform_order_id || shortId(reconcileOrder?.id) }}</span>
        </el-form-item>
        <el-form-item label="本地状态"><StateTag :value="reconcileOrder?.state" /></el-form-item>
        <el-form-item label="平台真实状态">
          <el-input v-model="reconcilePlatformState" placeholder="留空则使用已同步的平台状态" />
        </el-form-item>
      </el-form>
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        title="若判定为「未付款已发货」，系统会立即创建 P0 异常并熔断全局交付能力。"
      />
      <JsonBlock v-if="reconcileResult" :value="reconcileResult" label="对账结果" />
      <template #footer>
        <el-button @click="reconcileVisible = false">关闭</el-button>
        <el-button type="primary" @click="submitReconcile">执行对账</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="historyVisible" title="订单状态迁移" width="720px">
      <el-timeline v-loading="historyLoading">
        <el-timeline-item
          v-for="h in historyRows"
          :key="h.id"
          :timestamp="formatTime(h.created_at)"
          placement="top"
        >
          <StateTag :value="h.from_state || 'INIT'" /> → <StateTag :value="h.to_state" />
          <div class="muted">{{ h.reason || '—' }} · {{ h.actor_type }}</div>
        </el-timeline-item>
      </el-timeline>
      <el-empty v-if="!historyRows.length && !historyLoading" description="暂无迁移记录" />
    </el-dialog>

    <el-dialog v-model="rawVisible" title="原始平台事件" width="720px">
      <JsonBlock :value="rawPayload" />
    </el-dialog>
  </div>
</template>
