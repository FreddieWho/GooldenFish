<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const app = useAppStore()
const auth = useAuthStore()

interface NavItem {
  name: string
  title: string
  path: string
}

const GROUP_ORDER = ['运营', '平台', 'Agent']

const groups = computed(() => {
  const parent = router.getRoutes().filter((r) => r.meta?.group && !r.meta?.hidden)
  const map = new Map<string, NavItem[]>()
  for (const r of parent) {
    const g = String(r.meta.group)
    if (!map.has(g)) map.set(g, [])
    map.get(g)!.push({ name: String(r.name), title: String(r.meta.title), path: r.path })
  }
  return GROUP_ORDER.filter((g) => map.has(g)).map((g) => ({ group: g, items: map.get(g)! }))
})

const activeMenu = computed(() => route.path)
const pageTitle = computed(() => String(route.meta?.title ?? 'XACP'))

function logout(): void {
  auth.logout()
  ElMessage.success('已退出登录')
  router.push({ name: 'login' })
}

onMounted(() => {
  app.loadAccounts()
})
</script>

<template>
  <el-container class="shell">
    <el-aside :width="app.sidebarCollapsed ? '64px' : '212px'" class="aside">
      <div class="brand">
        <span class="logo">X</span>
        <span v-if="!app.sidebarCollapsed" class="brand-text">XACP 控制平面</span>
      </div>
      <el-menu :default-active="activeMenu" :collapse="app.sidebarCollapsed" router class="menu">
        <template v-for="g in groups" :key="g.group">
          <div v-if="!app.sidebarCollapsed" class="menu-group">{{ g.group }}</div>
          <el-menu-item v-for="it in g.items" :key="it.name" :index="it.path">
            <span>{{ it.title }}</span>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="topbar">
        <div class="topbar-left">
          <el-button link @click="app.toggleSidebar()">☰</el-button>
          <span class="page-title">{{ pageTitle }}</span>
        </div>
        <div class="topbar-right">
          <el-select
            v-model="app.currentAccountId"
            placeholder="选择账号"
            size="small"
            style="width: 190px"
            filterable
            clearable
            @change="app.setAccount($event)"
          >
            <el-option v-for="a in app.accounts" :key="a.id" :label="a.name" :value="a.id" />
          </el-select>
          <el-tooltip content="自动刷新实时数据">
            <el-switch v-model="app.autoRefresh" size="small" active-text="实时" />
          </el-tooltip>
          <el-dropdown @command="logout">
            <span class="user">{{ auth.username || 'admin' }} ▾</span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main">
        <router-view v-slot="{ Component }">
          <keep-alive :max="4">
            <component :is="Component" :key="route.fullPath" />
          </keep-alive>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.shell {
  height: 100vh;
}

.aside {
  background: #111827;
  transition: width 0.18s ease;
  overflow-x: hidden;
}

.brand {
  height: 56px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  color: #f9fafb;
  border-bottom: 1px solid #1f2937;
}

.logo {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  background: var(--xacp-brand);
  color: #fff;
  display: grid;
  place-items: center;
  font-weight: 700;
  flex: none;
}

.brand-text {
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
}

.menu {
  border-right: none;
  background: transparent;
}

.menu-group {
  padding: 14px 16px 6px;
  color: #6b7280;
  font-size: 11px;
  letter-spacing: 0.08em;
}

:deep(.el-menu) {
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #cbd5e1;
  --el-menu-hover-bg-color: #1f2937;
  --el-menu-active-color: #fff;
}

:deep(.el-menu-item.is-active) {
  background: var(--xacp-brand);
  border-radius: 8px;
  margin: 0 8px;
}

.topbar {
  height: 56px;
  background: #fff;
  border-bottom: 1px solid var(--xacp-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.page-title {
  font-weight: 600;
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 14px;
}

.user {
  cursor: pointer;
  font-size: 13px;
}

.main {
  background: var(--xacp-bg);
  padding: 0;
  overflow-y: auto;
}
</style>
