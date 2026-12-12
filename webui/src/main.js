import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'
import App from './App.vue'
import './style.css'
import { applyTheme, fetchCurrentUser, loadAuthConfig, refreshStatus, store } from './state.js'

// Material 3 Expressive (M3E) 视图
const LoginView = () => import('./views/m3e/LoginView.vue')
const UnauthorizedView = () => import('./views/m3e/UnauthorizedView.vue')
const DashboardView = () => import('./views/m3e/DashboardView.vue')
const SpecialView = () => import('./views/m3e/SpecialView.vue')
const AccountsView = () => import('./views/m3e/AccountsView.vue')
const TasksView = () => import('./views/m3e/TasksView.vue')
const SettingsView = () => import('./views/m3e/SettingsView.vue')
const InviteView = () => import('./views/m3e/InviteView.vue')

applyTheme()

const routes = [
  { path: '/', redirect: '/dashboard' },
  {
    path: '/login',
    name: 'login',
    component: LoginView,
    meta: { public: true },
  },
  {
    path: '/invite/:code',
    name: 'invite',
    component: InviteView,
    meta: { public: true },
  },
  {
    path: '/unauthorized',
    name: 'unauthorized',
    component: UnauthorizedView,
  },
  {
    path: '/dashboard',
    name: 'dashboard',
    component: DashboardView,
  },
  {
    path: '/special',
    name: 'special',
    component: SpecialView,
  },
  {
    path: '/accounts',
    name: 'accounts',
    component: AccountsView,
  },
  {
    path: '/tasks',
    name: 'tasks',
    component: TasksView,
  },
  {
    path: '/settings',
    name: 'settings',
    component: SettingsView,
    meta: { adminOnly: true },
  },
]

routes.push({ path: '/:pathMatch(.*)*', redirect: '/dashboard' })

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

router.beforeEach(async (to, from, next) => {
  if (!store.authConfigLoaded) {
    await loadAuthConfig()
  }

  // 检查 URL Search 参数中是否有 OIDC 回调的 code & state
  const urlParams = new URLSearchParams(window.location.search)
  const hasOidcCallback = urlParams.has('code') && urlParams.has('state')
  if (hasOidcCallback && to.name !== 'login') {
    return next({ name: 'login' })
  }

  if (store.token && !store.role && !hasOidcCallback) await fetchCurrentUser()
  if (!to.meta.public && store.role && !store.accounts.length) await refreshStatus()

  if (to.meta.public) {
    if (to.name === 'invite' && !hasOidcCallback) {
      return next()
    }
    if (store.token && store.role && !hasOidcCallback) {
      if (store.role === 'unauthorized') return next({ name: 'unauthorized' })
      return next({ name: 'dashboard' })
    }
    return next()
  }

  if (!store.token || !store.role) {
    return next({ name: 'login' })
  }

  if (store.role === 'unauthorized' && to.name !== 'unauthorized') {
    return next({ name: 'unauthorized' })
  }

  if (store.role !== 'unauthorized' && to.name === 'unauthorized') {
    return next({ name: 'dashboard' })
  }

  if (to.meta.adminOnly && store.role !== 'admin') {
    return next({ name: 'dashboard' })
  }

  next()
})

createApp(App).use(router).mount('#app')
