<script setup lang="ts">
defineProps<{ title: string; subtitle?: string; spec?: string }>()
</script>

<template>
  <div class="page-header">
    <div>
      <h1>
        {{ title }}
        <el-tag v-if="spec" size="small" type="info" effect="plain">{{ spec }}</el-tag>
      </h1>
      <p v-if="subtitle" class="subtitle">{{ subtitle }}</p>
    </div>
    <div class="actions">
      <slot name="actions" />
    </div>
  </div>
</template>

<style scoped>
.actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
</style>
