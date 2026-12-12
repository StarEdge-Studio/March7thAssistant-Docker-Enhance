<template>
    <!-- 扫码登录向导弹窗 (M3E 32px Dialog) -->
    <Transition name="m3-dialog">
      <div
        v-if="qrModal.visible"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      >
        <div
          class="m3-dialog-panel max-w-md w-full p-7 rounded-[32px] shadow-2xl border text-center space-y-4"
          style="background-color: var(--m3-surface-container-high); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
        >
          <div class="flex items-center justify-between">
            <h3 class="text-base font-extrabold tracking-tight" style="color: var(--m3-on-surface);">
              云·星穹铁道扫码登录 · {{ qrModal.accountName }}
            </h3>
            <button
              type="button"
              class="m3-btn m3-btn-tonal w-8 h-8 text-xs"
              @click="closeQrModal"
            >
              <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" d="M6 18 18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          <div
            class="p-3.5 rounded-[18px] text-xs font-bold transition-colors duration-300"
            :style="qrStatusStyle(qrModal.status)"
          >
            {{ qrModal.message }}
          </div>

          <div
            class="mx-auto w-56 h-56 rounded-[24px] border flex items-center justify-center overflow-hidden"
            style="background-color: var(--m3-surface-container-lowest); border-color: var(--m3-outline-variant);"
          >
            <!-- 扫码成功或登录成功：隐藏二维码并显示绿色对号与提示 -->
            <div
              v-if="qrModal.status === 'scanned' || qrModal.status === 'success'"
              class="flex flex-col items-center gap-3 px-4 text-center animate-fade-in"
              style="color: var(--m3-success);"
            >
              <div
                class="w-16 h-16 rounded-[22px] flex items-center justify-center shadow-xs"
                style="background-color: var(--m3-success-container); color: var(--m3-on-success-container);"
              >
                <svg class="w-9 h-9" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" d="m4.5 12.75 6 6 9-13.5" />
                </svg>
              </div>
              <div class="space-y-0.5">
                <span class="text-sm font-extrabold block" style="color: var(--m3-on-surface);">
                  {{
                    qrModal.status === 'scanned'
                      ? '扫码成功'
                      : qrModal.alreadyLoggedIn
                        ? '当前已登录'
                        : '登录成功'
                  }}
                </span>
                <span class="text-xs" style="color: var(--m3-on-surface-variant);">
                  {{
                    qrModal.status === 'scanned'
                      ? '请在手机端点击「确认登录」'
                      : qrModal.alreadyLoggedIn
                        ? '如需更换账号，请清除旧会话后重扫'
                        : qrModal.autoCloseSeconds > 0
                          ? `登录凭证已保存，${qrModal.autoCloseSeconds} 秒后自动关闭...`
                          : '登录凭证已保存'
                  }}
                </span>
              </div>
            </div>

            <div v-else-if="qrModal.status === 'failed'" class="flex flex-col items-center gap-2 px-4" style="color: var(--m3-error);">
              <svg class="w-10 h-10" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 9v3.75m9-.75a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9 3.75h.008v.008H12v-.008Z" />
              </svg>
              <span class="text-xs">加载失败，可点击下方重试</span>
            </div>

            <img
              v-else-if="qrModal.hasQr && qrModal.imageUrl"
              :src="qrModal.imageUrl"
              alt="登录二维码"
              class="w-full h-full object-contain p-2 bg-white"
            />

            <div v-else class="flex flex-col items-center gap-3" style="color: var(--m3-on-surface-variant);">
              <M3LoadingIndicator size="lg" variant="contained" label="正在准备二维码" />
              <span class="text-xs font-medium">正在准备二维码...</span>
            </div>
          </div>

          <p class="text-[11px]" style="color: var(--m3-on-surface-variant);">
            {{
              qrModal.status === 'scanned'
                ? '已成功识别二维码，请在手机米游社上点击「确认登录」。'
                : qrModal.status === 'success' && qrModal.alreadyLoggedIn
                  ? '检测到旧浏览器会话仍处于登录状态，请点击下方「清除并重新登录」获取新二维码。'
                  : qrModal.status === 'success'
                    ? '新登录凭证已保存，弹窗即将自动关闭。'
                    : '请打开手机「米游社 App」扫描上方二维码，并在手机上点击确认。'
            }}
          </p>

          <div class="pt-2 flex flex-wrap justify-center gap-3">
            <button
              v-if="qrModal.status === 'failed'"
              type="button"
              class="m3-btn m3-btn-filled px-5 py-2.5 text-xs"
              @click="startQrSession(qrModal.accountId)"
            >
              重新获取二维码
            </button>
            <button
              v-if="qrModal.status === 'success'"
              type="button"
              class="m3-btn px-5 py-2.5 text-xs"
              :class="qrModal.alreadyLoggedIn ? 'm3-btn-filled' : 'm3-btn-tertiary'"
              @click="startQrSession(qrModal.accountId, true)"
            >
              {{ qrModal.alreadyLoggedIn ? '清除并重新登录' : '切换账号重扫' }}
            </button>
            <button
              type="button"
              class="m3-btn m3-btn-tonal px-5 py-2.5 text-xs"
              @click="closeQrModal"
            >
              {{
                qrModal.status === 'success'
                  ? qrModal.autoCloseSeconds > 0
                    ? `立即关闭 (${qrModal.autoCloseSeconds}s)`
                    : '完成并关闭'
                  : '取消并关闭浏览器'
              }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
</template>

<script setup>
import { onUnmounted } from 'vue'
import M3LoadingIndicator from './M3LoadingIndicator.vue'
import { notify } from '../../state.js'
import { useQrLogin, qrStatusStyle } from '../../useQrLogin.js'

const { state: qrModal, start: startQr, stop: stopQr } = useQrLogin((state) => {
  if (!state.alreadyLoggedIn) {
    notify('扫码登录成功，凭证已保存', 'success')
    startQrAutoCloseTimer()
  }
})
Object.assign(qrModal, { visible: false, accountId: '', accountName: '', autoCloseSeconds: 0 })

let qrAutoCloseTimer = null

function stopQrAutoCloseTimer() {
  if (qrAutoCloseTimer) {
    clearInterval(qrAutoCloseTimer)
    qrAutoCloseTimer = null
  }
  qrModal.autoCloseSeconds = 0
}

function startQrAutoCloseTimer(seconds = 2) {
  stopQrAutoCloseTimer()
  qrModal.autoCloseSeconds = seconds
  qrAutoCloseTimer = setInterval(() => {
    qrModal.autoCloseSeconds -= 1
    if (qrModal.autoCloseSeconds <= 0) {
      stopQrAutoCloseTimer()
      closeQrModal()
    }
  }, 1000)
}

async function openQrModal(acc) {
  qrModal.visible = true
  qrModal.accountId = acc.id
  qrModal.accountName = acc.name
  await startQrSession(acc.id)
}

async function startQrSession(accountId, resetSession = false) {
  stopQrAutoCloseTimer()
  await startQr(accountId, resetSession)
}

function closeQrModal() {
  stopQrAutoCloseTimer()
  qrModal.visible = false
  stopQr()
}

onUnmounted(stopQrAutoCloseTimer)
defineExpose({ open: openQrModal })
</script>
