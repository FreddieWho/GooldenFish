<script setup lang="ts">
/**
 * §10.3 账号详情 — 登录态 / Cookie 更新 / 二维码登录 / 浏览器 Profile /
 * 启停 / 只读模式 / 熔断 / 恢复 / 最近健康检查 / 原始错误 / 账号操作审计。
 */
import { ElMessageBox } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import api from '@/api'
import type { Account } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { formatTime, relativeTime } from '@/utils/format'

const route = useRoute()
const accountId = String(route.params.id)

const account = ref<Account | null>(null)
const loading = ref(false)
const health = ref<Record<string, unknown> | null>(null)
const healthLoading = ref(false)

const audits = useAsyncList(() => api.audit.list({ target_id: accountId, limit: 100 }), { silent: true })

async function load(): Promise<void> {
  loading.value = true
  try {
    account.value = await api.accounts.get(accountId)
  } finally {
    loading.value = false
  }
}

async function checkHealth(): Promise<void> {
  healthLoading.value = true
  try {
    health.value = await api.accounts.health(accountId)
  } catch (e) {
    health.value = { error: (e as Error).message }
  } finally {
    healthLoading.value = false
  }
}

onMounted(async () => {
  await load()
  await checkHealth()
})

async function after(): Promise<void> {
  await load()
  await audits.refresh()
}

const loginState = computed(() => {
  const a = account.value
  if (!a) return 'UNKNOWN'
  const raw = (a.risk_metadata_jsonb ?? {})['login_state']
  if (raw) return String(raw)
  return a.status === 'ACTIVE' ? 'LOGGED_IN' : 'UNKNOWN'
})

// --- Cookie 导入 ---
const cookieVisible = ref(false)
const cookieText = ref('')
const cookieSaving = ref(false)

async function importCookie(): Promise<void> {
  cookieSaving.value = true
  try {
    let payload: Record<string, unknown>
    try {
      payload = { cookie: JSON.parse(cookieText.value) }
    } catch {
      payload = { cookie: cookieText.value }
    }
    await runAction(() => api.accounts.importCookie(accountId, payload), 'Cookie 已导入（凭证不落明文日志）', after)
    cookieVisible.value = false
    cookieText.value = ''
  } finally {
    cookieSaving.value = false
  }
}

// --- 生命周期动作 ---
async function start(): Promise<void> {
  await runAction(() => api.accounts.start(accountId), '账号已启动', after)
}
async function pause(): Promise<void> {
  await runAction(() => api.accounts.pause(accountId), '账号已暂停', after)
}
async function readOnly(): Promise<void> {
  await ElMessageBox.confirm('切换只读模式后所有写操作将被拒绝，确认继续？', '只读模式', { type: 'warning' })
  await runAction(() => api.accounts.readOnly(accountId), '已切换为只读模式', after)
}

const breakerReason = ref('人工熔断')
async function circuitOpen(): Promise<void> {
  await ElMessageBox.confirm('熔断后该账号所有自动化写操作会立即停止，确认继续？', '打开熔断', { type: 'warning' })
  await runAction(() => api.accounts.circuitOpen(accountId, { reason: breakerReason.value }), '熔断已打开', after)
}
async function circuitHalfOpen(): Promise<void> {
  await runAction(() => api.accounts.circuitHalfOpen(accountId), '熔断已进入半开（试探恢复）', after)
}
async function circuitClose(): Promise<void> {
  await ElMessageBox.confirm('解除熔断属于高风险操作，请确认异常已处理完毕。', '解除熔断', { type: 'warning' })
  await runAction(() => api.accounts.circuitClose(accountId), '熔断已解除', after)
}

// --- 浏览器 Profile ---
const profileVisible = ref(false)
const profilePath = ref('')
async function saveProfile(): Promise<void> {
  await runAction(
    () => api.accounts.update(accountId, { browser_profile_path: profilePath.value || null }),
    '浏览器 Profile 已更新',
    after,
  )
  profileVisible.value = false
}

function openProfileDialog(): void {
  profilePath.value = account.value?.browser_profile_path ?? ''
  profileVisible.value = true
}

/** 二维码登录：由 Adapter 侧驱动，控制面仅发起并轮询健康检查。 */
const qrVisible = ref(false)
async function startQrLogin(): Promise<void> {
  qrVisible.value = true
  await checkHealth()
}
</script>

<template>
  <div class="page" v-loading="loading">
    <PageHeader
      :title="account?.name ?? '账号详情'"
      :subtitle="`ID ${accountId} · Adapter ${account?.adapter_type ?? '—'}`"
      spec="§10.3"
    >
      <template #actions>
        <el-button @click="load">刷新</el-button>
        <el-button :loading="healthLoading" @click="checkHealth">健康检查</el-button>
      </template>
    </PageHeader>

    <div class="stat-grid">
      <div class="panel">
        <div class="muted">当前状态</div>
        <StateTag :value="account?.status" />
      </div>
      <div class="panel">
        <div class="muted">登录态</div>
        <StateTag :value="loginState" />
      </div>
      <div class="panel">
        <div class="muted">自动化</div>
        <el-tag size="small" :type="account?.automation_enabled ? 'success' : 'info'">
          {{ account?.automation_enabled ? '已开启' : '已停止' }}
        </el-tag>
      </div>
      <div class="panel">
        <div class="muted">写操作</div>
        <el-tag size="small" :type="account?.write_enabled ? 'danger' : 'info'">
          {{ account?.write_enabled ? '允许' : '禁止' }}
        </el-tag>
      </div>
    </div>

    <div class="panel">
      <h3>运行控制</h3>
      <div class="btn-row">
        <el-button type="success" @click="start">启动</el-button>
        <el-button type="warning" @click="pause">暂停</el-button>
        <el-button @click="readOnly">只读模式</el-button>
        <el-divider direction="vertical" />
        <el-button type="danger" @click="circuitOpen">打开熔断</el-button>
        <el-button @click="circuitHalfOpen">半开试探</el-button>
        <el-button type="primary" plain @click="circuitClose">解除熔断</el-button>
      </div>
      <p class="muted">解除熔断、开启写操作均需人工审批（§10.14），此处仅提交请求。</p>
    </div>

    <div class="panel">
      <h3>登录态与凭证</h3>
      <div class="btn-row">
        <el-button type="primary" @click="cookieVisible = true">导入 / 更新 Cookie</el-button>
        <el-button @click="startQrLogin">二维码登录</el-button>
        <el-button @click="openProfileDialog">浏览器 Profile</el-button>
      </div>
      <div class="kv">
        <span>Profile 路径</span>
        <span class="mono">{{ account?.browser_profile_path || '未配置' }}</span>
        <span>最近健康检查</span>
        <span>{{ formatTime(account?.last_health_at) }}（{{ relativeTime(account?.last_health_at) }}）</span>
        <span>最后事件</span>
        <span>{{ formatTime(account?.last_event_at) }}</span>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <h3>最近健康检查结果</h3>
        <JsonBlock :value="health" label="GET /accounts/{id}/health" />
      </div>
      <div class="panel">
        <h3>原始错误</h3>
        <JsonBlock :value="account?.last_error_jsonb" label="last_error_jsonb" />
      </div>
    </div>

    <div class="panel">
      <h3>账号操作审计</h3>
      <el-table v-loading="audits.loading.value" :data="audits.data.value" size="small" stripe max-height="360">
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="action" label="动作" min-width="200" />
        <el-table-column label="操作者" width="160">
          <template #default="{ row }">{{ row.actor_type }} / {{ row.actor_id || '—' }}</template>
        </el-table-column>
        <el-table-column label="结果" width="110">
          <template #default="{ row }"><StateTag :value="row.result" /></template>
        </el-table-column>
        <el-table-column label="详情" min-width="220">
          <template #default="{ row }">
            <el-popover width="480" trigger="click">
              <template #reference><el-button link size="small">查看</el-button></template>
              <JsonBlock :value="row.detail_jsonb" />
            </el-popover>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无审计记录" /></template>
      </el-table>
    </div>

    <el-dialog v-model="cookieVisible" title="导入 / 更新 Cookie" width="560px">
      <el-alert type="warning" :closable="false" show-icon title="凭证只写入密钥库，不会出现在日志或审计详情中。" />
      <el-input
        v-model="cookieText"
        type="textarea"
        :rows="8"
        placeholder="粘贴 Cookie 字符串或 JSON 数组"
        style="margin-top: 12px"
      />
      <template #footer>
        <el-button @click="cookieVisible = false">取消</el-button>
        <el-button type="primary" :loading="cookieSaving" :disabled="!cookieText" @click="importCookie">导入</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="qrVisible" title="二维码登录" width="420px">
      <el-result icon="info" title="等待 Adapter 推送二维码">
        <template #sub-title>
          <p>由 Adapter 在受控浏览器中打开登录页，扫码成功后控制面通过健康检查确认登录态。</p>
        </template>
        <template #extra>
          <el-button :loading="healthLoading" type="primary" @click="checkHealth">刷新登录态</el-button>
        </template>
      </el-result>
      <JsonBlock :value="health" label="健康检查" />
    </el-dialog>

    <el-dialog v-model="profileVisible" title="浏览器 Profile" width="480px">
      <el-input v-model="profilePath" placeholder="例如 C:\\xacp\\profiles\\acct-1" />
      <template #footer>
        <el-button @click="profileVisible = false">取消</el-button>
        <el-button type="primary" @click="saveProfile">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.btn-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 10px;
}

.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

@media (max-width: 1100px) {
  .grid-2 {
    grid-template-columns: 1fr;
  }
}
</style>
