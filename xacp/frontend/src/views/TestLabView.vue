<script setup lang="ts">
/**
 * §10.11 测试实验室 — 功能验证工具。所有模拟事件通过故障注入实现，与真实事件
 * 明确隔离（fault 仅作用于受控的模拟 / 测试事件）。幂等测试复用幂等写接口二次调用比对。
 */
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref } from 'vue'

import api from '@/api'
import type { Account } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatTime } from '@/utils/format'

const app = useAppStore()
const result = ref<unknown>(null)
const running = ref(false)

async function run(fn: () => Promise<unknown>, label: string): Promise<void> {
  running.value = true
  try {
    result.value = await fn()
    ElMessage.success(label)
  } catch (e) {
    result.value = { error: (e as Error).message }
  } finally {
    running.value = false
  }
}

// 故障注入型模拟（仅模拟事件）
async function injectFault(faultType: string, scope: string): Promise<void> {
  await ElMessageBox.confirm(
    `注入「${faultType}」模拟故障？该故障仅作用于受控的模拟 / 测试事件，不会影响真实平台交互。`,
    '模拟故障',
    { type: 'warning' },
  )
  await run(
    () =>
      api.faults.inject({
        fault_type: faultType,
        target: app.currentAccountId ?? 'mock',
        scope,
        account_id: app.currentAccountId,
        config: {},
        ttl_seconds: 300,
      }),
    '已注入模拟故障',
  )
}

// 发送测试消息
const sendVisible = ref(false)
const sendConvId = ref('')
const sendText = ref('')

async function sendTestMessage(): Promise<void> {
  if (!sendConvId.value || !sendText.value) {
    ElMessage.warning('请填写会话 ID 与消息内容')
    return
  }
  await run(
    () => api.conversations.send(sendConvId.value, { content: sendText.value, sender_type: 'HUMAN', test: true }),
    '测试消息已发送',
  )
  sendVisible.value = false
}

// 幂等测试：对测试商品 publish 两次，比对返回 id 一致
const idemVisible = ref(false)
const idemItemId = ref('')

async function idempotencyTest(): Promise<void> {
  if (!idemItemId.value) {
    ElMessage.warning('请填写商品 ID')
    return
  }
  await run(async () => {
    const a = await api.items.publish(idemItemId.value)
    const b = await api.items.publish(idemItemId.value)
    const sameId = (a as { id?: string })?.id === (b as { id?: string })?.id
    return {
      call_1_id: (a as { id?: string })?.id,
      call_2_id: (b as { id?: string })?.id,
      idempotent: sameId,
    }
  }, '幂等测试完成')
  idemVisible.value = false
}

// 状态机结果：展示选中账号的熔断 / 自动化状态
const machine = useAsyncList<Account>(() => (app.currentAccountId ? api.accounts.list().then((xs) => xs.filter((a) => a.id === app.currentAccountId)) : Promise.resolve([])))
const selectedAccount = computed(() => machine.data.value[0] ?? null)

async function refreshMachine(): Promise<void> {
  await machine.refresh()
}

// 恢复测试：注入进程中断后查询账号健康状态（验证可恢复）
async function recoveryTest(): Promise<void> {
  await ElMessageBox.confirm('恢复测试将注入进程中断模拟并立即查询账号健康状态，验证断点可恢复。', '恢复测试', { type: 'warning' })
  await run(async () => {
    await api.faults.inject({
      fault_type: 'PROCESS_CRASH',
      target: app.currentAccountId ?? 'mock',
      scope: 'account',
      account_id: app.currentAccountId,
      config: {},
      ttl_seconds: 120,
    })
    const health = app.currentAccountId ? await api.accounts.health(app.currentAccountId) : null
    return { note: '崩溃模拟已注入，以下为注入后的健康快照', health }
  }, '恢复测试完成')
}
</script>

<template>
  <div class="page">
    <PageHeader title="测试实验室" subtitle="功能验证与故障注入（模拟事件与真实事件隔离）" spec="§10.11" />

    <el-alert type="info" :closable="false" show-icon title="此处的模拟事件仅作用于受控的测试 / 模拟事件，不会触发真实平台写操作或真实告警。" style="margin-bottom: 12px" />

    <div class="grid">
      <el-card shadow="never" header="消息与事件模拟">
        <div class="btn-col">
          <el-button :loading="running" @click="sendVisible = true">发送测试消息</el-button>
          <el-button :loading="running" @click="injectFault('DUPLICATE_EVENT', 'account')">模拟重复事件</el-button>
          <el-button :loading="running" @click="injectFault('PAYMENT_EVENT', 'account')">模拟付款事件</el-button>
          <el-button :loading="running" @click="injectFault('REFUND_EVENT', 'account')">模拟退款事件</el-button>
        </div>
      </el-card>

      <el-card shadow="never" header="故障与可靠性模拟">
        <div class="btn-col">
          <el-button :loading="running" @click="injectFault('PROCESS_CRASH', 'account')">模拟进程中断</el-button>
          <el-button :loading="running" @click="injectFault('ADAPTER_TIMEOUT', 'account')">模拟 Adapter 超时</el-button>
          <el-button :loading="running" @click="injectFault('TOKEN_EXPIRED', 'account')">模拟 Token 失效</el-button>
          <el-button :loading="running" @click="recoveryTest">执行恢复测试</el-button>
        </div>
      </el-card>

      <el-card shadow="never" header="幂等与状态机">
        <div class="btn-col">
          <el-button :loading="running" @click="idemVisible = true">执行幂等测试</el-button>
          <el-button :loading="running" @click="refreshMachine">查看状态机结果</el-button>
        </div>
      </el-card>
    </div>

    <el-card v-if="selectedAccount" shadow="never" class="mt" header="状态机结果">
      <el-descriptions :column="4" border size="small">
        <el-descriptions-item label="账号">{{ selectedAccount.name }}</el-descriptions-item>
        <el-descriptions-item label="状态"><StateTag :value="selectedAccount.status" /></el-descriptions-item>
        <el-descriptions-item label="自动化">
          <el-tag :type="selectedAccount.automation_enabled ? 'success' : 'info'" size="small">{{ selectedAccount.automation_enabled ? '开启' : '关闭' }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="写权限">
          <el-tag :type="selectedAccount.write_enabled ? 'warning' : 'info'" size="small">{{ selectedAccount.write_enabled ? '可写' : '只读' }}</el-tag>
        </el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card v-if="result" shadow="never" class="mt" header="最近结果">
      <JsonBlock :value="result" />
    </el-card>

    <el-dialog v-model="sendVisible" title="发送测试消息" width="520px">
      <el-form label-width="90px">
        <el-form-item label="会话 ID"><el-input v-model="sendConvId" placeholder="会话 ID" /></el-form-item>
        <el-form-item label="消息内容"><el-input v-model="sendText" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="sendVisible = false">取消</el-button>
        <el-button type="primary" @click="sendTestMessage">发送</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="idemVisible" title="幂等测试" width="520px">
      <el-alert type="warning" :closable="false" show-icon title="将对指定商品连续调用幂等发布接口两次，比对返回资源 ID 是否一致。" style="margin-bottom: 12px" />
      <el-form label-width="90px">
        <el-form-item label="商品 ID"><el-input v-model="idemItemId" placeholder="商品 ID（建议为测试商品）" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="idemVisible = false">取消</el-button>
        <el-button type="primary" @click="idempotencyTest">运行</el-button>
      </template>
    </el-dialog>
  </div>
</template>
