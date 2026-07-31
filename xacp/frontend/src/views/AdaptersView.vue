<script setup lang="ts">
/**
 * §10.8 Adapter 页 — 列表、版本、能力矩阵、健康、账号绑定、最近成功/失败调用、
 * 协议变化检测、切换主 Adapter、只读探针、写入探针。
 */
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref } from 'vue'

import api from '@/api'
import type { AdapterInfo, AuditLog } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatTime, relativeTime } from '@/utils/format'

const app = useAppStore()

const adapters = useAsyncList<AdapterInfo>(async () => {
  const names = await api.adapters.list()
  return Promise.all(names.map((n) => api.adapters.get(n)))
})

const accounts = useAsyncList(() => api.accounts.list(), { silent: true })
const audits = useAsyncList<AuditLog>(() => api.audit.list({ limit: 200 }), { silent: true })

const selected = ref<string | null>(null)
const active = computed(() => adapters.data.value.find((a) => a.adapter_type === selected.value) ?? null)

const rows = computed(() =>
  adapters.data.value.map((info) => {
    const caps = Object.entries(info.capabilities ?? {})
    const supported = caps.filter(([, v]) => v).length
    const bound = accounts.data.value.filter((a) => a.adapter_type === info.adapter_type)
    return {
      adapter_type: info.adapter_type,
      supported,
      total: caps.length,
      coverage: caps.length ? Math.round((supported / caps.length) * 100) : 0,
      bound: bound.length,
      boundNames: bound.map((a) => a.name).join('、') || '—',
      healthy: supported > 0,
    }
  }),
)

function onRowClick(row: { adapter_type: string }): void {
  selected.value = row.adapter_type
}

/** 能力矩阵（方法级支持情况）。 */
const capabilityRows = computed(() =>
  Object.entries(active.value?.capabilities ?? {}).map(([method, ok]) => ({ method, ok })),
)

/** 最近成功 / 失败调用：从审计流中筛出该 Adapter 相关记录。 */
function adapterAudits(adapterType: string, result?: string): AuditLog[] {
  return audits.data.value.filter((a) => {
    const blob = `${a.action ?? ''} ${JSON.stringify(a.detail_jsonb ?? {})}`.toLowerCase()
    if (!blob.includes(adapterType.toLowerCase())) return false
    return result ? a.result === result : true
  })
}

const lastSuccess = computed(() => (active.value ? adapterAudits(active.value.adapter_type, 'SUCCESS')[0] : null))
const lastFailure = computed(() => (active.value ? adapterAudits(active.value.adapter_type, 'FAILURE')[0] : null))

/**
 * 协议变化检测：对比注册表当前能力矩阵与上次快照（localStorage）。
 * 出现方法增删或支持状态翻转即视为协议变化，需要人工确认后再自动化。
 */
const SNAPSHOT_KEY = 'xacp.adapter.capabilities'

const protocolDrift = computed(() => {
  const raw = localStorage.getItem(SNAPSHOT_KEY)
  if (!raw) return []
  let prev: Record<string, Record<string, boolean>>
  try {
    prev = JSON.parse(raw)
  } catch {
    return []
  }
  const out: { adapter: string; method: string; before: string; after: string }[] = []
  for (const info of adapters.data.value) {
    const before = prev[info.adapter_type]
    if (!before) continue
    const keys = new Set([...Object.keys(before), ...Object.keys(info.capabilities ?? {})])
    for (const k of keys) {
      const b = before[k]
      const a = info.capabilities?.[k]
      if (b !== a) {
        out.push({
          adapter: info.adapter_type,
          method: k,
          before: b === undefined ? '不存在' : String(b),
          after: a === undefined ? '不存在' : String(a),
        })
      }
    }
  }
  return out
})

function acceptSnapshot(): void {
  const snap: Record<string, Record<string, boolean>> = {}
  for (const info of adapters.data.value) snap[info.adapter_type] = info.capabilities ?? {}
  localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(snap))
  ElMessage.success('已确认当前协议快照为基线')
}

// --- 探针 ---
const probeVisible = ref(false)
const probeTitle = ref('')
const probeResult = ref<unknown>(null)

async function readProbe(adapterType: string): Promise<void> {
  probeTitle.value = `只读探针 · ${adapterType}`
  probeVisible.value = true
  probeResult.value = { running: true }
  try {
    probeResult.value = await api.adapters.health(adapterType)
  } catch (e) {
    probeResult.value = { error: (e as Error).message }
  }
}

/** 写入探针：真实写操作，必须走审批（§10.14），此处只创建审批单。 */
async function writeProbe(adapterType: string): Promise<void> {
  await ElMessageBox.confirm(
    '写入探针会对平台产生真实副作用，必须经人工审批。将创建 R4 审批单，确认继续？',
    '写入探针',
    { type: 'warning' },
  )
  await runAction(
    () =>
      api.approvals.create({
        request_type: 'ADAPTER_WRITE_PROBE',
        risk_class: 'R4',
        resource_type: 'adapter',
        resource_id: adapterType,
        requested_by: 'operator',
        requested_action: { adapter_type: adapterType, probe: 'write' },
        required_approvals: 1,
        ttl_seconds: 1800,
      }),
    '写入探针审批单已创建',
  )
}

/** 切换主 Adapter：改变账号的 adapter_type 绑定。 */
const switchVisible = ref(false)
const switchAccountId = ref<string | null>(null)
const switchTarget = ref('')

function openSwitch(adapterType: string): void {
  switchTarget.value = adapterType
  switchAccountId.value = app.currentAccountId
  switchVisible.value = true
}

async function submitSwitch(): Promise<void> {
  if (!switchAccountId.value) return
  await ElMessageBox.confirm('切换主 Adapter 会改变账号的所有平台交互实现，确认继续？', '切换主 Adapter', {
    type: 'warning',
  })
  await runAction(
    () => api.accounts.update(switchAccountId.value!, { adapter_type: switchTarget.value }),
    '主 Adapter 已切换',
    async () => {
      await accounts.refresh()
      await app.loadAccounts()
    },
  )
  switchVisible.value = false
}

// --- 调用记录 ---
const callsVisible = ref(false)
const callsRows = ref<AuditLog[]>([])

function openCalls(adapterType: string): void {
  callsRows.value = adapterAudits(adapterType)
  callsVisible.value = true
}
</script>

<template>
  <div class="page">
    <PageHeader title="Adapter" subtitle="平台适配层能力矩阵、健康探针与协议变化检测" spec="§10.8">
      <template #actions>
        <el-button :loading="adapters.loading.value" @click="adapters.refresh">刷新</el-button>
        <el-button @click="acceptSnapshot">确认协议基线</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="protocolDrift.length"
      type="error"
      show-icon
      :closable="false"
      :title="`检测到 ${protocolDrift.length} 处协议变化，自动化前请人工确认`"
      style="margin-bottom: 12px"
    >
      <ul class="drift">
        <li v-for="d in protocolDrift" :key="`${d.adapter}.${d.method}`">
          <code>{{ d.adapter }}.{{ d.method }}</code>：{{ d.before }} → {{ d.after }}
        </li>
      </ul>
    </el-alert>

    <div class="panel">
      <el-table
        v-loading="adapters.loading.value"
        :data="rows"
        size="small"
        stripe
        highlight-current-row
        @row-click="onRowClick"
      >
        <el-table-column label="Adapter" min-width="140">
          <template #default="{ row }">
            <b>{{ row.adapter_type }}</b>
          </template>
        </el-table-column>
        <el-table-column label="能力覆盖" width="200">
          <template #default="{ row }">
            <el-progress :percentage="row.coverage" :stroke-width="10" />
            <span class="muted">{{ row.supported }} / {{ row.total }} 个方法</span>
          </template>
        </el-table-column>
        <el-table-column label="健康" width="100">
          <template #default="{ row }">
            <StateTag :value="row.healthy ? 'HEALTHY' : 'DEGRADED'" />
          </template>
        </el-table-column>
        <el-table-column label="账号绑定" min-width="180">
          <template #default="{ row }">
            <div>{{ row.bound }} 个</div>
            <div class="muted">{{ row.boundNames }}</div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="330" fixed="right">
          <template #default="{ row }">
            <el-button link size="small" @click.stop="selected = row.adapter_type">能力矩阵</el-button>
            <el-button link size="small" type="primary" @click.stop="readProbe(row.adapter_type)">只读探针</el-button>
            <el-button link size="small" type="danger" @click.stop="writeProbe(row.adapter_type)">写入探针</el-button>
            <el-button link size="small" @click.stop="openCalls(row.adapter_type)">调用记录</el-button>
            <el-button link size="small" type="warning" @click.stop="openSwitch(row.adapter_type)">设为主</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="未注册任何 Adapter" /></template>
      </el-table>
    </div>

    <div v-if="active" class="cols">
      <div class="panel">
        <h3>能力矩阵 · {{ active.adapter_type }}</h3>
        <el-table :data="capabilityRows" size="small" stripe max-height="340">
          <el-table-column prop="method" label="方法" min-width="200" />
          <el-table-column label="支持" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.ok ? 'success' : 'info'" effect="plain">
                {{ row.ok ? '已实现' : '未实现' }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div class="panel">
        <h3>最近调用</h3>
        <div class="kv">
          <span>最近成功</span>
          <span>
            <template v-if="lastSuccess">{{ lastSuccess.action }} · {{ relativeTime(lastSuccess.created_at) }}</template>
            <template v-else>暂无记录</template>
          </span>
          <span>最近失败</span>
          <span>
            <template v-if="lastFailure">{{ lastFailure.action }} · {{ relativeTime(lastFailure.created_at) }}</template>
            <template v-else>暂无记录</template>
          </span>
        </div>
        <JsonBlock :value="lastFailure?.detail_jsonb ?? null" label="最近失败详情" />
      </div>
    </div>

    <el-dialog v-model="probeVisible" :title="probeTitle" width="640px">
      <JsonBlock :value="probeResult" label="探针结果" />
    </el-dialog>

    <el-dialog v-model="callsVisible" title="Adapter 调用记录" width="760px">
      <el-table :data="callsRows" size="small" stripe max-height="420">
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="action" label="动作" min-width="200" />
        <el-table-column label="结果" width="110">
          <template #default="{ row }"><StateTag :value="row.result" /></template>
        </el-table-column>
        <el-table-column label="详情" width="90">
          <template #default="{ row }">
            <el-popover width="480" trigger="click">
              <template #reference><el-button link size="small">查看</el-button></template>
              <JsonBlock :value="row.detail_jsonb" />
            </el-popover>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无调用记录" /></template>
      </el-table>
    </el-dialog>

    <el-dialog v-model="switchVisible" title="切换主 Adapter" width="480px">
      <el-form label-width="110px">
        <el-form-item label="目标 Adapter">
          <el-tag>{{ switchTarget }}</el-tag>
        </el-form-item>
        <el-form-item label="应用到账号">
          <el-select v-model="switchAccountId" placeholder="选择账号" style="width: 100%">
            <el-option v-for="a in accounts.data.value" :key="a.id" :label="a.name" :value="a.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="switchVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!switchAccountId" @click="submitSwitch">切换</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.drift {
  margin: 6px 0 0;
  padding-left: 18px;
  font-size: 12px;
}

@media (max-width: 1100px) {
  .cols {
    grid-template-columns: 1fr;
  }
}
</style>
