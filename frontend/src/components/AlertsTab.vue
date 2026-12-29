<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  CheckCircle2,
  ChevronDown,
  Lock,
  UserPlus
} from 'lucide-vue-next'
import { CollapsibleContent, CollapsibleRoot, CollapsibleTrigger } from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import {
  ALERT_LEVEL_META,
  formatAction,
  formatDateTimeCompact,
  formatMeters,
  formatReason,
  formatTimeShort
} from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

function scrollTasks() {
  document.querySelector('[data-tasks]')?.scrollIntoView()
}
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

const sortedHistory = computed(() => {
  return [...store.alertHistory].sort((a, b) => {
    return new Date(b.changed_at).getTime() - new Date(a.changed_at).getTime() || b.history_id - a.history_id
  })
})

const corridorSummary = computed(() => {
  const sim = store.simState
  if (!sim?.playback_enabled || !store.canSeeElderLocation) return null
  return {
    corridorText:
      sim.in_corridor == null
        ? '等待定位'
        : sim.in_corridor
          ? '在日常路线内'
          : `偏离 ${formatMeters(sim.distance_to_corridor_m)}`,
    dangerText: sim.distance_to_danger_m == null ? '--' : formatMeters(sim.distance_to_danger_m),
    homeText: sim.distance_to_home_m == null ? '--' : formatMeters(sim.distance_to_home_m),
    deviated: sim.in_corridor === false,
    nearDanger: sim.distance_to_danger_m != null && sim.distance_to_danger_m <= 15
  }
})
</script>

<template>
  <div class="space-y-5">
    <!-- Active Alert Dispatch Ticket -->
    <section
      v-if="activeAlert"
      class="rounded-xl border border-l-[3px] p-3.5"
      :class="[
        ALERT_LEVEL_META[activeAlert.level].panelClass,
        ALERT_LEVEL_META[activeAlert.level].borderClass
      ]"
      aria-label="当前未关闭告警"
    >
      <div class="flex items-start justify-between gap-2">
        <div class="flex items-start gap-2.5">
          <div class="mt-0.5 shrink-0" aria-hidden="true">
            <AlertOctagon v-if="activeAlert.level === 3" class="h-4 w-4 text-red-600" />
            <AlertTriangle v-else-if="activeAlert.level === 2" class="h-4 w-4 text-orange-600" />
            <Bell v-else class="h-4 w-4 text-amber-600" />
          </div>
          <div class="min-w-0">
            <h3 class="text-[13px] font-bold leading-snug text-slate-900">
              {{ ALERT_LEVEL_META[activeAlert.level].label }}
            </h3>
            <p class="mt-0.5 tabular text-[11px] text-slate-600">
              触发时间 {{ formatTimeShort(activeAlert.created_at) }}，编号 #{{ activeAlert.alert_id }}
            </p>
          </div>
        </div>
        <span
          class="shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] font-bold"
          :class="ALERT_LEVEL_META[activeAlert.level].chipClass"
        >
          {{ ALERT_LEVEL_META[activeAlert.level].code }}
        </span>
      </div>

      <ul v-if="activeAlert.reason?.length" class="mt-2.5 space-y-1 pl-6 text-xs text-slate-800">
        <li v-for="r in activeAlert.reason" :key="r" class="list-disc">
          {{ formatReason(r) }}
        </li>
      </ul>

      <div class="mt-3.5 flex flex-wrap items-center gap-2 border-t border-black/5 pt-3">
        <ConfirmDialog
          v-if="canConfirmSafe"
          :key="
            [store.currentUserId, store.selectedElderId, activeAlert.alert_id, activeAlert.updated_at].join()
          "
          :title="`确认${store.overview?.elder.name ?? '老人'}已平安？告警 #${activeAlert.alert_id}`"
          :description="`当前账号 #${store.currentUserId}，老人 #${store.selectedElderId}，告警时间 ${formatDateTimeCompact(activeAlert.created_at)}。确认后将关闭告警及关联任务，收回网格员的位置权限。`"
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
          <span>呼叫社区协助</span>
        </AppleButton>

        <AppleButton v-if="hasOpenTask" variant="secondary" size="sm" :pill="false" @click="scrollTasks()">
          <span>查看协助进度</span>
          <ArrowRight class="h-3.5 w-3.5" aria-hidden="true" />
        </AppleButton>
      </div>
    </section>

    <!-- Permission Notice -->
    <section
      v-else-if="store.alertsDeniedReason"
      class="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-3 text-xs text-slate-600"
    >
      <div class="flex items-center gap-1.5 font-semibold text-slate-800">
        <Lock class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
        <span>当前账号不展示位置告警</span>
      </div>
      <p class="mt-1 leading-relaxed text-slate-500">{{ store.alertsDeniedReason }}</p>
    </section>

    <!-- Calm Live Status Summary (replaces generic AI hero card) -->
    <section v-else class="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 text-xs font-semibold text-slate-800">
          <span class="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
          <span>当前没有待处理的告警</span>
        </div>
      </div>

      <div
        v-if="corridorSummary"
        class="mt-3 grid grid-cols-3 divide-x divide-slate-200 border-t border-slate-200/80 pt-2.5 text-xs"
      >
        <div class="pr-2">
          <div class="text-[11px] text-slate-500">路线状态</div>
          <div
            class="mt-0.5 truncate font-semibold"
            :class="corridorSummary.deviated ? 'text-amber-700' : 'text-slate-900'"
          >
            {{ corridorSummary.corridorText }}
          </div>
        </div>
        <div class="px-2.5">
          <div class="text-[11px] text-slate-500">距风险区</div>
          <div
            class="mt-0.5 tabular font-semibold"
            :class="corridorSummary.nearDanger ? 'text-red-700' : 'text-slate-900'"
          >
            {{ corridorSummary.dangerText }}
          </div>
        </div>
        <div class="pl-2.5">
          <div class="text-[11px] text-slate-500">离家距离</div>
          <div class="mt-0.5 tabular font-semibold text-slate-900">
            {{ corridorSummary.homeText }}
          </div>
        </div>
      </div>

      <p v-else class="mt-1.5 text-[11px] text-slate-500">
        系统会在老人偏离日常路线、异常滞留或触发求助时第一时间提醒。
      </p>
    </section>

    <!-- Recent Alert List -->
    <CollapsibleRoot v-if="store.alerts.length > 0" v-model:open="listOpen">
      <CollapsibleTrigger
        class="flex w-full items-center justify-between py-1 text-xs font-semibold text-slate-800"
      >
        <span>
          近期告警
          <span class="ml-1 tabular font-normal text-slate-400">{{ store.alerts.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="listOpen ? 'rotate-180' : ''"
          aria-hidden="true"
        />
      </CollapsibleTrigger>

      <CollapsibleContent class="mt-1.5 divide-y divide-slate-100 border-y border-slate-200/80">
        <button
          v-for="a in store.alerts"
          :key="a.alert_id"
          type="button"
          class="flex w-full items-start justify-between gap-3 px-2 py-2.5 text-left text-xs transition-colors"
          :class="store.selectedAlertId === a.alert_id ? 'bg-zju-50/70' : 'bg-white hover:bg-slate-50'"
          @click="store.selectAlert(a.alert_id)"
        >
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-1.5">
              <span
                class="rounded border px-1.5 py-0.5 font-mono text-[10px] font-bold leading-none"
                :class="ALERT_LEVEL_META[a.level].chipClass"
              >
                {{ ALERT_LEVEL_META[a.level].code }}
              </span>
              <span class="font-semibold text-slate-900">
                {{ ALERT_LEVEL_META[a.level].shortLabel }}
              </span>
              <span
                class="text-[11px]"
                :class="a.status === 'closed' ? 'text-slate-400' : 'font-medium text-red-600'"
              >
                {{ a.status === 'closed' ? '已处理' : '待处理' }}
              </span>
            </div>
            <p class="mt-1 truncate text-[11px] text-slate-500">
              {{ (a.reason || []).map(formatReason).join('、') || '状态已更新' }}
            </p>
          </div>
          <span class="tabular shrink-0 pt-0.5 font-mono text-[11px] text-slate-400">
            {{ formatTimeShort(a.created_at) }}
          </span>
        </button>
      </CollapsibleContent>
    </CollapsibleRoot>

    <button
      v-if="!store.followActiveAlert"
      class="tool"
      @click="
        () => {
          store.followActiveAlert = true
          store.refreshDynamicData()
        }
      "
    >
      查看最新告警
    </button>
    <CollapsibleRoot v-if="store.selectedAlertId" v-model:open="timelineOpen">
      <CollapsibleTrigger
        class="flex w-full items-center justify-between py-1 text-xs font-semibold text-slate-800"
      >
        <span>
          处置记录
          <span class="ml-1 tabular font-normal text-slate-400">{{ sortedHistory.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="timelineOpen ? 'rotate-180' : ''"
          aria-hidden="true"
        />
      </CollapsibleTrigger>

      <CollapsibleContent class="mt-2">
        <div
          v-if="sortedHistory.length === 0"
          class="rounded-xl border border-dashed border-slate-200 px-3 py-5 text-center text-xs text-slate-400"
        >
          本次行程尚无告警处置记录
        </div>

        <ol v-else class="relative ml-2 space-y-3 border-l border-slate-200 pl-4">
          <li v-for="h in sortedHistory" :key="h.history_id" class="relative text-xs">
            <span
              class="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white"
              :style="{ backgroundColor: ALERT_LEVEL_META[h.level]?.accentHex ?? '#003F88' }"
              aria-hidden="true"
            />
            <div class="flex items-baseline justify-between gap-2">
              <span class="font-semibold text-slate-900">{{ formatAction(h.action) }}</span>
              <span class="tabular shrink-0 font-mono text-[11px] text-slate-400">
                {{ formatDateTimeCompact(h.changed_at) }}
              </span>
            </div>
            <p v-if="h.reason?.length" class="mt-0.5 text-[11px] text-slate-600">
              {{ h.reason.map(formatReason).join('、') }}
            </p>
            <p v-if="h.actor_name || h.actor_id || h.note" class="mt-0.5 text-[11px] text-slate-500">
              <span v-if="h.actor_name || h.actor_id"> 操作人：{{ h.actor_name || `#${h.actor_id}` }} </span>
              <span v-if="h.note" class="ml-1.5">{{ h.note }}</span>
            </p>
          </li>
        </ol>
      </CollapsibleContent>
    </CollapsibleRoot>
  </div>
</template>
