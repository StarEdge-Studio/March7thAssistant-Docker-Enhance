import { onUnmounted, reactive } from 'vue'
import { apiFetch, confirmModal, notify, refreshStatus } from './state.js'

export function useQrLogin(onSuccess) {
  const state = reactive({ status: 'idle', message: '', imageUrl: '', hasQr: false, alreadyLoggedIn: false })
  let active
  let disposed = false

  function clearImage() {
    if (state.imageUrl) URL.revokeObjectURL(state.imageUrl)
    state.imageUrl = ''
    state.hasQr = false
  }

  async function stopRemote(job) {
    if (!job.session) return
    try {
      await apiFetch(`${job.base}/stop?session=${job.session}`, { method: 'POST' })
    } catch (e) {
      notify(`扫码未能立即停止，将在超时后结束。${e.message}`, 'warning')
    }
    await refreshStatus()
  }

  async function stop() {
    const job = active
    active = null
    clearImage()
    if (!job) return
    clearTimeout(job.timer)
    await stopRemote(job)
  }

  async function poll(job) {
    if (active !== job) return
    try {
      const query = `?session=${job.session}`
      const result = await apiFetch(`${job.base}/status${query}`)
      if (active !== job) return
      if (result.has_qr && (!state.imageUrl || job.mtime !== result.qr_mtime)) {
        const image = await apiFetch(`${job.base}/image${query}`, {}, 'blob')
        if (active !== job) return
        clearImage()
        state.imageUrl = URL.createObjectURL(image)
        state.hasQr = true
        job.mtime = result.qr_mtime
      } else if (!result.has_qr) {
        clearImage()
      }
      job.failures = 0
      state.status = result.status === 'idle' ? 'failed' : result.status
      state.message = result.message
      state.alreadyLoggedIn = Boolean(result.already_logged_in)
      if (['success', 'failed'].includes(state.status)) {
        active = null
        refreshStatus()
        if (state.status === 'success') onSuccess(state)
        return
      }
    } catch (e) {
      if (active !== job) return
      if (++job.failures >= 3) {
        state.status = 'failed'
        state.message = `无法获取扫码状态，请重试。${e.message}`
        await stop()
        return
      }
    }
    if (active === job) job.timer = setTimeout(() => poll(job), 1500)
  }

  async function start(accountId, reset = false) {
    if (disposed || active || !accountId) return
    if (reset && !await confirmModal({
      title: '清除游戏登录状态',
      message: '将清除当前账号的浏览器数据，需要重新扫码才能运行。确定继续吗？',
      confirmText: '清除并重登',
      danger: true,
    })) return
    if (disposed || active) return
    const job = { base: `/api/accounts/${accountId}/qr_login`, failures: 0 }
    active = job
    clearImage()
    Object.assign(state, { status: 'starting', message: '正在启动浏览器…', alreadyLoggedIn: false })
    try {
      const result = await apiFetch(`${job.base}/start?reset_session=${reset}`, { method: 'POST' })
      job.session = result.session
      if (active !== job) return stopRemote(job)
      poll(job)
    } catch (e) {
      if (active !== job) return
      active = null
      state.status = 'failed'
      state.message = e.message
    }
  }

  onUnmounted(() => {
    disposed = true
    stop()
  })
  return { state, start, stop }
}

export function qrStatusStyle(status) {
  if (status === 'failed') {
    return { backgroundColor: 'var(--m3-error-container)', color: 'var(--m3-on-error-container)' }
  }
  if (status === 'scanned' || status === 'success') {
    return { backgroundColor: 'var(--m3-success-container)', color: 'var(--m3-on-success-container)' }
  }
  return { backgroundColor: 'var(--m3-primary-container)', color: 'var(--m3-on-primary-container)' }
}
