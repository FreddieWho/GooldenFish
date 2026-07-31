/** Global UI state: currently selected account, sidebar, live-refresh toggle. */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import api from '@/api'
import type { Account } from '@/api/types'

export const useAppStore = defineStore('app', () => {
  const accounts = ref<Account[]>([])
  const currentAccountId = ref<string | null>(localStorage.getItem('xacp.account'))
  const sidebarCollapsed = ref(false)
  const autoRefresh = ref(true)
  const loading = ref(false)
  const lastError = ref<string | null>(null)

  async function loadAccounts(): Promise<void> {
    loading.value = true
    lastError.value = null
    try {
      accounts.value = await api.accounts.list()
      if (!currentAccountId.value && accounts.value.length) {
        setAccount(accounts.value[0].id)
      }
    } catch (e) {
      lastError.value = (e as Error).message
      accounts.value = []
    } finally {
      loading.value = false
    }
  }

  function setAccount(id: string | null): void {
    currentAccountId.value = id
    if (id) localStorage.setItem('xacp.account', id)
    else localStorage.removeItem('xacp.account')
  }

  function toggleSidebar(): void {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }

  return {
    accounts,
    currentAccountId,
    sidebarCollapsed,
    autoRefresh,
    loading,
    lastError,
    loadAccounts,
    setAccount,
    toggleSidebar,
  }
})
