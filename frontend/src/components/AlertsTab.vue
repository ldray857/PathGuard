<script setup lang="ts">
import { computed } from 'vue'
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  CheckCircle2,
  Clock,
  Lock,
  ShieldCheck,
  UserPlus
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import {
  ALERT_LEVEL_META,
  formatAction,
  formatDateTimeCompact,
  formatReason,
  formatTimeShort
} from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

const store = usePathGuardStore()

const activeAlert = computed(() => store.activeAlert)
const canConfirmSafe = computed(() => Boolean(store.permissions.can_confirm_safe))
const canRequestAssist = computed(() => Boolean(store.permissions.can_request_assist))

const hasOpenTask = computed(() => {
  if (!activeAlert.value) return false
  return store.tasks.some((t) => t.alert_id === activeAlert.value!.alert_id && !t.end_time)
})

const sortedHistory = computed(() => {
  return [...store.alertHistory].sort((a, b) => {
    return new Date(b.changed_at).getTime() - new Date(a.changed_at).getTime() || b.history_id - a.history_id
  })
})
</script>

<template>
  <div class="space-y-4">
    <!-- Active Alert Hero Card -->
    <section
      v-if="activeAlert"
      class="rounded-3xl border border-l-4 p-4 shadow-apple-sm"
      :class="[
        ALERT_LEVEL_META[activeAlert.level].panelClass,
        ALERT_LEVEL_META[activeAlert.level].borderClass
      ]"
      aria-label="当前未关闭告警"
    >
      <div class="flex items-start gap-3">
        <div
          class="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-white/90 shadow-sm"
          aria-hidden="true"
        >
          <AlertOctagon v-if="activeAlert.level === 3" class="h-5 w-5 text-red-600" />
          <AlertTriangle v-else-if="activeAlert.level === 2" class="h-5 w-5 text-orange-600" />
          <Bell v-else class="h-5 w-5 text-amber-600" />
        </div>
        <div class="min-w-0 flex-1">
          <div class="flex flex-wrap items-center gap-2">
            <span
              class="rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold"
              :class="ALERT_LEVEL_META[activeAlert.level].chipClass"
            >
              {{ ALERT_LEVEL_META[activeAlert.level].code }}
            </span>
            <h3 class="text-sm font-bold leading-snug">
              {{ ALERT_LEVEL_META[activeAlert.level].label }}
            </h3>
          </div>
          <p class="mt-1 tabular text-[11px] opacity-80">
            告警 #{{ activeAlert.alert_id }} · 触发 {{ formatTimeShort(activeAlert.created_at) }} · 更新
            {{ formatTimeShort(activeAlert.updated_at) }}
          </p>
        </div>
      </div>

      <!-- Reasons -->
      <div v-if="activeAlert.reason?.length" class="mt-3 flex flex-wrap gap-1.5">
        <span
          v-for="r in activeAlert.reason"
          :key="r"
          class="rounded-full bg-white/90 px-2.5 py-1 text-[11px] font-medium text-pg-ink shadow-sm"
        >
          {{ formatReason(r) }}
        </span>
      </div>

      <!-- Action Buttons -->
      <div class="mt-3.5 flex flex-wrap items-center gap-2">
        <AppleButton
          v-if="canConfirmSafe"
          variant="success"
          size="sm"
          @click="store.confirmSafe(activeAlert.alert_id)"
        >
          <CheckCircle2 class="h-3.5 w-3.5" aria-hidden="true" />
          <span>确认平安</span>
        </AppleButton>

        <AppleButton
          v-if="canRequestAssist && !hasOpenTask"
          variant="primary"
          size="sm"
          @click="store.requestAssist(activeAlert.alert_id)"
        >
          <UserPlus class="h-3.5 w-3.5" aria-hidden="true" />
          <span>发起协助派单</span>
        </AppleButton>

        <AppleButton
          v-if="hasOpenTask && store.allowedTabs.includes('tasks')"
          variant="secondary"
          size="sm"
          @click="store.activeTab = 'tasks'"
        >
          <span>查看协助任务</span>
          <ArrowRight class="h-3.5 w-3.5" aria-hidden="true" />
        </AppleButton>
      </div>
    </section>

    <!-- RLS Notice if alerts denied -->
    <section
      v-else-if="store.alertsDeniedReason"
      class="apple-card p-4 text-xs text-pg-ink-muted"
    >
      <div class="flex items-center gap-2 font-bold text-pg-ink">
        <Lock class="h-4 w-4 text-zju-800" aria-hidden="true" />
        <span>当前角色无告警明细权限</span>
      </div>
      <p class="mt-1.5 leading-relaxed">{{ store.alertsDeniedReason }}</p>
    </section>

    <!-- Calm / Safe State Card -->
    <section
      v-else
      class="rounded-3xl border border-zju-100 bg-gradient-to-br from-zju-50/90 to-white p-4 shadow-apple-sm"
    >
      <div class="flex items-start gap-3">
        <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-zju-800 text-white shadow-apple-pill">
          <ShieldCheck class="h-5 w-5" aria-hidden="true" />
        </div>
        <div class="text-xs leading-relaxed">
          <p class="text-sm font-bold text-zju-950">当前守护状态正常</p>
          <p class="mt-1 text-pg-ink-muted">
            暂无未关闭告警。可使用底部悬浮时间轴播放回放，或点击节点按钮直接跳转体验一至三级告警联动。
          </p>
        </div>
      </div>
    </section>

    <!-- Alert List Selector -->
    <section v-if="store.alerts.length > 0" class="space-y-2.5">
      <div class="flex items-center justify-between px-1">
        <h3 class="text-xs font-bold text-pg-ink">告警记录</h3>
        <span class="tabular text-[11px] font-medium text-pg-ink-subtle">共 {{ store.alerts.length }} 条</span>
      </div>
      <div class="space-y-2">
        <button
          v-for="a in store.alerts"
          :key="a.alert_id"
          type="button"
          class="apple-press flex w-full items-center justify-between gap-3 rounded-2xl border p-3 text-left text-xs transition-all"
          :class="
            store.selectedAlertId === a.alert_id
              ? 'border-zju-600 bg-zju-50/60 shadow-apple-sm ring-2 ring-zju-500/10'
              : 'border-pg-border bg-white hover:border-zju-200 hover:bg-zju-50/30'
          "
          @click="store.selectAlert(a.alert_id)"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <span
                class="rounded-full border px-1.5 py-0.5 font-mono text-[10px] font-bold"
                :class="ALERT_LEVEL_META[a.level].chipClass"
              >
                {{ ALERT_LEVEL_META[a.level].code }}
              </span>
              <span class="truncate font-bold text-pg-ink">告警 #{{ a.alert_id }}</span>
              <StatusPill :tone="a.status === 'closed' ? 'neutral' : 'danger'">
                {{ a.status === 'closed' ? '已关闭' : '进行中' }}
              </StatusPill>
            </div>
            <p class="mt-1 truncate text-[11px] text-pg-ink-muted">
              {{ (a.reason || []).map(formatReason).join('、') || '状态变化' }}
            </p>
          </div>
          <span class="tabular shrink-0 font-mono text-[11px] text-pg-ink-subtle">
            {{ formatTimeShort(a.created_at) }}
          </span>
        </button>
      </div>
    </section>

    <!-- Chronological alert_history Feed -->
    <section class="space-y-2.5">
      <div class="flex items-center justify-between px-1">
        <h3 class="text-xs font-bold text-pg-ink">状态变更时间线</h3>
        <span class="tabular text-[11px] font-medium text-pg-ink-subtle">{{ sortedHistory.length }} 条</span>
      </div>

      <div
        v-if="sortedHistory.length === 0"
        class="rounded-2xl border border-dashed border-pg-border-strong bg-pg-canvas/60 px-4 py-6 text-center text-xs text-pg-ink-subtle"
      >
        暂无告警变更记录
      </div>

      <ol v-else class="relative space-y-2.5 border-l-2 border-zju-100 pl-4 ml-1.5">
        <li v-for="h in sortedHistory" :key="h.history_id" class="relative">
          <span
            class="absolute -left-[22px] top-3 h-3 w-3 rounded-full border-2 border-white shadow-sm"
            :style="{ backgroundColor: ALERT_LEVEL_META[h.level]?.accentHex ?? '#003F88' }"
            aria-hidden="true"
          />
          <div class="apple-card p-3 text-xs">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-1.5">
                <span
                  class="rounded-full border px-1.5 py-0.5 font-mono text-[10px] font-bold"
                  :class="ALERT_LEVEL_META[h.level]?.chipClass"
                >
                  L{{ h.level }}
                </span>
                <span class="font-bold text-pg-ink">{{ formatAction(h.action) }}</span>
              </div>
              <span class="tabular inline-flex items-center gap-1 font-mono text-[10px] text-pg-ink-subtle">
                <Clock class="h-3 w-3" aria-hidden="true" />
                {{ formatDateTimeCompact(h.changed_at) }}
              </span>
            </div>
            <p v-if="h.reason?.length" class="mt-1.5 text-[11px] text-pg-ink-muted">
              {{ h.reason.map(formatReason).join('、') }}
            </p>
            <p v-if="h.actor_name || h.actor_id || h.note" class="mt-1 text-[10px] text-pg-ink-subtle">
              <span v-if="h.actor_name || h.actor_id">操作人：{{ h.actor_name || `账号 ${h.actor_id}` }}</span>
              <span v-if="h.note"> · {{ h.note }}</span>
            </p>
          </div>
        </li>
      </ol>
    </section>
  </div>
</template>
