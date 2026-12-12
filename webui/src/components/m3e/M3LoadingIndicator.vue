<template>
  <span
    class="inline-flex items-center justify-center shrink-0 select-none"
    :class="containerClass"
    :style="containerStyle"
    role="status"
    :aria-label="label || '加载中'"
  >
    <svg
      class="m3-loading-svg"
      :class="svgSizeClass"
      viewBox="0 0 48 48"
      fill="currentColor"
      aria-hidden="true"
    >
      <path
        class="m3-loading-path"
        d="M 43.00 24.00 C 43.00 25.76 37.68 27.04 36.75 29.28 C 35.82 31.52 38.68 36.19 37.44 37.44 C 36.19 38.68 31.52 35.82 29.28 36.75 C 27.04 37.68 25.76 43.00 24.00 43.00 C 22.24 43.00 20.96 37.68 18.72 36.75 C 16.48 35.82 11.81 38.68 10.56 37.44 C 9.32 36.19 12.18 31.52 11.25 29.28 C 10.32 27.04 5.00 25.76 5.00 24.00 C 5.00 22.24 10.32 20.96 11.25 18.72 C 12.18 16.48 9.32 11.81 10.56 10.56 C 11.81 9.32 16.48 12.18 18.72 11.25 C 20.96 10.32 22.24 5.00 24.00 5.00 C 25.76 5.00 27.04 10.32 29.28 11.25 C 31.52 12.18 36.19 9.32 37.44 10.56 C 38.68 11.81 35.82 16.48 36.75 18.72 C 37.68 20.96 43.00 22.24 43.00 24.00 Z"
      />
    </svg>
  </span>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  size: {
    type: String,
    default: 'md', // 'xs' | 'sm' | 'md' | 'lg' | 'xl'
  },
  variant: {
    type: String,
    default: 'uncontained', // 'contained' | 'uncontained' | 'inherit'
  },
  label: {
    type: String,
    default: '',
  },
})

const containerClass = computed(() => {
  if (props.variant !== 'contained') return ''
  if (props.size === 'xs') return 'w-6 h-6 rounded-full'
  if (props.size === 'sm') return 'w-8 h-8 rounded-full'
  if (props.size === 'md') return 'w-11 h-11 rounded-[16px]'
  if (props.size === 'lg') return 'w-14 h-14 rounded-[20px] shadow-xs'
  return 'w-16 h-16 rounded-[24px] shadow-xs'
})

const containerStyle = computed(() => {
  if (props.variant === 'contained') {
    return {
      backgroundColor: 'var(--m3-primary-container)',
      color: 'var(--m3-on-primary-container)',
    }
  }
  if (props.variant === 'inherit') {
    return { color: 'currentColor' }
  }
  return { color: 'var(--m3-primary)' }
})

const svgSizeClass = computed(() => {
  if (props.variant === 'contained') {
    if (props.size === 'xs') return 'w-4 h-4'
    if (props.size === 'sm') return 'w-5 h-5'
    if (props.size === 'md') return 'w-7 h-7'
    if (props.size === 'lg') return 'w-8 h-8'
    return 'w-10 h-10'
  }
  if (props.size === 'xs') return 'w-4 h-4'
  if (props.size === 'sm') return 'w-5 h-5'
  if (props.size === 'md') return 'w-7 h-7'
  if (props.size === 'lg') return 'w-9 h-9'
  return 'w-11 h-11'
})
</script>
