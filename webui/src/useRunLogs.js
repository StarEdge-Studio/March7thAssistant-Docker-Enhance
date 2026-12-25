import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { parseLogLine } from './logParser.js'
import { usePolling } from './polling.js'
import { apiFetch, fetchHistory as refreshHistory, notify, store } from './state.js'

const LOG_LIMIT = 256 * 1024
const utf8 = new TextEncoder()

export function useRunLogs(route, onAppend) {
  const historyList = computed(() => store.history)
  const selectedLogFile = ref('')
  const logEntries = shallowRef([])
  const logTruncated = ref(false)
  const showDebug = ref(false)
  let cursor
  let disposed = false
  let follow = !route.query.log

  async function pollLogChunk() {
    const current = cursor
    if (!current || current.busy || current.done) return
    current.busy = true
    try {
      const query = new URLSearchParams({ offset: current.offset, include_debug: showDebug.value })
      const data = await apiFetch(`/api/logs/${encodeURIComponent(current.file)}?${query}`)
      if (cursor !== current || disposed) return
      if (data.next_offset < current.offset) return selectLogFile(current.file, follow)
      current.offset = data.next_offset
      current.error = false
      const running = store.scheduler.current_log_file === current.file ||
        store.history.some(h => h.log_file === current.file && h.status === 'running')
      current.done = !running && data.next_offset >= data.total_size && data.total_size > 0
      if (data.truncated) {
        logTruncated.value = true
        logEntries.value = []
        current.bytes = 0
      }
      if (!data.content) return
      const entries = []
      // 后端只返回完整行。按可见内容的 UTF-8 字节数限制多次轮询累积的预览。
      const lines = data.content.split('\n')
      for (const [index, raw] of lines.entries()) {
        const entry = parseLogLine(raw.replace(/\r$/, ''), ++current.sequence)
        if (!entry) continue
        entry.bytes = utf8.encode(raw).length + (index < lines.length - 1 ? 1 : 0)
        current.bytes += entry.bytes
        entries.push(entry)
      }
      if (!entries.length) return
      const combined = logEntries.value.concat(entries)
      let first = 0
      while (current.bytes > LOG_LIMIT) {
        current.bytes -= combined[first++].bytes
        logTruncated.value = true
      }
      logEntries.value = first ? combined.slice(first) : combined
      onAppend()
    } catch (e) {
      if (current === cursor && !current.error && !disposed) notify(e.message, 'warning')
      current.error = true
    } finally {
      current.busy = false
    }
  }

  function selectLogFile(file, auto = false) {
    if (!file || disposed) return
    follow = auto
    selectedLogFile.value = file
    cursor = { file, offset: -1, sequence: 0, bytes: 0 }
    logEntries.value = []
    logTruncated.value = false
    return pollLogChunk()
  }

  watch(showDebug, () => selectLogFile(selectedLogFile.value, follow))

  async function fetchHistory() {
    await refreshHistory()
    if (!cursor) selectLogFile(store.scheduler.current_log_file || store.history[0]?.log_file, true)
  }

  async function downloadCurrentLog() {
    const file = selectedLogFile.value
    if (!file) return
    try {
      const blob = await apiFetch(`/api/logs/${encodeURIComponent(file)}/download`, {}, 'blob')
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = file
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } catch (e) {
      notify(e.message, 'error')
    }
  }

  watch(() => store.scheduler.latest_log_file, async file => {
    if (file && follow && file !== selectedLogFile.value) selectLogFile(file, true)
    await fetchHistory()
    if (!store.scheduler.current_log_file) pollLogChunk()
  })
  onMounted(() => {
    if (typeof route.query.log === 'string') selectLogFile(route.query.log)
    else if (store.scheduler.current_log_file) selectLogFile(store.scheduler.current_log_file, true)
    fetchHistory()
  })
  usePolling(async () => {
    if ((!store.historyLoaded || store.scheduler.is_running) || store.history.some(h => h.status === 'running')) await fetchHistory()
    await pollLogChunk()
  }, 2000)
  onUnmounted(() => { disposed = true })
  return { historyList, selectedLogFile, logEntries, logTruncated, showDebug, selectLogFile, fetchHistory, downloadCurrentLog }
}
