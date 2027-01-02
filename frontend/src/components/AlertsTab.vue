<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  CarFront,
  CheckCircle2,
  ChevronDown,
  Lock,
  RefreshCw,
  UserPlus,
  Users
} from 'lucide-vue-next'
import { CollapsibleContent, CollapsibleRoot, CollapsibleTrigger } from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import {
  ALERT_LEVEL_META,
  RESCUE_PHASE_META,
  formatAction,
  formatDateTimeCompact,
  formatEta,
  formatMeters,
  formatReason,
  formatTimeShort
} from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

const store = usePathGuardStore()
const listOpen = ref(false)
const timelineOpen = ref(true)

const activeAlert = computed(() => store.activeAlert)
const canConfirmSafe = computed(() => Boolean(store.permissions.can_confirm_safe))
const canRequestAssist = computed(() => Boolean(store.permissions.can_request_assist))

const hasOpenTask = computed(() => {
  if (!activeAlert.value) return false
  return store.tasks.some((t) => t.alert_id === activeAlert.value!.alert_id && !t.end_time)
})

const sortedHistory = computed(() =>
  [...store.alertHistory].sort((a, b) => {
    const tA = new Date(a.changed_at).getTime()
    const tB = new Date(b.changed_at).getTime()
    return (Number.isFinite(tB) ? tB : 0) - (Number.isFinite(tA) ? tA : 0) || b.history_id - a.history_id
  })
)

const rescue = computed(() => store.rescue)
const rescueActive = computed(() => rescue.value && rescue.value.phase !== 'none')
const rescueMeta = computed(() =>
  rescue.value ? RESCUE_PHASE_META[rescue.value.phase] : RESCUE_PHASE_META.none
)

const corridorSummary = computed(() => {
  const sim = store.simState
  if (!sim?.playback_enabled || !store.canSeeElderLocation) return null
  return {
    corridorText:
      sim.in_corridor == null
        ? '等待定位'
        : sim.in_corridor
          ? '路线内'
          : `偏离 ${formatMeters(sim.distance_to_corridor_m)}`,
    dangerText: sim.distance_to_danger_m == null ? '--' : formatMeters(sim.distance_to_danger_m),
    homeText: sim.distance_to_home_m == null ? '--' : formatMeters(sim.distance_to_home_m),
    deviated: sim.in_corridor === false,
    nearDanger: sim.distance_to_danger_m != null && sim.distance_to_danger_m <= 15
  }
})
</script>

<template>
  <div class="space-y-5 text-[14px]">
    <!-- Nearby 5km Workers Live Strip -->
    <div class="flex items-center justify-between gap-3 rounded-xl border border-pg-border bg-white px-4 py-3">
      <div class="flex items-center gap-2.5 min-w-0">
        <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-zju-50 text-zju-800">
          <Users class="h-4 w-4" aria-hidden="true" />
        </span>
        <div class="min-w-0">
          <div class="font-medium text-pg-ink">
            5km 内网格员
            <span class="ml-1 tabular font-semibold text-zju-800">{{ store.nearbyWorkers.length }} 人</span>
          </div>
          <div class="tabular text-[13px] text-pg-ink-muted">
            {{ store.nearbySecondsLeft }}s 后自动更新 · 仅展示在岗及已派单人员
          </div>
        </div>
      </div>
      <button
        type="button"
        class="apple-press inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border border-pg-border-strong bg-white px-2.5 text-[13px] font-medium text-pg-ink-secondary hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800 disabled:opacity-50"
        :disabled="store.nearbyLoading"
        @click="store.refreshNearbyWorkers(true)"
      >
        <RefreshCw class="h-3.5 w-3.5" :class="store.nearbyLoading ? 'animate-spin' : ''" aria-hidden="true" />
        立即刷新
      </button>
    </div>

    <!-- Live Rescue Progress Card -->
    <section
      v-if="rescueActive && rescue"
      class="rounded-xl border px-4 py-3.5"
      :class="rescueMeta.badgeClass"
    >
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 font-semibold">
          <CarFront v-if="rescue.transport === 'taxi'" class="h-4 w-4" />
          <span v-else class="h-2.5 w-2.5 rounded-full" :class="rescueMeta.dotClass" />
          <span>{{ rescueMeta.label }}</span>
        </div>
        <span v-if="rescue.eta_seconds != null" class="tabular font-mono text-[13px]">
          预计 {{ formatEta(rescue.eta_seconds) }}
        </span>
      </div>
      <p class="mt-1 text-[13px] opacity-90">
        {{
          rescue.message ||
          [
            rescue.worker_name ? `网格员：${rescue.worker_name}` : '',
            rescue.destination_name ? `目的地：${rescue.destination_name}` : '',
            rescue.remaining_m != null ? `剩余 ${formatMeters(rescue.remaining_m)}` : ''
          ]
            .filter(Boolean)
            .join(' · ')
        }}
      </p>
    </section>

    <!-- Active Alert -->
    <section
      v-if="activeAlert"
      class="rounded-xl border border-l-[3px] p-4"
      :class="[ALERT_LEVEL_META[activeAlert.level].panelClass, ALERT_LEVEL_META[activeAlert.level].borderClass]"
      aria-label="当前告警"
    >
      <div class="flex items-start justify-between gap-2">
        <div class="flex items-start gap-2.5">
          <div class="mt-0.5 shrink-0">
            <AlertOctagon v-if="activeAlert.level === 3" class="h-4 w-4 text-red-600" />
            <AlertTriangle v-else-if="activeAlert.level === 2" class="h-4 w-4 text-orange-600" />
            <Bell v-else class="h-4 w-4 text-amber-600" />
          </div>
          <div>
            <h3 class="text-[15px] font-semibold text-pg-ink">
              {{ ALERT_LEVEL_META[activeAlert.level].label }}
            </h3>
            <p class="mt-0.5 tabular text-[13px] text-pg-ink-secondary">
              {{ formatTimeShort(activeAlert.created_at) }} · 告警 #{{ activeAlert.alert_id }}
            </p>
          </div>
        </div>
        <span
          class="shrink-0 rounded border px-1.5 py-0.5 font-mono text-[13px] font-bold"
          :class="ALERT_LEVEL_META[activeAlert.level].chipClass"
        >
          {{ ALERT_LEVEL_META[activeAlert.level].code }}
        </span>
      </div>

      <ul v-if="activeAlert.reason?.length" class="mt-2.5 space-y-1 pl-6 text-[13px] text-pg-ink">
        <li v-for="r in activeAlert.reason" :key="r" class="list-disc">{{ formatReason(r) }}</li>
      </ul>

      <div class="mt-3.5 flex flex-wrap items-center gap-2 border-t border-black/5 pt-3">
        <ConfirmDialog
          v-if="canConfirmSafe"
          :key="[store.currentUserId, store.selectedElderId, activeAlert.alert_id, activeAlert.updated_at].join()"
          :title="`确认${store.overview?.elder.name ?? '老人'}已平安？`"
          :description="`确认后将关闭告警 #${activeAlert.alert_id} 及关联任务，并收回网格员临时位置权限。`"
          confirm-text="确认平安"
          tone="success"
          @confirm="store.confirmSafe(activeAlert.alert_id)"
        >
          <template #trigger>
            <AppleButton variant="success" size="sm" :pill="false">
              <CheckCircle2 class="h-3.5 w-3.5" aria-hidden="true" />
              <span>确认平安</span>
            </AppleButton>
          </template>
        </ConfirmDialog>

        <AppleButton
          v-if="canRequestAssist && !hasOpenTask"
          variant="primary"
          size="sm"
          :pill="false"
          @click="store.requestAssist(activeAlert.alert_id)"
        >
          <UserPlus class="h-3.5 w-3.5" aria-hidden="true" />
          <span>呼叫协助</span>
        </AppleButton>

        <AppleButton
          v-if="hasOpenTask"
          variant="secondary"
          size="sm"
          :pill="false"
          @click="store.openModal('tasks')"
        >
          <span>查看任务</span>
          <ArrowRight class="h-3.5 w-3.5" aria-hidden="true" />
        </AppleButton>
      </div>
    </section>

    <section v-else-if="store.alertsDeniedReason" class="pg-group-list p-4 text-[13px] text-pg-ink-secondary">
      <div class="flex items-center gap-1.5 font-medium text-pg-ink">
        <Lock class="h-3.5 w-3.5 text-pg-ink-muted" aria-hidden="true" />
        <span>当前账号暂无告警查看权限</span>
      </div>
      <p class="mt-1 text-pg-ink-muted">{{ store.alertsDeniedReason }}</p>
    </section>

    <section v-else class="rounded-xl border border-pg-border bg-white p-4">
      <div class="flex items-center gap-2 text-[14px] font-medium text-pg-ink">
        <span class="h-2 w-2 rounded-full bg-zju-800" aria-hidden="true" />
        <span>暂无待处理告警</span>
      </div>
      <div
        v-if="corridorSummary"
        class="mt-3 grid grid-cols-3 divide-x divide-pg-border border-t border-pg-border pt-3 text-[13px]"
      >
        <div class="pr-2">
          <div class="text-[13px] text-pg-ink-muted">路线状态</div>
          <div class="mt-0.5 font-semibold" :class="corridorSummary.deviated ? 'text-amber-700' : 'text-pg-ink'">
            {{ corridorSummary.corridorText }}
          </div>
        </div>
        <div class="px-3">
          <div class="text-[13px] text-pg-ink-muted">距风险区</div>
          <div class="mt-0.5 tabular font-semibold" :class="corridorSummary.nearDanger ? 'text-red-700' : 'text-pg-ink'">
            {{ corridorSummary.dangerText }}
          </div>
        </div>
        <div class="pl-3">
          <div class="text-[13px] text-pg-ink-muted">离家距离</div>
          <div class="mt-0.5 tabular font-semibold text-pg-ink">{{ corridorSummary.homeText }}</div>
        </div>
      </div>
      <p v-else class="mt-1 text-[13px] text-pg-ink-muted">偏离日常路线、停留过久或触发求助时会立即提醒。</p>
    </section>

    <!-- Recent Alerts -->
    <CollapsibleRoot v-if="store.alerts.length > 0" v-model:open="listOpen" class="space-y-2">
      <CollapsibleTrigger class="flex w-full items-center justify-between text-[15px] font-semibold text-pg-ink">
        <span>近期告警 <span class="ml-1 tabular font-normal text-pg-ink-muted">{{ store.alerts.length }}</span></span>
        <ChevronDown class="h-4 w-4 text-pg-ink-muted transition-transform" :class="listOpen ? 'rotate-180' : ''" aria-hidden="true" />
      </CollapsibleTrigger>
      <CollapsibleContent class="pg-group-list overflow-hidden">
        <button
          v-for="a in store.alerts"
          :key="a.alert_id"
          type="button"
          class="flex w-full items-start justify-between gap-3 px-4 py-3 text-left text-[13px] transition-colors"
          :class="store.selectedAlertId === a.alert_id ? 'bg-zju-50' : 'hover:bg-pg-subtle'"
          @click="store.selectAlert(a.alert_id)"
        >
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-1.5">
              <span class="rounded border px-1.5 py-0.5 font-mono text-[13px] font-bold leading-none" :class="ALERT_LEVEL_META[a.level].chipClass">
                {{ ALERT_LEVEL_META[a.level].code }}
              </span>
              <span class="font-medium text-pg-ink">{{ ALERT_LEVEL_META[a.level].shortLabel }}</span>
              <span class="text-[13px]" :class="a.status === 'closed' ? 'text-pg-ink-muted' : 'font-medium text-red-600'">
                {{ a.status === 'closed' ? '已处理' : '待处理' }}
              </span>
            </div>
            <p class="mt-1 truncate text-[13px] text-pg-ink-muted">
              {{ (a.reason || []).map(formatReason).join('、') || '状态已更新' }}
            </p>
          </div>
          <span class="tabular shrink-0 font-mono text-[13px] text-pg-ink-muted">{{ formatTimeShort(a.created_at) }}</span>
        </button>
      </CollapsibleContent>
    </CollapsibleRoot>

    <button
      v-if="!store.followActiveAlert"
      type="button"
      class="tool"
      @click="
        () => {
          store.followActiveAlert = true
          store.refreshDynamicData()
        }
      "
    >
      回到最新告警
    </button>

    <!-- Timeline -->
    <CollapsibleRoot v-if="store.selectedAlertId" v-model:open="timelineOpen" class="space-y-2">
      <CollapsibleTrigger class="flex w-full items-center justify-between text-[15px] font-semibold text-pg-ink">
        <span>处置时间线 <span class="ml-1 tabular font-normal text-pg-ink-muted">{{ sortedHistory.length }}</span></span>
        <ChevronDown class="h-4 w-4 text-pg-ink-muted transition-transform" :class="timelineOpen ? 'rotate-180' : ''" aria-hidden="true" />
      </CollapsibleTrigger>
      <CollapsibleContent class="pg-group-list p-4">
        <p v-if="!sortedHistory.length" class="py-3 text-center text-[13px] text-pg-ink-muted">暂无处置记录</p>
        <ol v-else class="relative ml-2 space-y-3 border-l border-pg-border pl-4">
          <li v-for="h in sortedHistory" :key="h.history_id" class="relative text-[13px]">
            <span
              class="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white"
              :style="{ backgroundColor: ALERT_LEVEL_META[h.level]?.accentHex ?? '#003F88' }"
              aria-hidden="true"
            />
            <div class="flex items-baseline justify-between gap-2">
              <span class="font-medium text-pg-ink">{{ formatAction(h.action) }}</span>
              <span class="tabular shrink-0 font-mono text-[13px] text-pg-ink-muted">
                {{ formatDateTimeCompact(h.changed_at) }}
              </span>
            </div>
            <p v-if="h.reason?.length" class="mt-0.5 text-[13px] text-pg-ink-secondary">
              {{ h.reason.map(formatReason).join('、') }}
            </p>
            <p v-if="h.actor_name || h.actor_id || h.note" class="mt-0.5 text-[13px] text-pg-ink-muted">
              <span v-if="h.actor_name || h.actor_id">{{ h.actor_name || `账号 ${h.actor_id}` }}</span>
              <span v-if="h.note" class="ml-1.5">{{ h.note }}</span>
            </p>
          </li>
        </ol>
      </CollapsibleContent>
    </CollapsibleRoot>
  </div>
</template>
