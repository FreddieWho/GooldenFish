<script setup lang="ts">
/**
 * §10.14 Approval Center — 集中展示所有需人工授权的动作（网络权限 / 真实凭证 / 首次写操作 /
 * 发布改价 / 测试交付 / 自治升级 / Adapter 切换 / 解除熔断 / 灰度部署 / R4·R5 工具调用）。
 * 必须显示操作对象、预期副作用、证据、回滚方式、有效期与审批链；审批有过期时间，禁止永久通行证。
 */
import { ElMessage } from 'element-plus'
import { computed, ref } from 'vue'

import api from '@/api'
import type { ApprovalRequest } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { formatTime, relativeTime, shortId, truncate } from '@/utils/format'

const statusFilter = ref('')
const riskFilter = ref('')

const list = useAsyncList<ApprovalRequest>(() =>
  api.approvals.list(statusFilter.value || undefined, riskFilter.value || undefined, 100),
)

const pendingCount = computed(() => list.data.value.filter((a) => a.status === 'PENDING').length)
const expiredCount = computed(
  () => list.data.value.filter((a) => a.status === 'PENDING' && a.expires_at && new Date(a.expires_at).getTime() < Date.now()).length,
)

const detailVisible = ref(false)
const detail = ref<ApprovalRequest | null>(null)
function openDetail(row: ApprovalRequest): void {
  detail.value = row
  detailVisible.value = true
}

async function decide(id: string, kind: 'approve' | 'reject'): Promise<void> {
  const reason = kind === 'reject' ? '人工驳回' : '人工批准'
  await runAction(
    () => (kind === 'approve' ? api.approvals.approve(id, { reason }) : api.approvals.reject(id, { reason })),
    kind === 'approve' ? '已批准' : '已驳回',
    list.refresh,
  )
}

async function revoke(row: ApprovalRequest): Promise<void> {
  await runAction(() => api.approvals.revoke(row.id, { reason: '撤回授权申请' }), '已撤回', list.refresh)
}

function isExpired(a: ApprovalRequest): boolean {
  return a.status === 'PENDING' && !!a.expires_at && new Date(a.expires_at).getTime() < Date.now()
}
</script>

<template>
  <div class="page">
    <PageHeader title="Approval Center" subtitle="集中审批受约束的写操作与权限升级；所有授权均带有效期，禁止永久通行证" spec="§10.14">
      <template #actions>
        <el-select v-model="riskFilter" placeholder="全部风险" clearable style="width: 150px">
          <el-option v-for="r in ['R0','R1','R2','R3','R4','R5']" :key="r" :label="r" :value="r" />
        </el-select>
        <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 150px">
          <el-option label="PENDING" value="PENDING" />
          <el-option label="APPROVED" value="APPROVED" />
          <el-option label="REJECTED" value="REJECTED" />
          <el-option label="REVOKED" value="REVOKED" />
          <el-option label="EXPIRED" value="EXPIRED" />
        </el-select>
        <el-button :loading="list.loading.value" @click="list.refresh">刷新</el-button>
      </template>
    </PageHeader>

    <div class="stat-row">
      <el-alert v-if="expiredCount" type="error" show-icon :closable="false" :title="`${expiredCount} 个待审批项已过期，需重新发起`" style="flex: 1" />
      <el-alert v-else-if="pendingCount" type="warning" show-icon :closable="false" :title="`${pendingCount} 个待审批项`" style="flex: 1" />
      <el-alert v-else type="success" show-icon :closable="false" title="无待审批项" style="flex: 1" />
    </div>

    <div class="panel">
      <el-table v-loading="list.loading.value" :data="list.data.value" size="small" stripe>
        <el-table-column label="类型" min-width="220"><template #default="{ row }"><span class="mono">{{ row.request_type }}</span></template></el-table-column>
        <el-table-column label="风险" width="100"><template #default="{ row }"><StateTag :value="row.risk_class" kind="risk" /></template></el-table-column>
        <el-table-column label="对象" min-width="200">
          <template #default="{ row }">
            <span class="muted">{{ row.resource_type || '—' }}</span>
            <span class="mono">{{ row.resource_id ? shortId(row.resource_id) : '' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="130"><template #default="{ row }"><StateTag :value="isExpired(row) ? 'EXPIRED' : row.status" /></template></el-table-column>
        <el-table-column label="有效期" width="160"><template #default="{ row }"><span :class="{ danger: isExpired(row) }">{{ row.expires_at ? relativeTime(row.expires_at) : '—' }}</span></template></el-table-column>
        <el-table-column label="审批链" width="160"><template #default="{ row }">{{ Array.isArray(row.approved_by_jsonb) ? row.approved_by_jsonb.length : 0 }} / {{ row.required_approvals }}</template></el-table-column>
        <el-table-column label="创建" width="150"><template #default="{ row }">{{ relativeTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" width="260" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status === 'PENDING'" link size="small" type="success" @click="decide(row.id, 'approve')">批准</el-button>
            <el-button v-if="row.status === 'PENDING'" link size="small" type="danger" @click="decide(row.id, 'reject')">驳回</el-button>
            <el-button v-if="row.status === 'PENDING'" link size="small" @click="revoke(row)">撤回</el-button>
            <el-button link size="small" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无审批单" /></template>
      </el-table>
    </div>

    <el-dialog v-model="detailVisible" title="审批详情" width="760px">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="类型">{{ detail.request_type }}</el-descriptions-item>
          <el-descriptions-item label="风险"><StateTag :value="detail.risk_class" kind="risk" /></el-descriptions-item>
          <el-descriptions-item label="对象">{{ detail.resource_type || '—' }} · {{ detail.resource_id || '—' }}</el-descriptions-item>
          <el-descriptions-item label="请求者">{{ detail.requested_by || '—' }}</el-descriptions-item>
          <el-descriptions-item label="状态"><StateTag :value="isExpired(detail) ? 'EXPIRED' : detail.status" /></el-descriptions-item>
          <el-descriptions-item label="有效期">{{ detail.expires_at ? formatTime(detail.expires_at) : '—' }}</el-descriptions-item>
          <el-descriptions-item label="驳回人">{{ detail.rejected_by || '—' }}</el-descriptions-item>
          <el-descriptions-item label="决定说明">{{ detail.decision_reason || '—' }}</el-descriptions-item>
        </el-descriptions>
        <JsonBlock :value="detail.requested_action_jsonb" label="预期副作用（requested_action）" />
        <JsonBlock :value="detail.evidence_refs_jsonb" label="证据（evidence_refs）" />
        <JsonBlock :value="{ rollback: truncate(JSON.stringify(detail.requested_action_jsonb ?? {}), 200) }" label="回滚方式（随动作定义）" />
        <JsonBlock :value="detail.approved_by_jsonb" label="审批链" />
      </template>
    </el-dialog>
  </div>
</template>
