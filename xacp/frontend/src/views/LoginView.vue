<script setup lang="ts">
/** §10.1 登录页 — 本地管理员登录、可选 TOTP、失败次数限制、最后登录记录。 */
import { ElMessage } from 'element-plus'
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import { formatTime } from '@/utils/format'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const form = reactive({ username: 'admin', password: '', totp: '' })
const useTotp = ref(false)
const submitting = ref(false)

const lockHint = computed(() => {
  if (!auth.isLocked || !auth.lockedUntil) return ''
  const mins = Math.ceil((auth.lockedUntil - Date.now()) / 60000)
  return `登录已锁定，请在约 ${mins} 分钟后重试`
})

async function submit(): Promise<void> {
  submitting.value = true
  try {
    await auth.login(form.username, form.password, useTotp.value ? form.totp : undefined)
    ElMessage.success('登录成功')
    const redirect = (route.query.redirect as string) || '/dashboard'
    router.push(redirect)
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="card">
      <div class="head">
        <span class="logo">X</span>
        <div>
          <h1>XACP 控制平面</h1>
          <p class="muted">闲鱼自动化 · 本地管理员登录</p>
        </div>
      </div>

      <el-alert
        v-if="auth.isLocked"
        type="error"
        :closable="false"
        :title="lockHint"
        show-icon
        style="margin-bottom: 14px"
      />
      <el-alert
        v-else-if="auth.failedAttempts > 0"
        type="warning"
        :closable="false"
        :title="`密码错误，剩余尝试次数 ${auth.remainingAttempts}`"
        show-icon
        style="margin-bottom: 14px"
      />

      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="管理员账号">
          <el-input v-model="form.username" placeholder="admin" autocomplete="username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="请输入本地管理员密码"
            autocomplete="current-password"
          />
        </el-form-item>
        <el-form-item>
          <el-checkbox v-model="useTotp">使用 TOTP 动态口令</el-checkbox>
        </el-form-item>
        <el-form-item v-if="useTotp" label="动态口令">
          <el-input v-model="form.totp" maxlength="6" placeholder="6 位数字" />
        </el-form-item>
        <el-button
          type="primary"
          style="width: 100%"
          :loading="submitting"
          :disabled="auth.isLocked"
          @click="submit"
        >
          登录
        </el-button>
      </el-form>

      <div class="foot muted">
        最后登录：{{ formatTime(auth.lastLoginAt) }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: grid;
  place-items: center;
  background: radial-gradient(1200px 600px at 20% -10%, #dbeafe 0%, #f5f7fa 60%);
}

.card {
  width: 380px;
  background: #fff;
  border: 1px solid var(--xacp-border);
  border-radius: 14px;
  padding: 26px 26px 20px;
  box-shadow: 0 18px 40px rgba(15, 23, 42, 0.08);
}

.head {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 20px;
}

.logo {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: var(--xacp-brand);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 20px;
  font-weight: 700;
}

h1 {
  margin: 0;
  font-size: 17px;
}

.head p {
  margin: 2px 0 0;
  font-size: 12px;
}

.foot {
  margin-top: 16px;
  font-size: 12px;
  text-align: center;
}
</style>
