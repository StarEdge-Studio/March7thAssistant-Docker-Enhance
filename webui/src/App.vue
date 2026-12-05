<template>
  <M3EApp />
</template>

<script setup>
import { onMounted, onUnmounted } from 'vue'
import M3EApp from './M3EApp.vue'
import { refreshStatus, store } from './state.js'

let statusTimer = null
onMounted(() => {
  refreshStatus()
  statusTimer = setInterval(() => {
    if (store.token && store.role && store.role !== 'unauthorized') {
      refreshStatus()
    }
  }, 3000)
})

onUnmounted(() => {
  if (statusTimer) clearInterval(statusTimer)
})
</script>
