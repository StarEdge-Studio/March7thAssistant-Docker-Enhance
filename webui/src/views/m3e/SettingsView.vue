<template>
  <div class="max-w-3xl mx-auto space-y-5">
    <!-- M3E 标题栏 -->
    <div
      class="rounded-[28px] p-5 sm:p-6 border flex items-center justify-between gap-4"
      style="background-color: var(--m3-surface-container-low); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
    >
      <div>
        <h2 class="text-lg sm:text-xl font-extrabold tracking-tight" style="color: var(--m3-on-surface);">
          全局设置
        </h2>
        <p class="mt-1 text-xs sm:text-sm" style="color: var(--m3-on-surface-variant);">
          管理界面主题配色、多账号队列定时触发时间、网络预检以及日志调试选项
        </p>
      </div>

      <button
        type="button"
        :disabled="loadingSettings || saving || loadFailed"
        class="m3-btn m3-btn-filled px-6 py-3 text-xs sm:text-sm shrink-0 shadow-xs disabled:opacity-55"
        @click="saveSettings"
      >
        <M3LoadingIndicator v-if="saving" size="xs" variant="inherit" />
        <span>{{ saving ? '保存中...' : '保存设置' }}</span>
      </button>
    </div>

    <!-- 加载中 -->
    <div
      v-if="loadingSettings"
      class="m3-card p-14 flex flex-col items-center justify-center gap-3.5"
    >
      <M3LoadingIndicator size="lg" variant="contained" label="正在加载全局设置" />
      <span class="text-xs font-medium" style="color: var(--m3-on-surface-variant);">正在加载全局设置...</span>
    </div>

    <button v-else-if="loadFailed" class="m3-btn m3-btn-tonal px-5 py-3" @click="loadSettings">重新加载全局设置</button>
    <template v-else>
      <!-- 0. M3E 全局配色主题 -->
      <div class="m3-card m3-stagger-item p-5 sm:p-6 space-y-4" style="--stagger-index: 0;">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">
              界面主题配色 (Material 3 Expressive)
            </h3>
            <p class="text-xs mt-0.5" style="color: var(--m3-on-surface-variant);">
              点击卡片可实时预览，点击右上角「保存设置」后将对全局所有设备生效（均支持浅色与深色模式）
            </p>
          </div>
          <button
            type="button"
            class="m3-btn m3-btn-tonal px-3.5 py-2 text-xs shrink-0"
            @click="toggleTheme"
          >
            {{ store.darkMode ? '切换浅色外观' : '切换深色外观' }}
          </button>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          <button
            v-for="theme in M3_THEMES"
            :key="theme.id"
            type="button"
            :aria-pressed="form.ui_theme === theme.id"
            class="group text-left p-4 rounded-[22px] border transition-all duration-200 flex flex-col justify-between gap-3 scroll-my-24"
            :style="form.ui_theme === theme.id
              ? {
                  backgroundColor: 'color-mix(in srgb, var(--m3-primary-container) 42%, var(--m3-surface-container-low))',
                  color: 'var(--m3-on-surface)',
                  borderColor: 'var(--m3-primary)',
                  boxShadow: '0 0 0 1px var(--m3-primary)',
                }
              : {
                  backgroundColor: 'var(--m3-surface-container-low)',
                  color: 'var(--m3-on-surface)',
                  borderColor: 'color-mix(in srgb, var(--m3-outline-variant) 50%, transparent)',
                }"
            @click="selectThemePreview(theme.id)"
          >
            <div class="flex items-center justify-between gap-2 w-full">
              <div :data-palette="theme.id" class="flex items-center gap-1.5" aria-hidden="true">
                <span
                  v-for="role in swatchRoles"
                  :key="role"
                  class="w-6 h-6 rounded-full border border-black/10 dark:border-white/15 shadow-xs transition-transform duration-200 group-hover:scale-110"
                  :style="{ backgroundColor: `var(--m3-${role})` }"
                ></span>
              </div>
              <span
                v-if="form.ui_theme === theme.id"
                class="w-6 h-6 rounded-full flex items-center justify-center"
                style="background-color: var(--m3-primary); color: var(--m3-on-primary);"
              >
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2.8" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" d="m4.5 12.75 6 6 9-13.5" />
                </svg>
              </span>
            </div>

            <div class="space-y-0.5">
              <div class="text-xs sm:text-sm font-extrabold">{{ theme.name }}</div>
              <div class="text-[11px] opacity-80 leading-snug">{{ theme.subtitle }}</div>
            </div>
          </button>
        </div>
      </div>

      <!-- 1. 每日定时任务 -->
      <div class="m3-card m3-card-interactive m3-stagger-item p-5 sm:p-6 space-y-4" style="--stagger-index: 1;">
        <div class="flex items-center justify-between gap-4">
          <div>
            <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">每日自动运行队列</h3>
            <p class="text-xs mt-0.5" style="color: var(--m3-on-surface-variant);">
              到达指定时间后，按顺序依次执行所有「已启用」的游戏账号
            </p>
          </div>
          <M3Switch v-model="form.daily_run_enabled" />
        </div>

        <Transition name="m3-expand">
          <div v-if="form.daily_run_enabled" class="space-y-3">
            <div v-for="(_, index) in times" :key="index" class="flex flex-wrap items-center gap-3">
              <label :for="'run-time-' + index" class="text-xs font-bold">每日触发时间 {{ index + 1 }}</label>
              <input :id="'run-time-' + index" v-model="times[index]" type="time" class="m3-input font-mono !text-sm" />
              <button v-if="times.length > 1" class="m3-btn m3-btn-error px-3 py-2 text-xs" @click="times.splice(index, 1)">移除</button>
            </div>
            <button class="m3-btn m3-btn-tonal px-4 py-2 text-xs" @click="times.push('')">添加时间</button>
          </div>
        </Transition>
        <label class="flex flex-wrap items-center gap-3 text-xs font-bold">
          单账号运行时限（分钟）
          <input v-model.number="form.account_timeout_minutes" type="number" min="1" max="1440" class="m3-input w-28" />
        </label>
        <p class="text-xs text-[var(--m3-on-surface-variant)]">包含排队和登录等待。超时会停止当前账号，继续下一个账号。</p>
      </div>

      <!-- 2. 外网连通性预检 -->
      <div class="m3-card m3-card-interactive m3-stagger-item p-5 sm:p-6 space-y-4" style="--stagger-index: 2;">
        <div class="flex items-center justify-between gap-4">
          <div>
            <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">运行前网络连通性检查</h3>
            <p class="text-xs mt-0.5" style="color: var(--m3-on-surface-variant);">
              启动任务队列前检测米哈游及外网连通性，断网时自动等待重试
            </p>
          </div>
          <M3Switch v-model="form.check_internet" />
        </div>

        <Transition name="m3-expand">
          <div
            v-if="form.check_internet"
            class="pt-4 border-t grid grid-cols-1 sm:grid-cols-2 gap-4"
            style="border-color: color-mix(in srgb, var(--m3-outline-variant) 40%, transparent);"
          >
            <div class="space-y-1.5">
              <label class="block text-xs font-bold" style="color: var(--m3-on-surface-variant);">
                失败后重试等待间隔（秒）
              </label>
              <input
                v-model.number="form.check_internet_Wait"
                type="number"
                min="5"
                max="3600"
                class="m3-input w-full"
              />
            </div>
            <div class="space-y-1.5">
              <label class="block text-xs font-bold" style="color: var(--m3-on-surface-variant);">
                最大重试次数
              </label>
              <input
                v-model.number="form.check_internet_MaxRetries"
                type="number"
                min="1"
                max="30"
                class="m3-input w-full"
              />
            </div>
          </div>
        </Transition>
      </div>

      <!-- 3. 用户手动运行权限 -->
      <div class="m3-card m3-card-interactive m3-stagger-item p-5 sm:p-6 flex items-center justify-between gap-4" style="--stagger-index: 3;">
        <div>
          <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">
            允许用户手动运行自己账号
          </h3>
          <p class="text-xs mt-0.5" style="color: var(--m3-on-surface-variant);">
            关闭后普通用户侧将隐藏「立即运行」与「单独运行」按钮，仅由每日定时队列或管理员触发执行
          </p>
        </div>
        <M3Switch v-model="form.allow_user_manual_run" />
      </div>

      <!-- 4. 全局日志设置 -->
      <div class="m3-card m3-card-interactive m3-stagger-item p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4" style="--stagger-index: 4;">
        <div class="space-y-0.5">
          <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">
            全局日志设置
          </h3>
          <p class="text-xs" style="color: var(--m3-on-surface-variant);">
            控制小助手执行任务时的日志记录等级，可跟随账号配置或全局统一设定
          </p>
        </div>
        <div class="inline-flex rounded-full p-1 border shrink-0" style="background-color: var(--m3-surface-container-high); border-color: var(--m3-outline-variant);">
          <button
            v-for="opt in logLevelOptions"
            :key="opt.value"
            type="button"
            class="px-3.5 py-1.5 rounded-full text-xs font-bold transition-all duration-200"
            :style="form.global_log_level === opt.value
              ? { backgroundColor: 'var(--m3-primary)', color: 'var(--m3-on-primary)' }
              : { color: 'var(--m3-on-surface-variant)' }"
            @click="form.global_log_level = opt.value"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>

      <!-- 5. 调试模拟模式 -->
      <div class="m3-card m3-card-interactive m3-stagger-item p-5 sm:p-6 flex items-center justify-between gap-4" style="--stagger-index: 5;">
        <div>
          <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">
            调试模拟运行模式 (Debug Mock)
          </h3>
          <p class="text-xs mt-0.5" style="color: var(--m3-on-surface-variant);">
            开启后点击「立即运行」将输出模拟阶段日志而不真正拉起 Chrome 浏览器，方便测试多账号队列与日志展示
          </p>
        </div>
        <M3Switch v-model="form.debug_mode" />
      </div>

      <!-- 6. 当前认证与前端主题状态说明 -->
      <div class="m3-card m3-stagger-item p-5 sm:p-6 space-y-3" style="--stagger-index: 6;">
        <h3 class="text-sm sm:text-base font-extrabold" style="color: var(--m3-on-surface);">
          系统运行环境与认证模式
        </h3>
        <div class="text-xs space-y-2 leading-relaxed" style="color: var(--m3-on-surface-variant);">
          <div class="flex flex-wrap items-center gap-2">
            <span>当前身份认证模式:</span>
            <span
              class="px-2.5 py-0.5 rounded-full font-bold"
              style="background-color: var(--m3-primary-container); color: var(--m3-on-primary-container);"
            >
              {{ store.authMode === 'oidc' ? `OIDC 统一身份认证 (${store.authBrand})` : 'Token 访问密钥模式' }}
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <span>当前 M3E 配色主题:</span>
            <span
              class="px-2.5 py-0.5 rounded-full font-bold"
              style="background-color: var(--m3-tertiary-container); color: var(--m3-on-tertiary-container);"
            >
              {{ currentThemeLabel }}
            </span>
          </div>
          <p>
            提示：当环境变量同时配置了 <code>OIDC_ENDPOINT</code>、<code>OIDC_CLIENT_ID</code>、<code>OIDC_CLIENT_SECRET</code>（以及可选的 <code>OIDC_BRAND</code> 和 <code>OIDC_ADMIN_USERNAME</code>）时自动启用 OIDC PKCE 模式；否则使用 <code>WEBUI_TOKEN</code> 密钥模式。
          </p>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import M3LoadingIndicator from '../../components/m3e/M3LoadingIndicator.vue'
import M3Switch from '../../components/m3e/M3Switch.vue'
import { apiFetch, applyColorTheme, notify, refreshStatus, store, toggleTheme } from '../../state.js'
import { DEFAULT_COLOR_THEME, M3_THEMES, normalizeColorTheme } from '../../themes.js'

const loadingSettings = ref(true)
const loadFailed = ref(false)
const times = ref(['04:00'])
const saving = ref(false)
const savedThemeId = ref(store.colorTheme || DEFAULT_COLOR_THEME)
const swatchRoles = computed(() => store.darkMode
  ? ['primary', 'primary-container', 'secondary', 'tertiary']
  : ['primary', 'primary-container', 'secondary-container', 'tertiary-container'])

const form = reactive({
  daily_run_enabled: false,
  daily_run_time: '04:00',
  account_timeout_minutes: 240,
  check_internet: false,
  check_internet_Wait: 60,
  check_internet_MaxRetries: 3,
  allow_user_manual_run: true,
  debug_mode: false,
  global_log_level: 'follow',
  ui_theme: store.colorTheme || DEFAULT_COLOR_THEME,
})

const logLevelOptions = [
  { label: '跟随账号配置', value: 'follow' },
  { label: '仅INFO', value: 'info' },
  { label: '详细', value: 'debug' },
]

const currentThemeLabel = computed(() => {
  return M3_THEMES.find((t) => t.id === form.ui_theme)?.name || M3_THEMES[0].name
})

function selectThemePreview(themeId) {
  const normalized = normalizeColorTheme(themeId)
  form.ui_theme = normalized
  store.previewTheme = true
  applyColorTheme(normalized)
}

async function loadSettings() {
  loadingSettings.value = true
  try {
    const res = await apiFetch('/api/settings')
    Object.assign(form, res)
    times.value = form.daily_run_time.split(',')
    loadFailed.value = false
    const normalizedTheme = normalizeColorTheme(res.ui_theme)
    form.ui_theme = normalizedTheme
    savedThemeId.value = normalizedTheme
    applyColorTheme(normalizedTheme)
  } catch (e) {
    loadFailed.value = true
    notify(e.message || '加载调度设置失败', 'error')
  } finally {
    loadingSettings.value = false
  }
}

async function saveSettings() {
  if (!form.daily_run_enabled) times.value = times.value.filter(Boolean)
  if (!times.value.length) times.value = ['04:00']
  if (times.value.some(t => !t)) return notify('请填写或移除空白的触发时间', 'warning')
  form.daily_run_time = [...new Set(times.value)].sort().join(',')
  saving.value = true
  try {
    const normalizedTheme = normalizeColorTheme(form.ui_theme)
    form.ui_theme = normalizedTheme
    await apiFetch('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(form),
    })
    times.value = form.daily_run_time.split(',')
    savedThemeId.value = normalizedTheme
    store.previewTheme = false
    applyColorTheme(normalizedTheme)
    notify('全局设置已保存生效', 'success')
    await refreshStatus()
  } catch (e) {
    notify(e.message || '保存设置失败', 'error')
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadSettings()
})

onUnmounted(() => {
  store.previewTheme = false
  // 若用户预览了其他配色但未点击保存，离开设置页时还原已保存的主题
  if (form.ui_theme !== savedThemeId.value) {
    applyColorTheme(savedThemeId.value)
  }
})
</script>
