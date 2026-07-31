<script setup lang="ts">
/**
 * §10.3 账号页 · 列表
 * 列：账号名 / 闲鱼 ID / 状态 / Adapter / Cookie 到期 / WebSocket / 最后事件 /
 *     自动化开关 / 风控状态。
 */
import { ElMessageBox } from 'element-plus'
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import api from '@/api'
import type { Account } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { relativeTime, shortId } from '@/utils/format'

const router = useRouter()
const app = useAppStore()
const keyword = ref('')
const statusFilter = ref<string>('')

const list = useAsyncList<Account>(() => api.accounts.list())

const rows = computed(() =>
  list.data.value.filter((a) => {
    if (statusFilter.value && a.status !== statusFilter.value) return false
    if (!keyword.value) return true
    const kw = keyword.value.toLowerCase()
    return (
      a.name.toLowerCase().includes(kw) ||
      (a.platform_user_id ?? '').toLowerCase().includes(kw) ||
      a.id.toLowerCase().includes(kw)
    )
  }),
)

/** Cookie 到期与 WebSocket 状态由 risk_metadata_jsonb 携带（Adapter 上报）。 */
function meta(row: Account, key: string): string {
  const v = (row.risk_metadata_jsonb ?? {})[key]
  return v === undefined || v === null ? '—' : String(v)
}

function cookieExpiry(row: Account): string {
  const raw = meta(row, 'cookie_expires_at')
  return raw === '—' ? '—' : relativeTime(raw)
}

function wsState(row: Account): string {
  const raw = meta(row, 'websocket')
  return raw === '—' ? (row.status === 'ACTIVE' ? 'UNKNOWN' : 'OFFLINE') : raw
}

function riskState(row: Account): string {
  const raw = meta(row, 'risk_state')
  if (raw !== '—') return raw
  return row.status === 'RISK_CONTROLLED' ? 'RISK_CONTROLLED' : 'NORMAL'
}

async function refreshAll(): Promise<void> {
  await list.refresh()
  await app.loadAccounts()
}

async function toggleAutomation(row: Account): Promise<void> {
  const next = !row.automation_enabled
  await runAction(
    () => (next ? api.accounts.start(row.id) : api.accounts.pause(row.id)),
    next ? `已开启 ${row.name} 自动化` : `已暂停 ${row.name} 自动化`,
    refreshAll,
  )
}

async function setReadOnly(row: Account): Promise<void> {
  await ElMessageBox.confirm(`确认将「${row.name}」切换为只读模式？写操作将全部拒绝。`, '只读模式', {
    type: 'warning',
  })
  await runAction(() => api.accounts.readOnly(row.id), '已切换为只读模式', refreshAll)
}

// --- 新建账号 ---
const createVisible = ref(false)
const creating = ref(false)
const form = reactive({ name: '', adapter_type: 'mock', platform_user_id: '', adapter_account_ref: '' })

async function submitCreate(): Promise<void> {
  creating.value = true
  try {
    await runAction(
      () =>
        api.accounts.create({
          name: form.name,
          adapter_type: form.adapter_type,
          platform_user_id: form.platform_user_id || null,
          adapter_account_ref: form.adapter_account_ref || null,
        }),
      '账号已创建',
      refreshAll,
    )
    createVisible.value = false
    form.name = ''
    form.platform_user_id = ''
    form.adapter_account_ref = ''
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="账号" subtitle="闲鱼账号接入、自动化开关与风控状态" spec="§10.3">
      <template #actions>
        <el-input v-model="keyword" placeholder="搜索账号名 / 闲鱼 ID" clearable style="width: 220px" />
        <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 150px">
          <el-option label="ACTIVE" value="ACTIVE" />
          <el-option label="PAUSED" value="PAUSED" />
          <el-option label="READ_ONLY" value="READ_ONLY" />
          <el-option label="RISK_CONTROLLED" value="RISK_CONTROLLED" />
          <el-option label="DISABLED" value="DISABLED" />
        </el-select>
        <el-button :loading="list.loading.value" @click="refreshAll">刷新</el-button>
        <el-button type="primary" @click="createVisible = true">接入账号</el-button>
      </template>
    </PageHeader>

    <div class="panel">
      <el-table v-loading="list.loading.value" :data="rows" size="small" stripe>
        <el-table-column label="账号名" min-width="150">
          <template #default="{ row }">
            <el-link type="primary" @click="router.push(`/accounts/${row.id}`)">{{ row.name }}</el-link>
            <div class="muted mono">{{ shortId(row.id) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="闲鱼 ID" min-width="130">
          <template #default="{ row }">
            <span class="mono">{{ row.platform_user_id || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="130">
          <template #default="{ row }"><StateTag :value="row.status" /></template>
        </el-table-column>
        <el-table-column label="Adapter" width="110">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.adapter_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Cookie 到期" width="120">
          <template #default="{ row }">{{ cookieExpiry(row) }}</template>
        </el-table-column>
        <el-table-column label="WebSocket" width="120">
          <template #default="{ row }"><StateTag :value="wsState(row)" /></template>
        </el-table-column>
        <el-table-column label="最后事件" width="120">
          <template #default="{ row }">{{ relativeTime(row.last_event_at) }}</template>
        </el-table-column>
        <el-table-column label="自动化" width="90">
          <template #default="{ row }">
            <el-switch :model-value="row.automation_enabled" @change="toggleAutomation(row)" />
          </template>
        </el-table-column>
        <el-table-column label="写开关" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.write_enabled ? 'danger' : 'info'" effect="plain">
              {{ row.write_enabled ? '开启' : '关闭' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="风控" width="140">
          <template #default="{ row }"><StateTag :value="riskState(row)" /></template>
        </el-table-column>
        <el-table-column label="操作" width="170" fixed="right">
          <template #default="{ row }">
            <el-button link size="small" @click="router.push(`/accounts/${row.id}`)">详情</el-button>
            <el-button link size="small" type="warning" @click="setReadOnly(row)">只读</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无账号" /></template>
      </el-table>
    </div>

    <el-dialog v-model="createVisible" title="接入账号" width="480px">
      <el-form label-width="110px">
        <el-form-item label="账号名"><el-input v-model="form.name" placeholder="运营可识别的名称" /></el-form-item>
        <el-form-item label="Adapter">
          <el-select v-model="form.adapter_type" style="width: 100%">
            <el-option label="mock（本地模拟）" value="mock" />
            <el-option label="playwright" value="playwright" />
            <el-option label="openapi" value="openapi" />
          </el-select>
        </el-form-item>
        <el-form-item label="闲鱼 ID"><el-input v-model="form.platform_user_id" placeholder="可留空，登录后回填" /></el-form-item>
        <el-form-item label="Adapter Ref"><el-input v-model="form.adapter_account_ref" placeholder="可选" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" :disabled="!form.name" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>
