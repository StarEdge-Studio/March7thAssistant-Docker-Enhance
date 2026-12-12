<template>
  <div class="space-y-5">
    <!-- 顶部悬浮工具栏 -->
    <div
      class="sticky top-16 md:top-2 z-20 rounded-[28px] p-4 sm:p-5 border backdrop-blur-md shadow-sm flex flex-col lg:flex-row lg:items-center justify-between gap-3.5 transition-all"
      style="background-color: color-mix(in srgb, var(--m3-surface-container-low) 92%, transparent); border-color: color-mix(in srgb, var(--m3-outline-variant) 55%, transparent);"
    >
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-lg sm:text-xl font-extrabold tracking-tight" style="color: var(--m3-on-surface);">
            专项任务
          </h2>
          <span
            class="px-2.5 py-0.5 rounded-full text-[10px] font-bold"
            style="background-color: var(--m3-primary-container); color: var(--m3-on-primary-container);"
          >
            限时与一次性玩法
          </span>
        </div>
        <p class="text-xs mt-0.5" style="color: var(--m3-on-surface-variant);">
          限时活动和领完即止的玩法不加入完整运行，可在此按账号单独配置并立即触发执行。
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <select
          v-model="selectedAccountId"
          :disabled="saving || !!runningAction || !!togglingDoneId"
          class="m3-input !rounded-full !px-4 !py-2 font-bold text-xs sm:text-sm"
          @change="loadSpecialData(selectedAccountId)"
        >
          <option v-for="acc in store.accounts" :key="acc.id" :value="acc.id">
            {{ acc.name }}
          </option>
        </select>

        <button
          v-if="store.scheduler.is_running && isCurrentAccountRunning"
          type="button"
          :disabled="stoppingRun"
          class="m3-btn m3-btn-error px-4 py-2 text-xs"
          @click="stopCurrentRun"
        >
          <svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 20 20">
            <rect x="4.5" y="4.5" width="11" height="11" rx="2" />
          </svg>
          <span>{{ stoppingRun ? '正在停止...' : '停止当前任务' }}</span>
        </button>

        <button
          v-if="store.scheduler.current_log_file"
          type="button"
          class="m3-btn m3-btn-tonal px-4 py-2 text-xs"
          @click="viewLog(store.scheduler.current_log_file)"
        >
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 0 0-3.375-3.375h-1.5A1.125 1.125 0 0 1 13.5 7.125v-1.5a3.375 3.375 0 0 0-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 0 0-9-9Z" />
          </svg>
          <span>查看运行日志</span>
        </button>
      </div>
    </div>

    <!-- 运行中全局提示条 -->
    <div
      v-if="store.scheduler.is_running"
      class="rounded-[22px] px-4 py-3 border flex flex-wrap items-center justify-between gap-3"
      style="background-color: var(--m3-tertiary-container); border-color: color-mix(in srgb, var(--m3-tertiary) 35%, transparent); color: var(--m3-on-tertiary-container);"
    >
      <div class="flex items-center gap-2.5 text-xs font-semibold">
        <M3LoadingIndicator size="sm" variant="inherit" label="正在执行专项任务" />
        <span>
          正在执行：{{ store.scheduler.current_account_name }} · {{ store.scheduler.current_task_name || '运行任务' }}，排队中的新任务需等待当前任务结束。
        </span>
      </div>
      <button
        v-if="store.scheduler.current_log_file"
        type="button"
        class="m3-btn px-3 py-1 text-[11px] font-bold bg-white/75 text-slate-900"
        @click="viewLog(store.scheduler.current_log_file)"
      >
        前往日志终端
      </button>
    </div>

    <!-- 无账号状态 -->
    <div
      v-if="store.accounts.length === 0"
      class="m3-card p-10 text-center text-xs"
      style="color: var(--m3-on-surface-variant);"
    >
      请先在「账号配置」页面创建一个游戏账号后再查看和运行专项任务。
    </div>

    <!-- 加载中 -->
    <div
      v-else-if="loading"
      class="m3-card p-14 flex flex-col items-center justify-center gap-3.5"
    >
      <M3LoadingIndicator size="lg" variant="contained" label="正在加载专项任务配置" />
      <span class="text-xs font-medium" style="color: var(--m3-on-surface-variant);">正在加载专项任务配置...</span>
    </div>

    <!-- 主分栏布局：左侧任务分组列表 + 右侧详情与配置面板 -->
    <div v-else class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <!-- 左侧：任务清单 -->
      <div class="lg:col-span-4 space-y-3">
        <div
          class="rounded-[26px] border p-3 space-y-2"
          style="background-color: var(--m3-surface-container-low); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
        >
          <div class="px-2 pt-1 pb-0.5 flex items-center justify-between">
            <span class="text-xs font-extrabold tracking-wide" style="color: var(--m3-on-surface);">
              可进行专项任务 ({{ activeTasks.length }})
            </span>
          </div>

          <div
            v-if="activeTasks.length === 0"
            class="rounded-[18px] p-4 text-center text-xs"
            style="background-color: var(--m3-surface-container); color: var(--m3-on-surface-variant);"
          >
            当前暂无待领取的专项任务，可在下方展开已领完/已结束项目。
          </div>

          <button
            v-for="t in activeTasks"
            :key="t.id"
            type="button"
            class="w-full text-left p-3.5 rounded-[20px] transition-all duration-200 flex items-start justify-between gap-2.5 border"
            :style="selectedTask?.id === t.id
              ? { backgroundColor: 'var(--m3-secondary-container)', color: 'var(--m3-on-secondary-container)', borderColor: 'color-mix(in srgb, var(--m3-primary) 35%, transparent)' }
              : { backgroundColor: 'var(--m3-surface-container-lowest)', color: 'var(--m3-on-surface)', borderColor: 'color-mix(in srgb, var(--m3-outline-variant) 45%, transparent)' }"
            @click="selectedTaskId = t.id"
          >
            <div class="min-w-0 space-y-1">
              <div class="font-bold text-sm truncate">{{ t.name }}</div>
              <div class="text-[11px] opacity-80 truncate">
                <template v-if="t.deadline">
                  {{ t.days_left > 0 ? `还剩 ${t.days_left} 天` : '今天结束' }} · 截止 {{ t.deadline }}
                </template>
                <template v-else-if="t.last_run">
                  上次：{{ t.last_run.start_time }}
                </template>
                <template v-else>
                  常驻玩法 · 还未运行过
                </template>
              </div>
            </div>
            <span
              class="px-2.5 py-0.5 rounded-full text-[10px] font-bold shrink-0"
              :style="badgeStyle(taskStateMeta(t, selectedAccountId).tone)"
            >
              {{ taskStateMeta(t, selectedAccountId).text }}
            </span>
          </button>

          <!-- 已领完 · 已结束折叠分组 -->
          <div v-if="finishedTasks.length > 0" class="pt-1 border-t" style="border-color: color-mix(in srgb, var(--m3-outline-variant) 40%, transparent);">
            <button
              type="button"
              class="w-full px-2 py-2 flex items-center justify-between text-xs font-bold"
              style="color: var(--m3-on-surface-variant);"
              @click="showFinished = !showFinished"
            >
              <span>已领完 · 已结束 ({{ finishedTasks.length }})</span>
              <svg
                class="w-4 h-4 transition-transform duration-200"
                :class="showFinished ? 'rotate-180' : ''"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                viewBox="0 0 24 24"
              >
                <path stroke-linecap="round" stroke-linejoin="round" d="m19.5 8.25-7.5 7.5-7.5-7.5" />
              </svg>
            </button>

            <div v-if="showFinished" class="space-y-1.5 pt-1">
              <button
                v-for="t in finishedTasks"
                :key="t.id"
                type="button"
                class="w-full text-left p-3 rounded-[18px] transition-all duration-200 flex items-start justify-between gap-2 border opacity-85 hover:opacity-100"
                :style="selectedTask?.id === t.id
                  ? { backgroundColor: 'var(--m3-secondary-container)', color: 'var(--m3-on-secondary-container)', borderColor: 'color-mix(in srgb, var(--m3-primary) 35%, transparent)' }
                  : { backgroundColor: 'var(--m3-surface-container)', color: 'var(--m3-on-surface)', borderColor: 'transparent' }"
                @click="selectedTaskId = t.id"
              >
                <div class="min-w-0 space-y-0.5">
                  <div class="font-bold text-xs truncate">{{ t.name }}</div>
                  <div class="text-[11px] opacity-75">
                    <template v-if="t.is_done">已领完 · {{ formatDoneDate(t.done_at) }}</template>
                    <template v-else>已于 {{ t.deadline }} 结束</template>
                  </div>
                </div>
                <span
                  class="px-2 py-0.5 rounded-full text-[10px] font-bold shrink-0"
                  :style="badgeStyle(taskStateMeta(t, selectedAccountId).tone)"
                >
                  {{ taskStateMeta(t, selectedAccountId).text }}
                </span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- 右侧：选中任务详情、运行检查、配置与操作 -->
      <div v-if="selectedTask" class="lg:col-span-8 space-y-4">
        <!-- 任务头卡片 -->
        <div
          class="rounded-[28px] border p-5 sm:p-6 space-y-4"
          style="background-color: var(--m3-surface-container-low); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
        >
          <div class="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div class="space-y-1.5 min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <h3 class="text-lg sm:text-xl font-extrabold" style="color: var(--m3-on-surface);">
                  {{ selectedTask.name }}
                </h3>
                <span
                  class="px-2.5 py-0.5 rounded-full text-[11px] font-bold"
                  :style="badgeStyle(taskStateMeta(selectedTask, selectedAccountId).tone)"
                >
                  {{ taskStateMeta(selectedTask, selectedAccountId).text }}
                </span>
                <span
                  v-if="selectedTask.deadline"
                  class="px-2.5 py-0.5 rounded-full text-[11px] font-bold"
                  style="background-color: var(--m3-surface-container-highest); color: var(--m3-on-surface-variant);"
                >
                  截止 {{ selectedTask.deadline }}
                </span>
              </div>
              <p class="text-xs sm:text-sm leading-relaxed" style="color: var(--m3-on-surface-variant);">
                {{ selectedTask.description }}
              </p>
            </div>

            <!-- 操作按钮组 -->
            <div class="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                :disabled="togglingDoneId === selectedTask.id"
                class="m3-btn m3-btn-tonal px-4 py-2 text-xs disabled:opacity-50"
                @click="toggleDone(selectedTask)"
              >
                <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M9 12.75 11.25 15 15 9.75M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z" />
                </svg>
                <span>{{ selectedTask.is_done ? '取消已领完' : '标记为已领完' }}</span>
              </button>

              <button
                v-for="act in selectedTask.actions"
                :key="act.action"
                type="button"
                :disabled="!selectedTask.supported || store.scheduler.is_running || store.scheduler.qr_running || !canManualRun() || Boolean(runningAction)"
                class="m3-btn m3-btn-filled px-5 py-2.5 text-xs sm:text-sm shadow-sm disabled:opacity-50 disabled:cursor-not-allowed"
                @click="runSpecialTask(selectedTask, act)"
              >
                <M3LoadingIndicator v-if="runningAction === act.action" size="xs" variant="inherit" />
                <svg v-else class="w-4 h-4 shrink-0" fill="currentColor" viewBox="0 0 20 20">
                  <path d="M6.3 2.84A1.5 1.5 0 0 0 4 4.11v11.78a1.5 1.5 0 0 0 2.3 1.27l9.344-5.891a1.5 1.5 0 0 0 0-2.538L6.3 2.841Z" />
                </svg>
                <span>
                  {{
                    runningAction === act.action
                      ? '启动中...'
                      : (selectedTask.id === 'unknowable' ? '保存并运行' : act.label)
                  }}
                </span>
              </button>
            </div>
          </div>

          <!-- 最近运行摘要 -->
          <div
            v-if="selectedTask.last_run"
            class="rounded-[18px] px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
            style="background-color: var(--m3-surface-container);"
          >
            <div style="color: var(--m3-on-surface-variant);">
              最近运行：<span class="font-mono font-semibold" style="color: var(--m3-on-surface);">{{ selectedTask.last_run.start_time }}</span>
              <span v-if="selectedTask.last_run.end_time"> · 结束于 {{ selectedTask.last_run.end_time }}</span>
            </div>
            <button
              v-if="selectedTask.last_run.log_file"
              type="button"
              class="text-xs font-bold underline"
              style="color: var(--m3-primary);"
              @click="viewLog(selectedTask.last_run.log_file)"
            >
              查看本次日志
            </button>
          </div>

          <!-- 运行条件与运行前须知 -->
          <div
            class="rounded-[20px] border p-4 space-y-2"
            style="background-color: var(--m3-surface-container-lowest); border-color: color-mix(in srgb, var(--m3-outline-variant) 45%, transparent);"
          >
            <div class="text-xs font-bold" style="color: var(--m3-on-surface);">运行条件与运行前须知</div>
            <ul class="space-y-1.5 text-xs">
              <li v-for="(chk, idx) in selectedTask.checks" :key="idx" class="flex items-start gap-2">
                <svg
                  v-if="chk.state === 'ok'"
                  class="w-4 h-4 shrink-0 mt-0.5"
                  style="color: var(--m3-success);"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2.4"
                  viewBox="0 0 24 24"
                >
                  <path stroke-linecap="round" stroke-linejoin="round" d="m4.5 12.75 6 6 9-13.5" />
                </svg>
                <svg
                  v-else-if="chk.state === 'fail'"
                  class="w-4 h-4 shrink-0 mt-0.5"
                  style="color: var(--m3-error);"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2.2"
                  viewBox="0 0 24 24"
                >
                  <path stroke-linecap="round" stroke-linejoin="round" d="M12 9v3.75m9-.75a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9 3.75h.008v.008H12v-.008Z" />
                </svg>
                <svg
                  v-else
                  class="w-4 h-4 shrink-0 mt-0.5"
                  style="color: var(--m3-primary);"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  viewBox="0 0 24 24"
                >
                  <path stroke-linecap="round" stroke-linejoin="round" d="m11.25 11.25.041-.02a.75.75 0 0 1 1.063.852l-.708 2.836a.75.75 0 0 0 1.063.853l.041-.021M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-3.75h.008v.008H12V8.25Z" />
                </svg>
                <span :style="chk.state === 'fail' ? { color: 'var(--m3-error)' } : { color: 'var(--m3-on-surface-variant)' }">
                  {{ chk.text }}
                </span>
              </li>
            </ul>
          </div>
        </div>

        <!-- 任务专属参数配置区 -->
        <div
          v-if="selectedTask.id === 'kitchen'"
          class="rounded-[26px] border p-5 text-xs leading-relaxed"
          style="background-color: var(--m3-surface-container-low); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent); color: var(--m3-on-surface-variant);"
        >
          「欢闹厨房」无需额外设置，直接点击上方「立即运行」即可自动启动云游戏、进入厨房活动推进剧情、升级店铺并完成营业。
        </div>

        <div
          v-else-if="selectedTask.id === 'unknowable'"
          class="rounded-[28px] border p-5 sm:p-6 space-y-5"
          style="background-color: var(--m3-surface-container-low); border-color: color-mix(in srgb, var(--m3-outline-variant) 50%, transparent);"
        >
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h4 class="text-base font-extrabold" style="color: var(--m3-on-surface);">模拟宇宙·不可知域 参数设置</h4>
              <p class="text-[11px] mt-0.5" style="color: var(--m3-on-surface-variant);">
                支持分形档案与庸众集；点击「保存设置」会同步写入当前账号配置文件。
              </p>
            </div>
            <button
              type="button"
              :disabled="saving"
              class="m3-btn m3-btn-tonal px-5 py-2 text-xs disabled:opacity-50"
              @click="saveUnknowableConfig(false)"
            >
              {{ saving ? '保存中...' : '保存设置' }}
            </button>
          </div>

          <!-- 玩法与队伍 -->
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">玩法模式</label>
              <select v-model="cfg.unknowable_mode" class="m3-input w-full">
                <option v-for="m in choices.unknowable_mode" :key="m" :value="m">{{ m }}</option>
              </select>
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                分形档案可选难题与次数；庸众集按顺序挑战六关并跳过已打勾关卡
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">演算倾向</label>
              <select v-model="cfg.unknowable_tendency" class="m3-input w-full">
                <option v-for="t in choices.unknowable_tendency" :key="t" :value="t">{{ t }}</option>
              </select>
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                新开局时选择；继续已有对局时沿用那一局的倾向
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">预设队伍编号 (1-19)</label>
              <input v-model.number="cfg.unknowable_team_number" type="number" min="1" max="19" class="m3-input w-full" />
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                角色槽全空时下载这一队；已有角色就沿用当前编队
              </span>
            </div>
          </div>

          <!-- 分形档案专属项 -->
          <div v-if="!isCollectionMode" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">难题等级 (0-6)</label>
              <input v-model.number="cfg.unknowable_difficulty" type="number" min="0" max="6" class="m3-input w-full" />
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                未解锁时自动使用已解锁最高等级
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">目标通关次数</label>
              <input v-model.number="cfg.unknowable_count" type="number" min="1" max="99" class="m3-input w-full" />
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                只计算通关次数，战败与重开不计
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <div class="flex items-center justify-between gap-3">
                <span class="text-xs font-semibold" style="color: var(--m3-on-surface);">挑战第四位面</span>
                <M3Switch v-model="cfg.unknowable_fourth_plane" />
              </div>
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                第三位面获胜后继续；额外轮次不足时正常结算退出
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <div class="flex items-center justify-between gap-3">
                <span class="text-xs font-semibold" style="color: var(--m3-on-surface);">战败后继续下一轮</span>
                <M3Switch v-model="cfg.unknowable_retry_defeat" />
              </div>
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                直到达到通关次数，不占用异常重开次数
              </span>
            </div>
          </div>

          <!-- 调试台与限制控制 -->
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <div class="flex items-center justify-between gap-3">
                <span class="text-xs font-semibold" style="color: var(--m3-on-surface);">使用造物调试台</span>
                <M3Switch v-model="cfg.unknowable_workbench" />
              </div>
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                自动改装权杖、合成并覆写组件
              </span>
            </div>

            <div v-if="cfg.unknowable_workbench" class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">最多覆写次数 (0-99)</label>
              <input v-model.number="cfg.unknowable_rewrite_limit" type="number" min="0" max="99" class="m3-input w-full" />
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                0 表示不覆写，会先预留权杖改装碎片
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">单局时限 (分钟)</label>
              <input v-model.number="cfg.unknowable_time_limit" type="number" min="0" max="1440" class="m3-input w-full" />
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                每局最大时长，0 表示不限时
              </span>
            </div>

            <div class="m3-card-elevated p-4 flex flex-col justify-between gap-2">
              <label class="text-xs font-semibold" style="color: var(--m3-on-surface);">异常重开上限 (0-99)</label>
              <input v-model.number="cfg.unknowable_max_restarts" type="number" min="0" max="99" class="m3-input w-full" />
              <span class="text-[11px]" style="color: var(--m3-on-surface-variant);">
                识别或操作异常卡死时允许结算重开次数
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import M3LoadingIndicator from '../../components/m3e/M3LoadingIndicator.vue'
import M3Switch from '../../components/m3e/M3Switch.vue'
import { formatDoneDate, taskStateMeta, useSpecialTasksView } from '../../special.js'

const {
  store,
  loading,
  saving,
  togglingDoneId,
  runningAction,
  stoppingRun,
  showFinished,
  selectedAccountId,
  selectedTaskId,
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
} = useSpecialTasksView()

function badgeStyle(tone) {
  if (tone === 'success') {
    return { backgroundColor: 'var(--m3-success-container)', color: 'var(--m3-on-success-container)' }
  }
  if (tone === 'accent') {
    return { backgroundColor: 'var(--m3-primary-container)', color: 'var(--m3-on-primary-container)' }
  }
  if (tone === 'warning') {
    return { backgroundColor: 'var(--m3-tertiary-container)', color: 'var(--m3-on-tertiary-container)' }
  }
  if (tone === 'error') {
    return { backgroundColor: 'var(--m3-error-container)', color: 'var(--m3-on-error-container)' }
  }
  return { backgroundColor: 'var(--m3-surface-container-highest)', color: 'var(--m3-on-surface-variant)' }
}
</script>
