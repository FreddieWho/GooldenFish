<script setup lang="ts">
import { computed } from 'vue'

import { autonomyTagType, riskTagType, severityTagType, stateTagType } from '@/utils/format'

const props = withDefaults(
  defineProps<{ value?: string | null; kind?: 'state' | 'severity' | 'risk' | 'autonomy'; effect?: 'light' | 'dark' | 'plain' }>(),
  { kind: 'state', effect: 'light' },
)

const type = computed(() => {
  switch (props.kind) {
    case 'severity':
      return severityTagType(props.value)
    case 'risk':
      return riskTagType(props.value)
    case 'autonomy':
      return autonomyTagType(props.value)
    default:
      return stateTagType(props.value)
  }
})
</script>

<template>
  <el-tag v-if="value" :type="type" :effect="effect" size="small">{{ value }}</el-tag>
  <span v-else class="muted">—</span>
</template>
