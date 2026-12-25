<template>
  <M3EApp />
</template>

<script setup>
import M3EApp from './M3EApp.vue'
import { usePolling } from './polling.js'
import { refreshStatus } from './state.js'

usePolling(refreshStatus, 3000)
</script>
