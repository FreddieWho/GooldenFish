<script setup lang="ts">
/**
 * §10.4 商品页 — 平台商品列表 / 本地测试草稿 / 商品状态 / 发布与同步 /
 * 发布表单 / Dry Run / 风险扫描结果 / 发布记录 / 编辑 / 下架 / 原始平台响应。
 */
import { ElMessageBox } from 'element-plus'
import { computed, reactive, ref, watch } from 'vue'

import api from '@/api'
import type { Item, ItemOperation } from '@/api/types'
import JsonBlock from '@/components/JsonBlock.vue'
import PageHeader from '@/components/PageHeader.vue'
import StateTag from '@/components/StateTag.vue'
import { runAction, useAsyncList } from '@/composables/useAsyncList'
import { useAppStore } from '@/stores/app'
import { formatMoney, formatTime, truncate } from '@/utils/format'

const app = useAppStore()
const stateFilter = ref('')
const onlyTest = ref(false)

const list = useAsyncList<Item>(() =>
  api.items.list(app.currentAccountId ?? undefined, stateFilter.value || undefined),
)

watch(() => [app.currentAccountId, stateFilter.value], () => void list.refresh())

const rows = computed(() => list.data.value.filter((i) => (onlyTest.value ? i.is_test_item : true)))

const draftCount = computed(() => list.data.value.filter((i) => i.state === 'DRAFT').length)
const publishedCount = computed(() => list.data.value.filter((i) => i.state === 'PUBLISHED').length)

// --- 发布表单 / 草稿 ---
const formVisible = ref(false)
const editing = ref<Item | null>(null)
const form = reactive({ title: '', description: '', price: 0, images: '', is_test_item: true })

function openCreate(): void {
  editing.value = null
  form.title = ''
  form.description = ''
  form.price = 0
  form.images = ''
  form.is_test_item = true
  formVisible.value = true
}

function openEdit(row: Item): void {
  editing.value = row
  form.title = row.title
  form.description = row.description ?? ''
  form.price = Number(row.price ?? 0)
  form.images = Array.isArray(row.images_jsonb) ? (row.images_jsonb as string[]).join('\n') : ''
  form.is_test_item = row.is_test_item
  formVisible.value = true
}

async function submitForm(): Promise<void> {
  const images = form.images
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
  const body = {
    title: form.title,
    description: form.description || null,
    price: form.price,
    images_jsonb: images,
    is_test_item: form.is_test_item,
  }
  if (editing.value) {
    await runAction(() => api.items.update(editing.value!.id, body), '商品已更新', list.refresh)
  } else {
    await runAction(
      () => api.items.createDraft({ ...body, account_id: app.currentAccountId }),
      '草稿已创建',
      list.refresh,
    )
  }
  formVisible.value = false
}

// --- 校验 / Dry Run / 发布 ---
const resultVisible = ref(false)
const resultTitle = ref('')
const resultPayload = ref<unknown>(null)

function showResult(title: string, payload: unknown): void {
  resultTitle.value = title
  resultPayload.value = payload
  resultVisible.value = true
}

async function validate(row: Item): Promise<void> {
  try {
    showResult(`校验结果 · ${row.title}`, await api.items.validate(row.id))
  } catch (e) {
    showResult('校验失败', { error: (e as Error).message })
  }
}

async function dryRun(row: Item): Promise<void> {
  try {
    showResult(`Dry Run · ${row.title}`, await api.items.dryRun(row.id))
  } catch (e) {
    showResult('Dry Run 失败', { error: (e as Error).message })
  }
}

async function publish(row: Item): Promise<void> {
  await ElMessageBox.confirm(
    row.is_test_item
      ? `确认发布测试商品「${row.title}」？`
      : `「${row.title}」不是测试商品，首次真实写操作需人工审批（§10.14）。确认继续？`,
    '发布商品',
    { type: 'warning' },
  )
  await runAction(() => api.items.publish(row.id), '发布请求已提交（幂等）', list.refresh)
}

async function unpublish(row: Item): Promise<void> {
  await ElMessageBox.confirm(`确认下架「${row.title}」？`, '下架', { type: 'warning' })
  await runAction(() => api.items.unpublish(row.id), '下架请求已提交', list.refresh)
}

async function sync(row: Item): Promise<void> {
  await runAction(() => api.items.sync(row.id), '已同步平台状态', list.refresh)
}

// --- 发布记录（操作流水） ---
const opsVisible = ref(false)
const opsRows = ref<ItemOperation[]>([])
const opsLoading = ref(false)
const opsItem = ref<Item | null>(null)

async function openOps(row: Item): Promise<void> {
  opsItem.value = row
  opsVisible.value = true
  opsLoading.value = true
  try {
    opsRows.value = await api.items.operations(row.id)
  } catch {
    opsRows.value = []
  } finally {
    opsLoading.value = false
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="商品" subtitle="平台商品与本地测试草稿、发布链路与风险扫描" spec="§10.4">
      <template #actions>
        <el-select v-model="stateFilter" placeholder="全部状态" clearable style="width: 150px">
          <el-option label="DRAFT" value="DRAFT" />
          <el-option label="VALIDATED" value="VALIDATED" />
          <el-option label="PUBLISHED" value="PUBLISHED" />
          <el-option label="UNPUBLISHED" value="UNPUBLISHED" />
          <el-option label="FAILED" value="FAILED" />
        </el-select>
        <el-checkbox v-model="onlyTest">仅测试商品</el-checkbox>
        <el-button :loading="list.loading.value" @click="list.refresh">刷新</el-button>
        <el-button type="primary" @click="openCreate">新建草稿</el-button>
      </template>
    </PageHeader>

    <div class="panel summary">
      <span>共 <b>{{ list.data.value.length }}</b> 个商品</span>
      <el-divider direction="vertical" />
      <span>草稿 <b>{{ draftCount }}</b></span>
      <el-divider direction="vertical" />
      <span>已发布 <b>{{ publishedCount }}</b></span>
      <el-divider direction="vertical" />
      <span class="muted">测试商品与真实商品在数据层隔离标记（is_test_item）</span>
    </div>

    <div class="panel">
      <el-table v-loading="list.loading.value" :data="rows" size="small" stripe>
        <el-table-column label="标题" min-width="220">
          <template #default="{ row }">
            <div>
              {{ truncate(row.title, 40) }}
              <el-tag v-if="row.is_test_item" size="small" type="warning" effect="plain">测试</el-tag>
            </div>
            <div class="muted">{{ truncate(row.description, 50) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="平台商品 ID" width="150">
          <template #default="{ row }"><span class="mono">{{ row.platform_item_id || '—' }}</span></template>
        </el-table-column>
        <el-table-column label="价格" width="100">
          <template #default="{ row }">{{ formatMoney(row.price) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }"><StateTag :value="row.state" /></template>
        </el-table-column>
        <el-table-column label="更新时间" width="170">
          <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="330" fixed="right">
          <template #default="{ row }">
            <el-button link size="small" @click="validate(row)">校验</el-button>
            <el-button link size="small" @click="dryRun(row)">Dry Run</el-button>
            <el-button link size="small" type="primary" @click="publish(row)">发布</el-button>
            <el-button link size="small" @click="sync(row)">同步</el-button>
            <el-button link size="small" type="danger" @click="unpublish(row)">下架</el-button>
            <el-button link size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link size="small" @click="openOps(row)">记录</el-button>
          </template>
        </el-table-column>
        <template #empty><el-empty description="暂无商品，可先创建本地测试草稿" /></template>
      </el-table>
    </div>

    <el-dialog v-model="formVisible" :title="editing ? '编辑商品' : '新建测试草稿'" width="620px">
      <el-form label-width="100px">
        <el-form-item label="标题"><el-input v-model="form.title" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="4" /></el-form-item>
        <el-form-item label="价格">
          <el-input-number v-model="form.price" :min="0" :precision="2" :step="1" />
        </el-form-item>
        <el-form-item label="图片 URL">
          <el-input v-model="form.images" type="textarea" :rows="3" placeholder="每行一个 URL" />
        </el-form-item>
        <el-form-item label="测试商品">
          <el-switch v-model="form.is_test_item" :disabled="!!editing" />
          <span class="muted" style="margin-left: 8px">测试商品用于闭环验证，与真实商品隔离</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!form.title" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resultVisible" :title="resultTitle" width="640px">
      <JsonBlock :value="resultPayload" label="原始平台响应 / 风险扫描" />
    </el-dialog>

    <el-dialog v-model="opsVisible" :title="`发布记录 · ${opsItem?.title ?? ''}`" width="720px">
      <el-table v-loading="opsLoading" :data="opsRows" size="small" stripe max-height="420">
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="operation" label="操作" width="140" />
        <el-table-column label="结果" width="110">
          <template #default="{ row }"><StateTag :value="row.result" /></template>
        </el-table-column>
        <el-table-column prop="detail" label="详情" min-width="220" show-overflow-tooltip />
        <template #empty><el-empty description="暂无操作记录" /></template>
      </el-table>
    </el-dialog>
  </div>
</template>

<style scoped>
.summary {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
</style>
