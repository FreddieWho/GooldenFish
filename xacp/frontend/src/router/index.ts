/** Routes mirroring the spec §10 information architecture. */
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import DefaultLayout from '@/layouts/DefaultLayout.vue'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/',
    component: DefaultLayout,
    children: [
      { path: '', redirect: '/dashboard' },
      {
        path: 'dashboard',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '总览', group: '运营', icon: 'Odometer' },
      },
      {
        path: 'accounts',
        name: 'accounts',
        component: () => import('@/views/AccountsView.vue'),
        meta: { title: '账号', group: '运营', icon: 'User' },
      },
      {
        path: 'accounts/:id',
        name: 'account-detail',
        component: () => import('@/views/AccountDetailView.vue'),
        meta: { title: '账号详情', hidden: true },
      },
      {
        path: 'items',
        name: 'items',
        component: () => import('@/views/ItemsView.vue'),
        meta: { title: '商品', group: '运营', icon: 'Goods' },
      },
      {
        path: 'messages',
        name: 'messages',
        component: () => import('@/views/MessagesView.vue'),
        meta: { title: '消息中心', group: '运营', icon: 'ChatDotRound' },
      },
      {
        path: 'orders',
        name: 'orders',
        component: () => import('@/views/OrdersView.vue'),
        meta: { title: '订单', group: '运营', icon: 'Tickets' },
      },
      {
        path: 'policies',
        name: 'policies',
        component: () => import('@/views/PoliciesView.vue'),
        meta: { title: '自动化策略', group: '运营', icon: 'SetUp' },
      },
      {
        path: 'adapters',
        name: 'adapters',
        component: () => import('@/views/AdaptersView.vue'),
        meta: { title: 'Adapter', group: '平台', icon: 'Connection' },
      },
      {
        path: 'incidents',
        name: 'incidents',
        component: () => import('@/views/IncidentsView.vue'),
        meta: { title: '异常中心', group: '平台', icon: 'Warning' },
      },
      {
        path: 'reliability',
        name: 'reliability',
        component: () => import('@/views/ReliabilityView.vue'),
        meta: { title: '对账与告警', group: '平台', icon: 'Aim' },
      },
      {
        path: 'audit',
        name: 'audit',
        component: () => import('@/views/AuditView.vue'),
        meta: { title: '日志与审计', group: '平台', icon: 'Document' },
      },
      {
        path: 'test-lab',
        name: 'test-lab',
        component: () => import('@/views/TestLabView.vue'),
        meta: { title: '测试实验室', group: '平台', icon: 'Cpu' },
      },
      {
        path: 'agent-workspace',
        name: 'agent-workspace',
        component: () => import('@/views/AgentWorkspaceView.vue'),
        meta: { title: 'Agent Workspace', group: 'Agent', icon: 'Monitor' },
      },
      {
        path: 'evaluation',
        name: 'evaluation',
        component: () => import('@/views/EvaluationLabView.vue'),
        meta: { title: 'Evaluation Lab', group: 'Agent', icon: 'DataAnalysis' },
      },
      {
        path: 'approvals',
        name: 'approvals',
        component: () => import('@/views/ApprovalCenterView.vue'),
        meta: { title: 'Approval Center', group: 'Agent', icon: 'Stamp' },
      },
      {
        path: 'deployments',
        name: 'deployments',
        component: () => import('@/views/DeploymentCenterView.vue'),
        meta: { title: 'Deployment Center', group: 'Agent', icon: 'Promotion' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && auth.isAuthenticated) {
    return { name: 'dashboard' }
  }
  return true
})

export default router
