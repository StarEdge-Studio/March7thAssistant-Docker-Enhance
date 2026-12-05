import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { apiFetch, canManualRun, confirmModal, notify, refreshStatus, store } from './state.js'

const UNKNOWABLE_DEFAULTS = {
  unknowable_mode: '分形档案',
  unknowable_tendency: '终结技',
  unknowable_difficulty: 0,
  unknowable_team_number: 1,
  unknowable_fourth_plane: false,
  unknowable_workbench: true,
  unknowable_rewrite_limit: 20,
  unknowable_count: 1,
  unknowable_retry_defeat: true,
  unknowable_time_limit: 240,
  unknowable_max_restarts: 3,
}

export function taskStateMeta(task, accountId = '') {
  if (!task) return { kind: 'new', text: '未运行', tone: 'neutral' }
  const isThisRunning =
    store.scheduler.is_running &&
    (!accountId || store.scheduler.current_account_id === accountId) &&
    task.actions?.some((a) => a.action === store.scheduler.current_task_id)
  if (isThisRunning) {
    return { kind: 'running', text: '正在运行', tone: 'accent' }
  }
  if (task.is_done) {
    return { kind: 'done', text: '已领完', tone: 'success' }
  }
  if (task.ended) {
    return { kind: 'ended', text: '已结束', tone: 'neutral' }
  }
  if (!task.supported) {
    return { kind: 'unsupported', text: '当前不支持', tone: 'neutral' }
  }
  if (!task.last_run) {
    return { kind: 'new', text: '未运行', tone: 'neutral' }
  }
  const st = task.last_run.status
  if (st === 'success') return { kind: 'success', text: '上次完成', tone: 'success' }
  if (st === 'stopped') return { kind: 'stopped', text: '上次已停止', tone: 'warning' }
  if (st === 'running') return { kind: 'running', text: '正在运行', tone: 'accent' }
  return { kind: 'failed', text: '上次未完成', tone: 'error' }
}

export function formatDoneDate(ts) {
  const num = Number(ts)
  if (!num || Number.isNaN(num)) return ''
  const d = new Date(num * 1000)
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${mm}-${dd}`
}

export function useSpecialTasksView() {
  const router = useRouter()

  const loading = ref(true)
  const saving = ref(false)
  const togglingDoneId = ref('')
  const runningAction = ref('')
  const stoppingRun = ref(false)
  const showFinished = ref(false)

  const selectedAccountId = ref('')
  const selectedTaskId = ref('')
  const tasks = ref([])
  const choices = reactive({
    unknowable_mode: ['分形档案', '庸众集'],
    unknowable_tendency: ['终结技', '持续伤害', '追加攻击', '击破'],
  })
  const cfg = reactive({ ...UNKNOWABLE_DEFAULTS })

  const activeTasks = computed(() => tasks.value.filter((t) => !t.is_done && !t.ended))
  const finishedTasks = computed(() => tasks.value.filter((t) => t.is_done || t.ended))

  const selectedTask = computed(() => {
    const found = tasks.value.find((t) => t.id === selectedTaskId.value)
    if (found) return found
    return activeTasks.value[0] || tasks.value[0] || null
  })

  const isCollectionMode = computed(() => cfg.unknowable_mode === '庸众集')

  const isCurrentAccountRunning = computed(() => {
    return (
      store.scheduler.is_running &&
      store.scheduler.current_account_id === selectedAccountId.value
    )
  })

  function applyConfig(rawConfig) {
    const src = rawConfig && typeof rawConfig === 'object' ? rawConfig : {}
    for (const [k, defVal] of Object.entries(UNKNOWABLE_DEFAULTS)) {
      if (src[k] !== undefined && src[k] !== null) {
        cfg[k] = typeof defVal === 'boolean' ? Boolean(src[k]) : src[k]
      } else {
        cfg[k] = defVal
      }
    }
  }

  async function loadSpecialData(accountId) {
    const targetId = accountId ?? selectedAccountId.value
    loading.value = true
    try {
      const qs = targetId ? `?account_id=${encodeURIComponent(targetId)}` : ''
      const res = await apiFetch(`/api/special${qs}`)
      if (res.account_id) {
        selectedAccountId.value = res.account_id
      }
      tasks.value = Array.isArray(res.tasks) ? res.tasks : []
      if (res.choices) {
        if (Array.isArray(res.choices.unknowable_mode) && res.choices.unknowable_mode.length) {
          choices.unknowable_mode = res.choices.unknowable_mode
        }
        if (Array.isArray(res.choices.unknowable_tendency) && res.choices.unknowable_tendency.length) {
          choices.unknowable_tendency = res.choices.unknowable_tendency
        }
      }
      applyConfig(res.config)
      if (!selectedTaskId.value || !tasks.value.some((t) => t.id === selectedTaskId.value)) {
        const firstActive = tasks.value.find((t) => !t.is_done && !t.ended)
        selectedTaskId.value = firstActive?.id || tasks.value[0]?.id || ''
      }
    } catch (e) {
      notify(e.message || '加载专项任务失败', 'error')
    } finally {
      loading.value = false
    }
  }

  function buildValidatedPayload() {
    const clamp = (val, min, max, fallback) => {
      const num = Number(val)
      if (!Number.isFinite(num)) return fallback
      return Math.max(min, Math.min(max, Math.round(num)))
    }
    return {
      unknowable_mode: String(cfg.unknowable_mode || UNKNOWABLE_DEFAULTS.unknowable_mode),
      unknowable_tendency: String(cfg.unknowable_tendency || UNKNOWABLE_DEFAULTS.unknowable_tendency),
      unknowable_difficulty: clamp(cfg.unknowable_difficulty, 0, 6, 0),
      unknowable_team_number: clamp(cfg.unknowable_team_number, 1, 19, 1),
      unknowable_fourth_plane: Boolean(cfg.unknowable_fourth_plane),
      unknowable_workbench: Boolean(cfg.unknowable_workbench),
      unknowable_rewrite_limit: clamp(cfg.unknowable_rewrite_limit, 0, 99, 20),
      unknowable_count: clamp(cfg.unknowable_count, 1, 99, 1),
      unknowable_retry_defeat: Boolean(cfg.unknowable_retry_defeat),
      unknowable_time_limit: clamp(cfg.unknowable_time_limit, 0, 1440, 240),
      unknowable_max_restarts: clamp(cfg.unknowable_max_restarts, 0, 99, 3),
    }
  }

  async function saveUnknowableConfig(silent = false) {
    if (!selectedAccountId.value) return false
    saving.value = true
    try {
      const payload = buildValidatedPayload()
      applyConfig(payload)
      await apiFetch(`/api/accounts/${selectedAccountId.value}/config`, {
        method: 'PUT',
        body: JSON.stringify({ config: payload }),
      })
      if (!silent) {
        notify('不可知域设置已保存', 'success')
      }
      return true
    } catch (e) {
      notify(e.message || '保存设置失败', 'error')
      return false
    } finally {
      saving.value = false
    }
  }

  async function toggleDone(task) {
    if (!task || !selectedAccountId.value) return
    togglingDoneId.value = task.id
    try {
      const targetDone = !task.is_done
      await apiFetch(`/api/accounts/${selectedAccountId.value}/special/${task.id}/done`, {
        method: 'PUT',
        body: JSON.stringify({ done: targetDone }),
      })
      notify(targetDone ? `已将「${task.name}」标记为已领完` : `已恢复「${task.name}」为未领完`, 'success')
      await loadSpecialData(selectedAccountId.value)
    } catch (e) {
      notify(e.message || '更新状态失败', 'error')
    } finally {
      togglingDoneId.value = ''
    }
  }

  async function runSpecialTask(task, actionObj) {
    if (!task || !actionObj || !selectedAccountId.value) return
    if (!canManualRun()) {
      notify('管理员已关闭用户手动运行权限', 'warning')
      return
    }
    if (store.scheduler.is_running) {
      notify('当前已有任务正在运行中，请先等待完成或停止后再启动', 'warning')
      return
    }
    if (task.ended) {
      const ok = await confirmModal({
        title: '限时活动已结束',
        message: `「${task.name}」已超过公告截止时间（${task.deadline}），游戏内可能已无法进入。确定仍要尝试运行吗？`,
        confirmText: '仍要运行',
      })
      if (!ok) return
    }

    runningAction.value = actionObj.action
    try {
      if (task.id === 'unknowable') {
        const saved = await saveUnknowableConfig(true)
        if (!saved) return
      }
      const res = await apiFetch('/api/run/start', {
        method: 'POST',
        body: JSON.stringify({
          account_id: selectedAccountId.value,
          task_id: actionObj.action,
        }),
      })
      notify(res.message || `已启动「${task.name}」`, 'success')
      await Promise.allSettled([refreshStatus(), loadSpecialData(selectedAccountId.value)])
    } catch (e) {
      notify(e.message || '启动专项任务失败', 'error')
    } finally {
      runningAction.value = ''
    }
  }

  async function stopCurrentRun() {
    const ok = await confirmModal({
      title: '停止当前任务',
      message: '确定要立即终止正在执行的云游戏任务并清理后台浏览器进程吗？',
      confirmText: '立即停止',
      danger: true,
    })
    if (!ok) return
    stoppingRun.value = true
    try {
      const res = await apiFetch('/api/run/stop', { method: 'POST' })
      notify(res.message || '已发送停止指令', 'warning')
      await Promise.allSettled([refreshStatus(), loadSpecialData(selectedAccountId.value)])
    } catch (e) {
      notify(e.message || '停止失败', 'error')
    } finally {
      stoppingRun.value = false
    }
  }

  function viewLog(logFile) {
    router.push({
      path: '/dashboard',
      query: logFile ? { log: logFile } : {},
    })
  }

  watch(
    () => store.accounts,
    (list) => {
      if (!selectedAccountId.value && list.length > 0) {
        selectedAccountId.value = list[0].id
        loadSpecialData(list[0].id)
      }
    }
  )

  watch(
    () => store.scheduler.is_running,
    (running, prev) => {
      if (prev === true && running === false && selectedAccountId.value) {
        loadSpecialData(selectedAccountId.value)
      }
    }
  )

  onMounted(async () => {
    if (store.accounts.length > 0) {
      selectedAccountId.value = store.primaryAccountId && store.accounts.some((a) => a.id === store.primaryAccountId)
        ? store.primaryAccountId
        : store.accounts[0].id
      await loadSpecialData(selectedAccountId.value)
    } else {
      await refreshStatus()
      if (store.accounts.length > 0) {
        selectedAccountId.value = store.accounts[0].id
        await loadSpecialData(selectedAccountId.value)
      } else {
        loading.value = false
      }
    }
  })

  return {
    store,
    loading,
    saving,
    togglingDoneId,
    runningAction,
    stoppingRun,
    showFinished,
    selectedAccountId,
    selectedTaskId,
    tasks,
    activeTasks,
    finishedTasks,
    selectedTask,
    choices,
    cfg,
    isCollectionMode,
    isCurrentAccountRunning,
    canManualRun,
    loadSpecialData,
    saveUnknowableConfig,
    toggleDone,
    runSpecialTask,
    stopCurrentRun,
    viewLog,
  }
}
