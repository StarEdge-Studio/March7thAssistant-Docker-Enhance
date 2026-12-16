import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute } from 'vue-router'
import { apiFetch, confirmModal, notify, store } from './state.js'

export function useTaskEditor(cfg, normalizeBorrowFriends) {
  const route = useRoute()
  const selectedAccountId = ref('')
  const editMode = ref('simple')
  const rawYaml = ref('')
  const loading = ref(false)
  const saving = ref(false)
  const loadError = ref('')
  const parseError = ref('')
  const revision = ref('')
  const savedSimple = ref('')
  const savedRaw = ref('')
  const dirty = computed(() => Boolean(revision.value) && (
    editMode.value === 'advanced' ? rawYaml.value !== savedRaw.value : JSON.stringify(cfg.value) !== savedSimple.value
  ))
  let request = 0

  function apply(data) {
    parseError.value = data.parse_error || ''
    cfg.value = data.config || {}
    if (parseError.value) editMode.value = 'advanced'
    else normalizeBorrowFriends()
    savedSimple.value = JSON.stringify(cfg.value)
    savedRaw.value = rawYaml.value = data.raw_yaml
    revision.value = data.revision
  }

  async function loadAccountConfig() {
    const id = selectedAccountId.value
    const current = ++request
    if (parseError.value) editMode.value = 'simple'
    parseError.value = ''
    revision.value = ''
    loadError.value = ''
    loading.value = Boolean(id)
    cfg.value = {}
    rawYaml.value = ''
    if (!id) return
    try {
      const data = await apiFetch(`/api/accounts/${id}/config?editor=true`)
      if (current === request) apply(data)
    } catch (e) {
      if (current === request) loadError.value = e.message
    } finally {
      if (current === request) loading.value = false
    }
  }

  async function submit(reset) {
    if (saving.value || !revision.value) return
    const current = request
    const advanced = editMode.value === 'advanced'
    const path = reset ? '/reset?revision=' + revision.value : advanced ? '/raw' : ''
    const payload = advanced ? { raw_yaml: rawYaml.value } : { config: cfg.value }
    saving.value = true
    try {
      const data = await apiFetch(`/api/accounts/${selectedAccountId.value}/config${path}`, {
        method: reset ? 'POST' : 'PUT',
        body: reset ? undefined : JSON.stringify({ ...payload, revision: revision.value }),
      })
      if (current !== request) return
      apply(data)
      notify(reset ? '已恢复默认配置' : '配置已保存', 'success')
    } catch (e) {
      if (current !== request) return
      if (e.status === 409) {
        const reload = await confirmModal({
          title: '配置已有更新',
          message: '重新加载会丢弃本页未保存的编辑。可先取消并复制需要保留的内容。',
          confirmText: '重新加载', danger: true,
        })
        if (reload && current === request) await loadAccountConfig()
      } else notify(e.message, 'error')
    } finally {
      saving.value = false
    }
  }

  async function handleResetConfig() {
    const current = request
    const ok = await confirmModal({
      title: '恢复默认配置', message: '确定重置此账号的任务配置吗？已保存的设置和本页的修改都会被覆盖。',
      confirmText: '确认重置', danger: true,
    })
    if (ok && current === request) await submit(true)
  }

  async function canLeave() {
    if (!store.token || store.role === 'unauthorized') return true
    if (saving.value) return false
    if (!dirty.value) return true
    return confirmModal({
      title: '有未保存的配置', message: '继续会丢弃本页修改。需要保留时，请取消并先保存配置。',
      confirmText: '丢弃修改', danger: true,
    })
  }

  async function switchMode(mode) {
    if (parseError.value || mode === editMode.value || !await canLeave()) return
    if (dirty.value) {
      cfg.value = JSON.parse(savedSimple.value)
      rawYaml.value = savedRaw.value
    }
    editMode.value = mode
  }

  async function changeAccount(event) {
    const select = event.target
    const id = select.value
    select.value = selectedAccountId.value
    if (await canLeave() && store.accounts.some(a => a.id === id)) selectedAccountId.value = id
  }

  watch(selectedAccountId, loadAccountConfig, { flush: 'sync' })
  watch(() => store.accounts, (list) => {
    if (list.some(a => a.id === selectedAccountId.value)) return
    selectedAccountId.value = list.find(a => a.id === route.query.account_id)?.id || list[0]?.id || ''
  }, { immediate: true })

  function beforeUnload(event) {
    if (!dirty.value) return
    event.preventDefault()
    event.returnValue = ''
  }
  onBeforeRouteLeave(canLeave)
  onMounted(() => window.addEventListener('beforeunload', beforeUnload))
  onUnmounted(() => {
    request++
    window.removeEventListener('beforeunload', beforeUnload)
  })
  return {
    selectedAccountId, editMode, loading, saving, loadError, parseError, rawYaml, dirty,
    changeAccount, switchMode, loadAccountConfig, handleResetConfig, handleSaveConfig: () => submit(false),
  }
}
