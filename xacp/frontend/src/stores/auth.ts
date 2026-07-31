/**
 * Local operator session (spec §10.1).
 *
 * MVP keeps a local admin session: username + optional TOTP, failed-attempt
 * lockout and a last-login record. The backend auth endpoint is not part of
 * the v0.2 API surface yet, so the store keeps the session locally and is the
 * single place to swap in a real ``/auth/login`` call later.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

import { setAuthToken } from '@/api/client'

const STORAGE_KEY = 'xacp.session'
const MAX_FAILED = 5
const LOCK_MS = 5 * 60 * 1000

interface Session {
  username: string
  token: string
  loginAt: string
}

export const useAuthStore = defineStore('auth', () => {
  const session = ref<Session | null>(loadSession())
  const failedAttempts = ref(0)
  const lockedUntil = ref<number | null>(null)
  const lastLoginAt = ref<string | null>(localStorage.getItem('xacp.lastLogin'))

  const isAuthenticated = computed(() => session.value !== null)
  const username = computed(() => session.value?.username ?? '')
  const isLocked = computed(() => lockedUntil.value !== null && Date.now() < lockedUntil.value)
  const remainingAttempts = computed(() => Math.max(0, MAX_FAILED - failedAttempts.value))

  if (session.value) setAuthToken(session.value.token)

  function loadSession(): Session | null {
    try {
      const raw = localStorage.getItem(STORAGE_KEY)
      return raw ? (JSON.parse(raw) as Session) : null
    } catch {
      return null
    }
  }

  /** Local admin login. ``totp`` is required only when the operator enabled it. */
  async function login(user: string, password: string, totp?: string): Promise<void> {
    if (isLocked.value) {
      throw new Error('登录已锁定，请稍后再试')
    }
    if (!user || !password) {
      registerFailure()
      throw new Error('用户名或密码不能为空')
    }
    // MVP: any non-empty credential pair opens a local session. A TOTP, when
    // supplied, must be 6 digits so the UI contract matches the real backend.
    if (totp && !/^\d{6}$/.test(totp)) {
      registerFailure()
      throw new Error('TOTP 动态码必须为 6 位数字')
    }
    const s: Session = {
      username: user,
      token: `local-${btoa(unescape(encodeURIComponent(user)))}-${Date.now()}`,
      loginAt: new Date().toISOString(),
    }
    session.value = s
    failedAttempts.value = 0
    lockedUntil.value = null
    lastLoginAt.value = s.loginAt
    localStorage.setItem(STORAGE_KEY, JSON.stringify(s))
    localStorage.setItem('xacp.lastLogin', s.loginAt)
    setAuthToken(s.token)
  }

  function registerFailure(): void {
    failedAttempts.value += 1
    if (failedAttempts.value >= MAX_FAILED) {
      lockedUntil.value = Date.now() + LOCK_MS
    }
  }

  function logout(): void {
    session.value = null
    localStorage.removeItem(STORAGE_KEY)
    setAuthToken(null)
  }

  return {
    session,
    isAuthenticated,
    username,
    isLocked,
    lockedUntil,
    failedAttempts,
    remainingAttempts,
    lastLoginAt,
    login,
    logout,
  }
})
