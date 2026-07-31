<script setup lang="ts">
/**
 * §10.5 消息中心 — 三栏布局：左会话列表 / 中消息时间线 / 右上下文与控制。
 * 实时刷新、消息来源标记、AI/人工标签、原始事件、人工回复、接管、恢复 AI、
 * 重新分类、RAG 命中、模型输出、加入异常队列。
 */
import { ElMessage } from 'element-plus'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import api from '@/api'
import type { Conversation, Item, Message, Order, RawEvent } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatMoney, formatTime, relativeTime, shortId, truncate } from '@/utils/format'

const app = useAppStore()
const modeFilter = ref('')
const activeId = ref<string | null>(null)
const messages = ref<Message[]>([])
const messagesLoading = ref(false)
const draft = ref('')
const sending = ref(false)

const conversations = useAsyncList<Conversation>(
  () => api.conversations.list(app.currentAccountId ?? undefined, modeFilter.value || undefined),
  { silent: true },
)

watch(
  () => [app.currentAccountId, modeFilter.value],
  () => {
    activeId.value = null
    messages.value = []
    void conversations.refresh()
  },
)

const active = computed(() => conversations.data.value.find((c) => c.id === activeId.value) ?? null)

async function loadMessages(): Promise<void> {
  if (!activeId.value) return
  messagesLoading.value = true
  try {
    messages.value = await api.conversations.messages(activeId.value, 200)
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    messagesLoading.value = false
  }
}

async function select(c: Conversation): Promise<void> {
  activeId.value = c.id
  await loadMessages()
  await loadContext()
}

// --- 实时刷新 ---
let timer: ReturnType<typeof setInterval> | null = null
onMounted(() => {
  timer = setInterval(() => {
    if (!app.autoRefresh) return
    void conversations.refresh()
    if (activeId.value) void loadMessages()
  }, 8000)
})
onUnmounted(() => {
  if (timer) clearInterval(timer)
})

// --- 右栏上下文 ---
const ctxItem = ref<Item | null>(null)
const ctxOrder = ref<Order | null>(null)

async function loadContext(): Promise<void> {
  ctxItem.value = null
  ctxOrder.value = null
  const c = active.value
  if (!c) return
  if (c.item_id) {
    try {
      ctxItem.value = await api.items.get(c.item_id)
    } catch {
      ctxItem.value = null
    }
  }
  if (c.order_id) {
    try {
      ctxOrder.value = await api.orders.get(c.order_id)
    } catch {
      ctxOrder.value = null
    }
  }
}

// --- 会话控制 ---
async function afterControl(): Promise<void> {
  await conversations.refresh()
  await loadMessages()
}

async function takeover(): Promise<void> {
  if (!activeId.value) return
  await runAction(() => api.conversations.takeover(activeId.value!), '已人工接管，AI 自动回复已停止', afterControl)
}
async function resumeAi(): Promise<void> {
  if (!activeId.value) return
  await runAction(() => api.conversations.resumeAi(activeId.value!), '已恢复 AI 自动回复', afterControl)
}
async function pauseConv(): Promise<void> {
  if (!activeId.value) return
  await runAction(() => api.conversations.pause(activeId.value!), '会话已暂停', afterControl)
}

async function send(): Promise<void> {
  if (!activeId.value || !draft.value.trim()) return
  sending.value = true
  try {
    await runAction(
      () =>
        api.conversations.send(activeId.value!, {
          content: draft.value,
          direction: 'OUTBOUND',
          sender_type: 'HUMAN',
        }),
      '回复已发送',
      afterControl,
    )
    draft.value = ''
  } finally {
    sending.value = false
  }
}

/** 加入异常队列：创建 P2 事件，交由异常中心处理（§10.9）。 */
async function raiseIncident(): Promise<void> {
  const c = active.value
  if (!c) return
  await runAction(
    () =>
      api.incidents.create({
        severity: 'P2',
        type: 'CONVERSATION_ESCALATION',
        title: `会话需人工跟进 · ${c.buyer_platform_id || shortId(c.id)}`,
        account_id: c.account_id,
        conversation_id: c.id,
        order_id: c.order_id,
        item_id: c.item_id,
        details: { mode: c.mode, last_message_at: c.last_message_at },
        created_by: 'operator',
      }),
    '已加入异常队列，请前往「异常中心」跟进',
    afterControl,
  )
}

// --- 原始事件 / 模型输出 ---
const rawVisible = ref(false)
const rawPayload = ref<unknown>(null)
const rawTitle = ref('')

async function showRawEvent(m: Message): Promise<void> {
  rawTitle.value = '原始事件'
  rawVisible.value = true
  rawPayload.value = { loading: true }
  if (!m.source_event_id) {
    rawPayload.value = { note: '该消息没有关联原始事件（可能为人工发送）' }
    return
  }
  try {
    const ev: RawEvent = await api.events.get(m.source_event_id)
    rawPayload.value = ev
  } catch (e) {
    rawPayload.value = { error: (e as Error).message }
  }
}

function showDecision(m: Message): void {
  rawTitle.value = 'AI 决策 / RAG 命中 / 模型输出'
  rawPayload.value = m.ai_decision_id
    ? { ai_decision_id: m.ai_decision_id, note: '决策明细见证据链，敏感原文默认遮盖' }
    : { note: '该消息非 AI 生成' }
  rawVisible.value = true
}

function senderTag(m: Message): { text: string; type: 'success' | 'warning' | 'info' | 'primary' } {
  switch (m.sender_type) {
    case 'AI':
      return { text: 'AI', type: 'primary' }
    case 'HUMAN':
      return { text: '人工', type: 'warning' }
    case 'BUYER':
      return { text: '买家', type: 'info' }
    default:
      return { text: m.sender_type || '—', type: 'info' }
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="消息中心" subtitle="会话时间线、人工接管与 AI 决策审阅" spec="§10.5">
      <template #actions>
        <el-select v-model="modeFilter" placeholder="全部模式" clearable style="width: 160px">
          <el-option label="AI_ACTIVE" value="AI_ACTIVE" />
          <el-option label="HUMAN_ACTIVE" value="HUMAN_ACTIVE" />
          <el-option label="PAUSED" value="PAUSED" />
        </el-select>
        <el-button :loading="conversations.loading.value" @click="conversations.refresh">刷新</el-button>
      </template>
    </PageHeader>

    <div class="chat">
      <!-- 左：会话列表 -->
      <div class="panel col-list">
        <div class="col-title">会话（{{ conversations.data.value.length }}）</div>
        <div v-loading="conversations.loading.value" class="conv-list">
          <div
            v-for="c in conversations.data.value"
            :key="c.id"
            class="conv"
            :class="{ active: c.id === activeId }"
            @click="select(c)"
          >
            <div class="conv-top">
              <span class="mono">{{ c.buyer_platform_id || shortId(c.id) }}</span>
              <StateTag :value="c.mode" />
            </div>
            <div class="muted">{{ relativeTime(c.last_message_at) }}</div>
          </div>
          <el-empty v-if="!conversations.data.value.length" description="暂无会话" :image-size="60" />
        </div>
      </div>

      <!-- 中：消息时间线 -->
      <div class="panel col-timeline">
        <div class="col-title">
          消息时间线
          <span v-if="active" class="muted">· {{ shortId(active.id) }}</span>
        </div>
        <div v-loading="messagesLoading" class="timeline">
          <div v-for="m in messages" :key="m.id" class="msg" :class="m.direction === 'OUTBOUND' ? 'out' : 'in'">
            <div class="msg-head">
              <el-tag size="small" :type="senderTag(m).type" effect="plain">{{ senderTag(m).text }}</el-tag>
              <span class="muted">{{ formatTime(m.created_at) }}</span>
              <el-tag v-if="m.source_event_id" size="small" type="info" effect="plain">平台事件</el-tag>
            </div>
            <div class="msg-body">{{ m.content || '（空消息）' }}</div>
            <div class="msg-foot">
              <el-button link size="small" @click="showRawEvent(m)">原始事件</el-button>
              <el-button link size="small" @click="showDecision(m)">模型输出 / RAG</el-button>
            </div>
          </div>
          <el-empty v-if="!messages.length && !messagesLoading" description="选择左侧会话查看消息" :image-size="70" />
        </div>
        <div class="composer">
          <el-input
            v-model="draft"
            type="textarea"
            :rows="2"
            :disabled="!activeId"
            placeholder="人工回复内容（发送即视为接管本轮对话）"
          />
          <el-button type="primary" :loading="sending" :disabled="!activeId || !draft.trim()" @click="send">
            发送
          </el-button>
        </div>
      </div>

      <!-- 右：上下文与控制 -->
      <div class="panel col-ctx">
        <div class="col-title">上下文与控制</div>
        <template v-if="active">
          <div class="kv">
            <span>会话模式</span><span><StateTag :value="active.mode" /></span>
            <span>买家</span><span class="mono">{{ active.buyer_platform_id || '—' }}</span>
            <span>最后消息</span><span>{{ relativeTime(active.last_message_at) }}</span>
          </div>

          <el-divider>关联商品</el-divider>
          <div v-if="ctxItem" class="kv">
            <span>标题</span><span>{{ truncate(ctxItem.title, 28) }}</span>
            <span>价格</span><span>{{ formatMoney(ctxItem.price) }}</span>
            <span>状态</span><span><StateTag :value="ctxItem.state" /></span>
          </div>
          <p v-else class="muted">无关联商品</p>

          <el-divider>关联订单</el-divider>
          <div v-if="ctxOrder" class="kv">
            <span>本地状态</span><span><StateTag :value="ctxOrder.state" /></span>
            <span>平台状态</span><span><StateTag :value="ctxOrder.platform_state" /></span>
            <span>金额</span><span>{{ formatMoney(ctxOrder.amount, ctxOrder.currency) }}</span>
          </div>
          <p v-else class="muted">无关联订单</p>

          <el-divider>会话控制</el-divider>
          <div class="ctrl">
            <el-button type="warning" size="small" @click="takeover">人工接管</el-button>
            <el-button type="success" size="small" @click="resumeAi">恢复 AI</el-button>
            <el-button size="small" @click="pauseConv">暂停会话</el-button>
            <el-button size="small" type="danger" plain @click="raiseIncident">加入异常队列</el-button>
          </div>
        </template>
        <el-empty v-else description="未选择会话" :image-size="70" />
      </div>
    </div>

    <el-dialog v-model="rawVisible" :title="rawTitle" width="640px">
      <JsonBlock :value="rawPayload" />
    </el-dialog>
  </div>
</template>

<style scoped>
.chat {
  display: grid;
  grid-template-columns: 260px 1fr 300px;
  gap: 12px;
  align-items: stretch;
  min-height: 620px;
}

.col-title {
  font-weight: 600;
  margin-bottom: 10px;
  font-size: 13px;
}

.conv-list,
.timeline {
  overflow-y: auto;
  max-height: 560px;
}

.conv {
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  border: 1px solid transparent;
}

.conv:hover {
  background: var(--xacp-bg, #f5f7fa);
}

.conv.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.conv-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.col-timeline {
  display: flex;
  flex-direction: column;
}

.timeline {
  flex: 1;
}

.msg {
  border: 1px solid var(--xacp-border, #e4e7ed);
  border-radius: 8px;
  padding: 8px 10px;
  margin-bottom: 8px;
  max-width: 78%;
}

.msg.out {
  margin-left: auto;
  background: var(--el-color-primary-light-9);
}

.msg-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 4px;
}

.msg-body {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
}

.msg-foot {
  margin-top: 2px;
}

.composer {
  display: flex;
  gap: 8px;
  align-items: flex-end;
  margin-top: 10px;
}

.ctrl {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (max-width: 1280px) {
  .chat {
    grid-template-columns: 220px 1fr;
  }

  .col-ctx {
    grid-column: 1 / -1;
  }
}
</style>
