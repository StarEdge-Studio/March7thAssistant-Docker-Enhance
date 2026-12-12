import { onMounted, onUnmounted } from 'vue'

// 上一轮结束后再计时，避免慢请求堆积。组件卸载时，未完成的回调也不能重启定时器。
export function usePolling(callback, interval) {
  let timer
  let stopped = false
  async function tick() {
    try {
      await callback()
    } finally {
      if (!stopped) timer = setTimeout(tick, interval)
    }
  }
  onMounted(() => { timer = setTimeout(tick, interval) })
  onUnmounted(() => {
    stopped = true
    clearTimeout(timer)
  })
}
