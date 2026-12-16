<template>
  <div class="space-y-5">
    <!-- M3E 顶部栏 -->
    <div
      class="rounded-[28px] p-5 sm:p-6 border flex flex-col sm:flex-row sm:items-center justify-between gap-4"
      style="background-color: var(--m3-surface-container-low); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
    >
      <div>
        <h2 class="text-lg sm:text-xl font-extrabold tracking-tight" style="color: var(--m3-on-surface);">
          账号配置
        </h2>
        <p class="mt-1 text-xs sm:text-sm" style="color: var(--m3-on-surface-variant);">
          <template v-if="store.authMode === 'oidc'">
            OIDC 模式下，管理员可为每个账号绑定对应的 SSO 用户名 (username)，该用户登录后即可管理对应账号。
          </template>
          <template v-else>
            Token 模式下，每个账号拥有独立的访问密钥 (Secret Key)，可用于单账号独立登录管理。
          </template>
        </p>
      </div>

      <div v-if="store.role === 'admin'" class="flex flex-wrap items-center gap-2.5 shrink-0">
        <button
          type="button"
          class="m3-btn m3-btn-tonal px-4 py-3 text-sm"
          @click="invites.open()"
        >
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" d="M13.19 8.688a4.5 4.5 0 0 1 1.242 7.244l-4.5 4.5a4.5 4.5 0 0 1-6.364-6.364l1.757-1.757m13.35-.622 1.757-1.757a4.5 4.5 0 0 0-6.364-6.364l-4.5 4.5a4.5 4.5 0 0 0 1.242 7.244" />
          </svg>
          <span>邀请链接</span>
        </button>

        <button
          type="button"
          class="m3-btn m3-btn-filled px-5 py-3 text-sm shadow-xs"
          @click="openCreateModal"
        >
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
          </svg>
          <span>新增游戏账号</span>
        </button>
      </div>
    </div>

    <!-- 空状态 -->
    <div
      v-if="store.accounts.length === 0"
      class="m3-card p-12 text-center space-y-3"
    >
      <div
        class="mx-auto w-14 h-14 rounded-[20px] flex items-center justify-center text-2xl font-black"
        style="background-color: var(--m3-primary-container); color: var(--m3-on-primary-container);"
      >
        7
      </div>
      <h3 class="text-base font-bold" style="color: var(--m3-on-surface);">暂无游戏账号</h3>
      <p class="text-xs sm:text-sm" style="color: var(--m3-on-surface-variant);">
        {{ store.role === 'admin' ? '点击右上角「新增游戏账号」添加您的第一个星穹铁道账号' : '当前尚未分配游戏账号' }}
      </p>
    </div>

    <!-- 账号卡片网格 -->
    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-5">
      <div
        v-for="(acc, index) in store.accounts"
        :key="acc.id"
        class="m3-card m3-card-interactive m3-stagger-item p-5 sm:p-6 flex flex-col justify-between gap-4"
        :style="{ '--stagger-index': index }"
      >
        <div class="space-y-4">
          <!-- 头部：序号、名称、启用开关 -->
          <div class="flex items-start justify-between gap-3">
            <div class="flex items-center gap-3 min-w-0">
              <span
                class="w-10 h-10 rounded-[14px] flex items-center justify-center text-xs font-mono font-extrabold shrink-0"
                style="background-color: var(--m3-secondary-container); color: var(--m3-on-secondary-container);"
              >
                #{{ index + 1 }}
              </span>
              <div class="min-w-0">
                <div class="flex items-center gap-1.5">
                  <h3 class="font-extrabold text-base truncate" style="color: var(--m3-on-surface);">
                    {{ acc.name }}
                  </h3>
                  <button
                    type="button"
                    class="m3-btn m3-btn-tonal w-7 h-7 text-xs"
                    title="修改账号名称或绑定用户"
                    @click="openEditModal(acc)"
                  >
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                      <path stroke-linecap="round" stroke-linejoin="round" d="m16.862 4.487 1.687-1.688a1.875 1.875 0 1 1 2.652 2.652L6.832 19.82a4.5 4.5 0 0 1-1.897 1.13l-2.685.8.8-2.685a4.5 4.5 0 0 1 1.13-1.897L16.863 4.487Zm0 0L19.5 7.125" />
                    </svg>
                  </button>
                </div>
                <p class="text-[11px] font-mono mt-0.5" style="color: var(--m3-on-surface-variant);">
                  ID: {{ acc.id }}
                </p>
              </div>
            </div>

            <!-- 排序与 M3Switch 启用开关 -->
            <div class="flex items-center gap-2 shrink-0">
              <template v-if="store.role === 'admin' && store.accounts.length > 1">
                <button
                  type="button"
                  :disabled="reordering || index === 0"
                  class="m3-btn m3-btn-tonal w-8 h-8 text-xs disabled:opacity-30"
                  title="上移顺序"
                  @click="moveAccount(index, -1)"
                >
                  <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M4.5 10.5 12 3m0 0 7.5 7.5M12 3v18" />
                  </svg>
                </button>
                <button
                  type="button"
                  :disabled="reordering || index === store.accounts.length - 1"
                  class="m3-btn m3-btn-tonal w-8 h-8 text-xs disabled:opacity-30"
                  title="下移顺序"
                  @click="moveAccount(index, 1)"
                >
                  <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M19.5 13.5 12 21m0 0-7.5-7.5M12 21V3" />
                  </svg>
                </button>
              </template>

              <M3Switch
                :model-value="acc.enabled"
                :disabled="pendingToggles.has(acc.id)"
                @update:model-value="toggleAccountEnabled(acc, $event)"
              />
            </div>
          </div>

          <!-- 状态胶囊徽章 -->
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <span
              class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-bold"
              :style="acc.is_logged_in
                ? { backgroundColor: 'var(--m3-success-container)', color: 'var(--m3-on-success-container)' }
                : { backgroundColor: 'var(--m3-tertiary-container)', color: 'var(--m3-on-tertiary-container)' }"
            >
              <span class="w-2 h-2 rounded-full bg-current"></span>
              {{ acc.is_logged_in ? '云崩铁已登录' : '待扫码登录' }}
            </span>

            <span
              v-if="acc.game_uid"
              class="inline-flex items-center gap-1 px-3 py-1 rounded-full font-mono font-bold"
              style="background-color: var(--m3-primary-container); color: var(--m3-on-primary-container);"
              title="当前绑定的星穹铁道游戏 UID"
            >
              UID: {{ acc.game_uid }}
            </span>

            <span
              v-if="acc.mihoyo_aid"
              class="inline-flex items-center gap-1 px-3 py-1 rounded-full font-mono font-medium"
              style="background-color: var(--m3-surface-container-highest); color: var(--m3-on-surface-variant);"
              title="当前绑定的米哈游通行证 ID (AID)"
            >
              通行证: {{ acc.mihoyo_aid }}
            </span>

            <span
              v-if="getAccountBindingWarning(acc)"
              class="inline-flex items-center gap-1 px-3 py-1 rounded-full font-bold"
              style="background-color: var(--m3-error-container); color: var(--m3-on-error-container);"
            >
              ⚠ {{ getAccountBindingWarning(acc) }}
            </span>

            <span
              class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-medium"
              style="background-color: var(--m3-surface-container-highest); color: var(--m3-on-surface-variant);"
            >
              上次运行: {{ acc.last_run_at || '从未运行' }}
              <template v-if="acc.last_run_status">
                ({{ statusLabel(acc.last_run_status) }})
              </template>
            </span>
          </div>

          <!-- 账号归属 / 密钥管理区 -->
          <div
            class="p-3.5 rounded-[20px] text-xs space-y-2.5"
            style="background-color: var(--m3-surface-container-high);"
          >
            <!-- OIDC 用户名绑定展示 -->
            <div v-if="store.authMode === 'oidc' || store.role === 'admin'" class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <span style="color: var(--m3-on-surface-variant);">OIDC 绑定用户 (username): </span>
                <span
                  class="font-mono font-bold"
                  :style="acc.username ? { color: 'var(--m3-primary)' } : { color: 'var(--m3-on-surface-variant)' }"
                >
                  {{ acc.username || '未绑定' }}
                </span>
              </div>
              <button
                v-if="store.role === 'admin'"
                type="button"
                class="m3-btn m3-btn-tonal px-3 py-1 text-xs shrink-0"
                @click="openEditModal(acc)"
              >
                设置用户
              </button>
            </div>

            <!-- Token 模式下管理员可复制/重置专属密钥 -->
            <div
              v-if="store.authMode === 'token' && store.role === 'admin'"
              class="flex items-center justify-between gap-2 pt-2 border-t"
              style="border-color: color-mix(in srgb, var(--m3-outline-variant) 45%, transparent);"
            >
              <div class="min-w-0 truncate">
                <span style="color: var(--m3-on-surface-variant);">专属登录密钥: </span>
                <span class="font-mono font-semibold" style="color: var(--m3-on-surface);">
                  {{ acc.secret_key ? `${acc.secret_key.slice(0, 6)}••••••${acc.secret_key.slice(-4)}` : '未生成' }}
                </span>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="m3-btn m3-btn-tonal px-3 py-1 text-xs"
                  @click="copySecretKey(acc.secret_key)"
                >
                  复制密钥
                </button>
                <button
                  type="button"
                  class="m3-btn m3-btn-tertiary px-3 py-1 text-xs"
                  @click="regenerateKey(acc)"
                >
                  重置
                </button>
              </div>
            </div>
          </div>
        </div>

        <!-- 底部 M3E 操作按钮组 -->
        <div
          class="pt-3 border-t flex flex-wrap items-center justify-between gap-2"
          style="border-color: color-mix(in srgb, var(--m3-outline-variant) 40%, transparent);"
        >
          <div class="flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="m3-btn m3-btn-filled px-4 py-2 text-xs"
              :disabled="store.scheduler.is_running || store.scheduler.qr_running"
              @click="qrLogin.open(acc)"
            >
              <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" d="M3.75 4.875c0-.621.504-1.125 1.125-1.125h4.5c.621 0 1.125.504 1.125 1.125v4.5c0 .621-.504 1.125-1.125 1.125h-4.5A1.125 1.125 0 0 1 3.75 9.375v-4.5ZM3.75 14.625c0-.621.504-1.125 1.125-1.125h4.5c.621 0 1.125.504 1.125 1.125v4.5c0 .621-.504 1.125-1.125 1.125h-4.5a1.125 1.125 0 0 1-1.125-1.125v-4.5ZM13.5 4.875c0-.621.504-1.125 1.125-1.125h4.5c.621 0 1.125.504 1.125 1.125v4.5c0 .621-.504 1.125-1.125 1.125h-4.5A1.125 1.125 0 0 1 13.5 9.375v-4.5Z" />
                <path stroke-linecap="round" stroke-linejoin="round" d="M6.75 6.75h.75v.75h-.75v-.75ZM6.75 16.5h.75v.75h-.75v-.75ZM16.5 6.75h.75v.75h-.75v-.75ZM13.5 13.5h.75v.75h-.75v-.75ZM13.5 19.5h.75v.75h-.75v-.75ZM19.5 13.5h.75v.75h-.75v-.75ZM19.5 19.5h.75v.75h-.75v-.75ZM16.5 16.5h.75v.75h-.75v-.75Z" />
              </svg>
              <span>扫码登录</span>
            </button>
            <button
              type="button"
              class="m3-btn m3-btn-tonal px-4 py-2 text-xs"
              @click="goToAccountConfig(acc.id)"
            >
              <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" d="M10.5 6h9.75M10.5 6a1.5 1.5 0 1 1-3 0m3 0a1.5 1.5 0 1 0-3 0M3.75 6H7.5m3 12h9.75m-9.75 0a1.5 1.5 0 0 1-3 0m3 0a1.5 1.5 0 0 0-3 0m-3.75 0H7.5m9-6h3.75m-3.75 0a1.5 1.5 0 0 1-3 0m3 0a1.5 1.5 0 0 0-3 0m-9.75 0h9.75" />
              </svg>
              <span>独立配置</span>
            </button>
            <button
              v-if="canManualRun()"
              type="button"
              :disabled="store.scheduler.is_running || store.scheduler.qr_running"
              class="m3-btn m3-btn-tertiary px-4 py-2 text-xs disabled:opacity-40"
              @click="runSingleAccount(acc)"
            >
              <svg class="w-3.5 h-3.5 shrink-0" fill="currentColor" viewBox="0 0 20 20">
                <path d="M6.3 2.84A1.5 1.5 0 0 0 4 4.11v11.78a1.5 1.5 0 0 0 2.3 1.27l9.344-5.891a1.5 1.5 0 0 0 0-2.538L6.3 2.841Z" />
              </svg>
              <span>单独运行</span>
            </button>
          </div>

          <button
            v-if="store.role === 'admin'"
            type="button"
            class="m3-btn m3-btn-error px-3.5 py-2 text-xs"
            @click="deleteAccount(acc)"
          >
            删除
          </button>
        </div>
      </div>
    </div>

    <!-- 新增 / 编辑账号弹窗 (M3E 28px Dialog) -->
    <Transition name="m3-dialog">
      <div
        v-if="accountModal.visible"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs"
        @click.self="accountModal.visible = false"
      >
        <form
          class="m3-dialog-panel max-w-md w-full p-7 rounded-[28px] shadow-2xl border space-y-5"
          style="background-color: var(--m3-surface-container-high); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
          @submit.prevent="submitAccountModal"
        >
          <h3 class="text-lg font-extrabold tracking-tight" style="color: var(--m3-on-surface);">
            {{ accountModal.isEdit ? '编辑账号信息' : '新增星穹铁道账号' }}
          </h3>

          <div class="space-y-1.5">
            <label class="block text-xs font-bold px-1" style="color: var(--m3-on-surface-variant);">
              账号显示名称
            </label>
            <input
              v-model="accountModal.name"
              type="text"
              required
              placeholder="例如：开拓者大号 / 小号"
              class="m3-input w-full"
            />
          </div>

          <div v-if="store.role === 'admin' && !(!accountModal.isEdit && accountModal.generateInvite)" class="space-y-1.5">
            <label class="block text-xs font-bold px-1" style="color: var(--m3-on-surface-variant);">
              绑定 OIDC 用户名 (username，可选)
            </label>
            <input
              v-model="accountModal.username"
              type="text"
              placeholder="填写 SSO 登录的 username，留空则仅管理员可见"
              class="m3-input w-full font-mono"
            />
            <p class="text-[11px] px-1" style="color: var(--m3-on-surface-variant);">
              当启用 OIDC 登录时，拥有该 username 的用户登录后将自动获得此账号的管理与配置权限。
            </p>
          </div>

          <!-- 生成邀请链接开关 (仅新增) -->
          <div
            v-if="store.role === 'admin' && !accountModal.isEdit"
            class="flex items-center justify-between gap-3 p-3.5 rounded-[20px]"
            style="background-color: var(--m3-surface-container-highest);"
          >
            <div class="min-w-0">
              <p class="text-sm font-bold" style="color: var(--m3-on-surface);">生成邀请链接</p>
              <p class="text-[11px] mt-0.5" style="color: var(--m3-on-surface-variant);">
                生成有效期 7 天的邀请链接，由用户自行登录绑定并扫码登录游戏账号。
              </p>
            </div>
            <M3Switch v-model="accountModal.generateInvite" />
          </div>

          <div class="pt-2 flex justify-end gap-2.5">
            <button
              type="button"
              class="m3-btn m3-btn-tonal px-5 py-2.5 text-xs"
              @click="accountModal.visible = false"
            >
              取消
            </button>
            <button
              type="submit"
              :disabled="accountModal.saving"
              class="m3-btn m3-btn-filled px-6 py-2.5 text-xs disabled:opacity-55"
            >
              {{ accountModal.saving ? '保存中...' : (!accountModal.isEdit && accountModal.generateInvite ? '保存并复制' : '保存') }}
            </button>
          </div>
        </form>
      </div>
    </Transition>

    <InviteManagerDialog v-if="store.role === 'admin'" ref="invites" />
    <QrLoginDialog ref="qrLogin" />
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import InviteManagerDialog from '../../components/m3e/InviteManagerDialog.vue'
import QrLoginDialog from '../../components/m3e/QrLoginDialog.vue'
import M3Switch from '../../components/m3e/M3Switch.vue'
import { apiFetch, buildInviteUrl, canManualRun, confirmModal, copyText, notify, refreshStatus, store } from '../../state.js'

const router = useRouter()

const accountModal = reactive({
  visible: false,
  isEdit: false,
  accountId: '',
  name: '',
  username: '',
  generateInvite: false,
  saving: false,
})

const invites = ref(null)
const qrLogin = ref(null)
const reordering = ref(false)
const pendingToggles = reactive(new Set())

function statusLabel(st) {
  const map = {
    success: '成功',
    error: '失败',
    running: '运行中',
    stopped: '已停止',
  }
  return map[st] || st
}

function getAccountBindingWarning(acc) {
  if (!acc) return ''
  const aid = (acc.mihoyo_aid || '').trim()
  const uid = (acc.game_uid || '').trim()
  const name = (acc.name || '').trim()
  const mCardUid = name.match(/\b(\d{9})\b/)
  if (mCardUid && uid && mCardUid[1] !== uid) {
    return `卡片名称 UID 与实际登录 UID (${uid}) 不一致`
  }
  for (const other of store.accounts || []) {
    if (other.id === acc.id) continue
    if (aid && (other.mihoyo_aid || '').trim() === aid) {
      return `与「${other.name}」绑定了同一通行证`
    }
    if (uid && (other.game_uid || '').trim() === uid) {
      return `与「${other.name}」绑定了同一游戏 UID`
    }
  }
  return ''
}

function openCreateModal() {
  accountModal.isEdit = false
  accountModal.accountId = ''
  accountModal.name = ''
  accountModal.username = ''
  accountModal.generateInvite = false
  accountModal.visible = true
}

function openEditModal(acc) {
  accountModal.isEdit = true
  accountModal.accountId = acc.id
  accountModal.name = acc.name || ''
  accountModal.username = acc.username || ''
  accountModal.generateInvite = false
  accountModal.visible = true
}

async function submitAccountModal() {
  if (accountModal.saving || !accountModal.name.trim()) return
  accountModal.saving = true
  try {
    if (accountModal.isEdit) {
      await apiFetch(`/api/accounts/${accountModal.accountId}`, {
        method: 'PUT',
        body: JSON.stringify({
          name: accountModal.name.trim(),
          username: accountModal.username.trim(),
        }),
      })
      notify('账号信息已更新', 'success')
    } else {
      const withInvite = accountModal.generateInvite
      const res = await apiFetch('/api/accounts', {
        method: 'POST',
        body: JSON.stringify({
          name: accountModal.name.trim(),
          username: withInvite ? '' : accountModal.username.trim(),
          generate_invite: withInvite,
        }),
      })
      if (withInvite && res?.invite?.code) {
        const ok = await copyText(buildInviteUrl(res.invite.code))
        notify(
          ok ? '账号已创建，邀请链接（7 天有效）已复制到剪贴板' : '账号已创建，但复制失败，请在「邀请链接」中手动复制',
          ok ? 'success' : 'warning',
        )
      } else {
        notify('新账号已创建并生成独立配置', 'success')
      }
    }
    accountModal.visible = false
    await refreshStatus()
  } catch (e) {
    notify(e.message || '保存账号失败', 'error')
  } finally {
    accountModal.saving = false
  }
}

async function toggleAccountEnabled(acc, enabled) {
  if (pendingToggles.has(acc.id)) return
  pendingToggles.add(acc.id)
  try {
    await apiFetch(`/api/accounts/${acc.id}`, {
      method: 'PUT',
      body: JSON.stringify({ enabled }),
    })
    acc.enabled = enabled
    notify(`${acc.name} 已${enabled ? '启用' : '停用'}`, 'info')
    await refreshStatus()
  } catch (e) {
    notify(e.message || '更新状态失败', 'error')
  } finally {
    pendingToggles.delete(acc.id)
  }
}

async function moveAccount(index, delta) {
  if (reordering.value) return
  const list = [...store.accounts]
  const targetIdx = index + delta
  if (targetIdx < 0 || targetIdx >= list.length) return
  const temp = list[index]
  list[index] = list[targetIdx]
  list[targetIdx] = temp
  const ids = list.map((a) => a.id)
  reordering.value = true
  try {
    await apiFetch('/api/accounts/reorder', {
      method: 'PUT',
      body: JSON.stringify({ account_ids: ids }),
    })
    await refreshStatus()
  } catch (e) {
    notify(e.message || '调整排序失败', 'error')
  } finally {
    reordering.value = false
  }
}

async function copySecretKey(key) {
  if (!key) return
  if (await copyText(key)) {
    notify('专属访问密钥已复制到剪贴板', 'success')
  } else {
    notify('复制失败，请检查浏览器剪贴板权限', 'warning')
  }
}

async function regenerateKey(acc) {
  const ok = await confirmModal({
    title: '重置专属访问密钥',
    message: `确定要重新生成账号「${acc.name}」的访问密钥吗？旧密钥将立即失效。`,
    confirmText: '确认重置',
    danger: true,
  })
  if (!ok) return
  try {
    const res = await apiFetch(`/api/accounts/${acc.id}/regenerate_key`, { method: 'POST' })
    notify('已生成新的专属访问密钥', 'success')
    await refreshStatus()
    if (res.secret_key) {
      await copySecretKey(res.secret_key)
    }
  } catch (e) {
    notify(e.message || '重置密钥失败', 'error')
  }
}

async function deleteAccount(acc) {
  const ok = await confirmModal({
    title: '删除游戏账号',
    message: `确定要永久删除账号「${acc.name}」及其独立配置文件和浏览器登录数据吗？此操作不可恢复。`,
    confirmText: '永久删除',
    danger: true,
  })
  if (!ok) return
  try {
    await apiFetch(`/api/accounts/${acc.id}`, { method: 'DELETE' })
    notify(`账号「${acc.name}」已删除`, 'info')
    await refreshStatus()
  } catch (e) {
    notify(e.message || '删除失败', 'error')
  }
}

function goToAccountConfig(accountId) {
  router.push({ name: 'tasks', query: { account_id: accountId } })
}

async function runSingleAccount(acc) {
  try {
    const res = await apiFetch('/api/run/start', {
      method: 'POST',
      body: JSON.stringify({ account_id: acc.id }),
    })
    notify(res.message || `开始执行账号：${acc.name}`, 'success')
    await refreshStatus()
    router.push({ name: 'dashboard' })
  } catch (e) {
    notify(e.message || '启动失败', 'error')
  }
}

</script>
