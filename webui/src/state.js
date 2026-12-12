import { reactive } from 'vue'
import { DEFAULT_COLOR_THEME, normalizeColorTheme } from './themes.js'

function resolveInitialColorTheme() {
  if (typeof window !== 'undefined' && window.__M7A_COLOR_THEME__) {
    return normalizeColorTheme(window.__M7A_COLOR_THEME__)
  }
  try {
    const cached = localStorage.getItem('m7a_color_theme')
    if (cached) return normalizeColorTheme(cached)
  } catch {
    // ignore storage access errors
  }
  return DEFAULT_COLOR_THEME
}

function initialScheduler() {
  return {
    is_running: false,
    current_account_id: null,
    current_account_name: null,
    current_run_id: null,
    current_log_file: null,
    stop_requested: false,
    internet_retry_info: null,
    settings: {
      daily_run_enabled: false,
      daily_run_time: '04:00',
      check_internet: false,
      check_internet_Wait: 60,
      check_internet_MaxRetries: 3,
      allow_user_manual_run: true,
      debug_mode: false,
      global_log_level: 'follow',
      ui_theme: DEFAULT_COLOR_THEME,
    },
  }
}

export const store = reactive({
  // M3E 动态配色主题: 'default' | 'march7th' | 'evernight' | 'tenghuang' | 'hyacine' | 'cyrene'
  colorTheme: resolveInitialColorTheme(),

  // 认证配置与当前会话
  authConfigLoaded: false,
  authMode: 'token', // 'token' | 'oidc'
  authBrand: 'SSO',
  token: localStorage.getItem('m7a_session_token') || '',
  role: '', // 'admin' | 'user' | 'unauthorized' | ''
  username: '',
  displayName: '',
  avatar: '',
  accountIds: [],
  primaryAccountId: null,

  // 主题模式
  darkMode: localStorage.getItem('m7a_theme') === 'dark' ||
    (!localStorage.getItem('m7a_theme') && window.matchMedia('(prefers-color-scheme: dark)').matches),

  // 调度器与账号全局数据
  scheduler: initialScheduler(),
  previewTheme: false,
  statusUnavailable: false,
  accessVersion: 0,
  accounts: [],
  history: [],
  historyLoaded: false,

  // 轻量全局 Toast 通知
  toasts: [],

  // 全局确认弹窗
  confirmDialog: {
    visible: false,
    title: '',
    message: '',
    confirmText: '确定',
    cancelText: '取消',
    danger: false,
    resolve: null,
  },
})

export function applyColorTheme(themeId) {
  const normalized = normalizeColorTheme(themeId ?? store.colorTheme)
  store.colorTheme = normalized
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-m3e-theme', normalized)
  }
  try {
    localStorage.setItem('m7a_color_theme', normalized)
  } catch {
    // ignore storage errors
  }
}

export function applyTheme() {
  if (store.darkMode) {
    document.documentElement.classList.add('dark')
    localStorage.setItem('m7a_theme', 'dark')
  } else {
    document.documentElement.classList.remove('dark')
    localStorage.setItem('m7a_theme', 'light')
  }
  applyColorTheme(store.colorTheme)
}

export function toggleTheme() {
  store.darkMode = !store.darkMode
  applyTheme()
}

export function canManualRun() {
  return store.role === 'admin' || store.scheduler.settings?.allow_user_manual_run !== false
}

/**
 * 复制文本到剪贴板。
 * 优先使用 Clipboard API；在非 HTTPS（如通过局域网 IP 直接访问）环境下回退到 execCommand。
 */
export async function copyText(text) {
  if (!text) return false
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // fall through to legacy fallback
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.setAttribute('readonly', '')
    ta.style.position = 'fixed'
    ta.style.top = '-9999px'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    return ok
  } catch {
    return false
  }
}

export function buildInviteUrl(code) {
  return `${window.location.origin}${window.location.pathname}#/invite/${code}`
}

let toastSeq = 0
export function notify(message, type = 'info', duration = 3200) {
  const id = ++toastSeq
  store.toasts.push({ id, message, type })
  if (duration > 0) {
    setTimeout(() => {
      const idx = store.toasts.findIndex((t) => t.id === id)
      if (idx !== -1) store.toasts.splice(idx, 1)
    }, duration)
  }
}

export function confirmModal({
  title = '确认操作',
  message = '',
  confirmText = '确定',
  cancelText = '取消',
  danger = false,
}) {
  return new Promise((resolve) => {
    store.confirmDialog = {
      visible: true,
      title,
      message,
      confirmText,
      cancelText,
      danger,
      resolve,
    }
  })
}

export function resolveConfirmModal(accepted) {
  const fn = store.confirmDialog.resolve
  store.confirmDialog.visible = false
  store.confirmDialog.resolve = null
  if (fn) fn(accepted)
}

export function setSession(authData) {
  if (authData.token) {
    if (authData.token !== store.token) resetAccountState()
    store.token = authData.token
    localStorage.setItem('m7a_session_token', authData.token)
  }
  if (authData.mode) store.authMode = authData.mode
  if (authData.brand !== undefined) store.authBrand = authData.brand || 'SSO'
  store.role = authData.role || ''
  store.username = authData.username || ''
  store.displayName = authData.display_name || ''
  store.avatar = authData.avatar || ''
  store.accountIds = authData.account_ids || []
  store.primaryAccountId = authData.account_id || (store.accountIds[0] || null)
}

let generation = 0
let statusVersion = 0
let historyVersion = 0

function resetAccountState() {
  generation++
  store.accounts = []
  store.history = []
  store.historyLoaded = false
  store.scheduler = initialScheduler()
  store.statusUnavailable = false
  store.toasts = []
  resolveConfirmModal(false)
}

export function clearSession() {
  resetAccountState()
  store.token = ''
  store.role = ''
  store.username = ''
  store.displayName = ''
  store.avatar = ''
  store.accountIds = []
  store.primaryAccountId = null
  localStorage.removeItem('m7a_session_token')
}

export async function apiFetch(url, options = {}, format = 'json') {
  const session = generation
  const headers = new Headers(options.headers)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (store.token) headers.set('Authorization', `Bearer ${store.token}`)
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 30000)
  try {
    const response = await fetch(url, { ...options, headers, signal: controller.signal })
    const json = response.headers.get('content-type')?.includes('application/json')
    const data = response.ok && format === 'blob' ? await response.blob() : json ? await response.json() : null
    if (session !== generation) throw new Error('登录身份已切换')
    if (!response.ok) {
      if (response.status === 401 && (!url.startsWith('/api/auth/') || url === '/api/auth/me')) {
        clearSession()
        window.location.hash = '#/login'
      }
      const message = typeof data?.detail === 'string' ? data.detail : data?.message
      throw Object.assign(new Error(message || `请求失败 (${response.status})`), { status: response.status })
    }
    if (data === null) throw new Error('服务器返回了无法识别的数据')
    return data
  } catch (e) {
    if (controller.signal.aborted) throw new Error('请求超时，请检查网络并重试')
    throw e
  } finally {
    clearTimeout(timeout)
  }
}

export async function loadAuthConfig() {
  try {
    const cfg = await apiFetch('/api/auth/config')
    store.authMode = cfg.mode || 'token'
    store.authBrand = cfg.brand || 'SSO'
    if (cfg.ui_theme) {
      applyColorTheme(cfg.ui_theme)
    }
    store.authConfigLoaded = true
    return cfg
  } catch (e) {
    store.authConfigLoaded = true
    return { mode: 'token', brand: '', ui_theme: store.colorTheme }
  }
}

export async function fetchCurrentUser() {
  if (!store.token) return null
  try {
    const me = await apiFetch('/api/auth/me')
    setSession(me)
    return me
  } catch (e) {
    if (e.status !== 401) notify('暂时无法确认登录状态，请稍后重试', 'warning')
    return null
  }
}

export async function refreshStatus() {
  if (!store.token || !store.role || store.role === 'unauthorized') return
  const version = ++statusVersion
  const session = generation
  try {
    const data = await apiFetch('/api/status')
    if (version !== statusVersion || session !== generation) return
    if (data.ui_theme && !store.previewTheme && data.ui_theme !== store.colorTheme) applyColorTheme(data.ui_theme)
    if (store.role !== data.auth.role || store.accountIds.some(id => !data.auth.account_ids.includes(id))) {
      historyVersion++
      store.history = []
      store.historyLoaded = false
      store.accessVersion++
    }
    setSession(data.auth)
    store.scheduler = data.scheduler
    store.accounts = data.accounts
    store.statusUnavailable = false
    return data
  } catch (e) {
    if (version !== statusVersion || session !== generation) return
    if (e.status === 403 && store.authMode === 'oidc') {
      resetAccountState()
      store.role = 'unauthorized'
      window.location.hash = '#/unauthorized'
    } else {
      store.statusUnavailable = true
    }
  }
}

export async function fetchHistory() {
  if (!store.token || !store.role || store.role === 'unauthorized') return []
  const version = ++historyVersion
  const session = generation
  try {
    const list = await apiFetch('/api/history')
    if (version === historyVersion && session === generation) {
      store.history = list
      store.historyLoaded = true
    }
  } catch {
    if (!store.historyLoaded && session === generation) notify('暂时无法加载运行记录', 'warning')
  }
  return store.history
}
