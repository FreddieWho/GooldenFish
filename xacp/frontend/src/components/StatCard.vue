<script setup lang="ts">
withDefaults(
  defineProps<{ label: string; value: string | number; hint?: string; tone?: 'default' | 'danger' | 'warning' | 'success' }>(),
  { tone: 'default' },
)
</script>

<template>
  <div class="stat" :class="`tone-${tone}`">
    <div class="label">{{ label }}</div>
    <div class="value">{{ value }}</div>
    <div v-if="hint" class="hint">{{ hint }}</div>
  </div>
</template>

<style scoped>
.stat {
  background: #fff;
  border: 1px solid var(--xacp-border);
  border-radius: var(--xacp-radius);
  padding: 14px 16px;
}

.label {
  font-size: 12px;
  color: var(--xacp-text-muted);
}

.value {
  font-size: 24px;
  font-weight: 650;
  margin-top: 6px;
  line-height: 1.2;
}

.hint {
  margin-top: 4px;
  font-size: 12px;
  color: var(--xacp-text-muted);
}

.tone-danger .value {
  color: var(--xacp-danger);
}

.tone-warning .value {
  color: var(--xacp-warning);
}

.tone-success .value {
  color: var(--xacp-success);
}
</style>
