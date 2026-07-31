<script setup lang="ts">
/**
 * §10.7 自动化策略页 — 全局/账号开关、自动回复、测试交付、同步周期、限流、
 * 置信度、人工接管规则、价格测试策略、Prompt/FAQ 版本、变更预览、发布新版本、回滚。
 */
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, reactive, ref, watch } from 'vue'

import api from '@/api'
import type { Policy } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatTime } from '@/utils/format'

const app = useAppStore()

/** 与后端 DEFAULT_POLICY 结构保持一致（policy_service.DEFAULT_POLICY）。 */
const DEFAULT_POLICY = {
  automation: { enabled: true, message_reply: true, item_sync: true, order_sync: true, test_fulfillment: true },
  reply: {
    min_confidence: 0.8,
    max_auto_replies_per_conversation: 8,
    cooldown_seconds: 3,
    human_takeover_on: ['REFUND_REQUEST', 'COMPLAINT', 'LEGAL_OR_LICENSE', 'UNKNOWN'],
  },
  pricing: { listed_price: 0, auto_counter_enabled: false, min_price: 0 },
  risk: { write_rpm: 1, daily_item_writes: 20, stop_on_auth_challenge: true, stop_on_unknown_platform_error: true },
  sync: { order_interval_seconds: 60, item_interval_seconds: 300 },
  versions: { prompt_version: 'v1', faq_version: 'v1' },
}

type PolicyDoc = typeof DEFAULT_POLICY

const list = useAsyncList<Policy>(() =>
  app.currentAccountId ? api.policies.list(app.currentAccountId) : Promise.resolve([]),
)

watch(() => app.currentAccountId, () => void list.refresh())

const activePolicy = computed(() => list.data.value.find((p) => p.status === 'PUBLISHED') ?? null)
const baseline = computed<PolicyDoc>(
  () => ({ ...DEFAULT_POLICY, ...((activePolicy.value?.policy_jsonb ?? {}) as Partial<PolicyDoc>) }) as PolicyDoc,
)

// --- 编辑表单 ---
const form = reactive<PolicyDoc>(JSON.parse(JSON.stringify(DEFAULT_POLICY)))
const takeoverText = ref(DEFAULT_POLICY.reply.human_takeover_on.join('\n'))

function loadFromActive(): void {
  const src = JSON.parse(JSON.stringify(baseline.value)) as PolicyDoc
  Object.assign(form, src)
  takeoverText.value = (src.reply.human_takeover_on ?? []).join('\n')
  ElMessage.success('已载入当前生效版本')
}

watch(
  () => activePolicy.value?.id,
  () => {
    if (activePolicy.value) loadFromActive()
  },
)

function buildDoc(): PolicyDoc {
  const doc = JSON.parse(JSON.stringify(form)) as PolicyDoc
  doc.reply.human_takeover_on = takeoverText.value
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
  return doc
}

// --- 变更预览 ---
const diffVisible = ref(false)
const diffRows = computed(() => {
  const before = baseline.value as unknown as Record<string, Record<string, unknown>>
  const after = buildDoc() as unknown as Record<string, Record<string, unknown>>
  const out: { path: string; before: string; after: string }[] = []
  for (const section of Object.keys(after)) {
    for (const key of Object.keys(after[section] ?? {})) {
      const b = JSON.stringify(before?.[section]?.[key] ?? null)
      const a = JSON.stringify(after[section][key])
      if (b !== a) out.push({ path: `${section}.${key}`, before: b, after: a })
    }
  }
  return out
})

// --- 发布新版本 ---
const publishing = ref(false)

async function createAndPublish(publish: boolean): Promise<void> {
  if (!app.currentAccountId) {
    ElMessage.warning('请先选择账号')
    return
  }
  publishing.value = true
  try {
    const draft = await api.policies.createDraft(app.currentAccountId, buildDoc() as unknown as Record<string, unknown>)
    const check = await api.policies.validate(draft.id)
    if (!check.ok) {
      ElMessage.error(`校验未通过：${check.errors.join('；')}`)
      await list.refresh()
      return
    }
    if (publish) {
      await api.policies.publish(draft.id)
      ElMessage.success(`v${draft.version} 已发布`)
    } else {
      ElMessage.success(`草稿 v${draft.version} 已保存并通过校验`)
    }
    diffVisible.value = false
    await list.refresh()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    publishing.value = false
  }
}

async function publishExisting(row: Policy): Promise<void> {
  await runAction(() => api.policies.publish(row.id), `v${row.version} 已发布`, list.refresh)
}

/** 回滚：以历史版本内容创建新版本并发布（保持版本链只进不退，可审计）。 */
async function rollback(row: Policy): Promise<void> {
  if (!app.currentAccountId) return
  await ElMessageBox.confirm(
    `回滚将以 v${row.version} 的内容创建一个新版本并发布，历史版本链保持完整。确认继续？`,
    '回滚策略',
    { type: 'warning' },
  )
  await runAction(
    async () => {
      const draft = await api.policies.createDraft(app.currentAccountId!, row.policy_jsonb)
      await api.policies.publish(draft.id)
    },
    `已回滚到 v${row.version} 的内容`,
    list.refresh,
  )
}

const detailVisible = ref(false)
const detailPolicy = ref<Policy | null>(null)

function openDetail(row: Policy): void {
  detailPolicy.value = row
  detailVisible.value = true
}
</script>

<template>
  <div class="page">
    <PageHeader title="自动化策略" subtitle="版本化策略配置、变更预览与发布回滚" spec="§10.7">
      <template #actions>
        <el-button @click="loadFromActive">载入生效版本</el-button>
        <el-button :loading="list.loading.value" @click="list.refresh">刷新</el-button>
        <el-button @click="diffVisible = true">变更预览</el-button>
        <el-button type="primary" :loading="publishing" @click="createAndPublish(true)">发布新版本</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="!app.currentAccountId"
      type="info"
      show-icon
      :closable="false"
      title="请先在顶部选择账号"
      style="margin-bottom: 12px"
    />
    <el-alert
      v-else-if="!activePolicy"
      type="warning"
      show-icon
      :closable="false"
      title="该账号尚无已发布策略，当前按后端 DEFAULT_POLICY 运行"
      style="margin-bottom: 12px"
    />

    <div class="cols">
      <div class="panel">
        <h3>自动化开关</h3>
        <div class="switches">
          <div class="sw"><span>全局自动化</span><el-switch v-model="form.automation.enabled" /></div>
          <div class="sw"><span>自动回复</span><el-switch v-model="form.automation.message_reply" /></div>
          <div class="sw"><span>商品同步</span><el-switch v-model="form.automation.item_sync" /></div>
          <div class="sw"><span>订单同步</span><el-switch v-model="form.automation.order_sync" /></div>
          <div class="sw"><span>测试交付</span><el-switch v-model="form.automation.test_fulfillment" /></div>
        </div>
      </div>

      <div class="panel">
        <h3>回复与接管</h3>
        <el-form label-width="150px" label-position="left">
          <el-form-item label="最低置信度">
            <el-slider v-model="form.reply.min_confidence" :min="0" :max="1" :step="0.01" show-input />
          </el-form-item>
          <el-form-item label="单会话最多自动回复">
            <el-input-number v-model="form.reply.max_auto_replies_per_conversation" :min="0" :max="50" />
          </el-form-item>
          <el-form-item label="回复冷却（秒）">
            <el-input-number v-model="form.reply.cooldown_seconds" :min="0" :max="600" />
          </el-form-item>
          <el-form-item label="强制人工接管意图">
            <el-input v-model="takeoverText" type="textarea" :rows="4" placeholder="每行一个意图" />
          </el-form-item>
        </el-form>
      </div>

      <div class="panel">
        <h3>限流与风险熔断</h3>
        <el-form label-width="150px" label-position="left">
          <el-form-item label="写操作 RPM">
            <el-input-number v-model="form.risk.write_rpm" :min="0" :max="60" />
          </el-form-item>
          <el-form-item label="每日商品写次数">
            <el-input-number v-model="form.risk.daily_item_writes" :min="0" :max="500" />
          </el-form-item>
          <el-form-item label="风控挑战即停">
            <el-switch v-model="form.risk.stop_on_auth_challenge" />
          </el-form-item>
          <el-form-item label="未知平台错误即停">
            <el-switch v-model="form.risk.stop_on_unknown_platform_error" />
          </el-form-item>
        </el-form>
      </div>

      <div class="panel">
        <h3>同步周期</h3>
        <el-form label-width="150px" label-position="left">
          <el-form-item label="订单同步（秒）">
            <el-input-number v-model="form.sync.order_interval_seconds" :min="10" :max="3600" :step="10" />
          </el-form-item>
          <el-form-item label="商品同步（秒）">
            <el-input-number v-model="form.sync.item_interval_seconds" :min="30" :max="86400" :step="30" />
          </el-form-item>
        </el-form>
      </div>

      <div class="panel">
        <h3>价格测试策略</h3>
        <el-form label-width="150px" label-position="left">
          <el-form-item label="挂牌价">
            <el-input-number v-model="form.pricing.listed_price" :min="0" :precision="2" />
          </el-form-item>
          <el-form-item label="自动还价">
            <el-switch v-model="form.pricing.auto_counter_enabled" />
          </el-form-item>
          <el-form-item label="最低成交价">
            <el-input-number v-model="form.pricing.min_price" :min="0" :precision="2" />
          </el-form-item>
        </el-form>
      </div>

      <div class="panel">
        <h3>Prompt / FAQ 版本</h3>
        <el-form label-width="150px" label-position="left">
          <el-form-item label="Prompt 版本"><el-input v-model="form.versions.prompt_version" /></el-form-item>
          <el-form-item label="FAQ 版本"><el-input v-model="form.versions.faq_version" /></el-form-item>
        </el-form>
        <el-button :loading="publishing" @click="createAndPublish(false)">仅保存草稿并校验</el-button>
      </div>
    </div>

    <div class="panel">
      <h3>版本历史</h3>
      <el-table v-loading="list.loading.value" :data="list.data.value" size="small" stripe>
        <el-table-column label="版本" width="90">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }"><StateTag :value="row.status" /></template>
        </el-table-column>
        <el-table-column label="创建" width="180">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="发布" width="180">
          <template #default="{ row }">{{ formatTime(row.published_at) }}</template>
        </el-table-column>
        <el-table-column prop="created_by" label="创建者" width="140" />
        <el-table-column label="操作" min-width="220">
          <template #default="{ row }">
            <el-button link size="small" @click="openDetail(row)">查看</el-button>
            <el-button v-if="row.status !== 'PUBLISHED'" link size="small" type="primary" @click="publishExisting(row)">
              发布
            </el-button>
            <el-button link size="small" type="warning" @click="rollback(row)">回滚到此版本</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无策略版本" /></template>
      </el-table>
    </div>

    <el-dialog v-model="diffVisible" title="变更预览" width="720px">
      <el-alert
        v-if="!diffRows.length"
        type="success"
        :closable="false"
        show-icon
        title="与当前生效版本无差异"
      />
      <el-table v-else :data="diffRows" size="small" stripe>
        <el-table-column prop="path" label="配置项" min-width="220" />
        <el-table-column prop="before" label="当前" min-width="160" />
        <el-table-column prop="after" label="变更后" min-width="160" />
      </el-table>
      <template #footer>
        <el-button @click="diffVisible = false">关闭</el-button>
        <el-button type="primary" :loading="publishing" :disabled="!diffRows.length" @click="createAndPublish(true)">
          发布新版本
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" :title="`策略 v${detailPolicy?.version ?? ''}`" width="640px">
      <JsonBlock :value="detailPolicy?.policy_jsonb" :mask="false" label="policy_jsonb" />
    </el-dialog>
  </div>
</template>

<style scoped>
.cols {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.switches {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.sw {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
}
</style>
