<script setup lang="ts">
import { computed, ref } from 'vue'

import { prettyJson } from '@/utils/format'

const props = withDefaults(defineProps<{ value: unknown; mask?: boolean; label?: string }>(), {
  mask: true,
})

// Sensitive fields are masked by default (spec §10.10). Revealing is explicit.
const revealed = ref(false)
const text = computed(() => prettyJson(props.value, props.mask && !revealed.value))
const maskable = computed(() => props.mask)
</script>

<template>
  <div>
    <div v-if="label || maskable" class="json-head">
      <span class="muted">{{ label }}</span>
      <el-button v-if="maskable" link size="small" @click="revealed = !revealed">
        {{ revealed ? '重新遮盖敏感字段' : '显示敏感字段' }}
      </el-button>
    </div>
    <pre class="json-block">{{ text }}</pre>
  </div>
</template>

<style scoped>
.json-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
  font-size: 12px;
}
</style>
