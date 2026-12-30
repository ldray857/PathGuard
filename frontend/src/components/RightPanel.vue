<script setup lang="ts">
import { computed } from 'vue'
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  BatteryCharging,
  CarFront,
  CheckCircle2,
  ClipboardList,
  Compass,
  HandHelping,
  HeartPulse,
  Hospital,
  Layers,
  MapPin,
  RefreshCw,
  Route,
  Settings,
  ShieldCheck,
  Siren,
  Smartphone,
  UserCog,
  UserPlus,
  Users,
  Wifi,
  WifiOff
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import {
  ALERT_LEVEL_META,
  RESCUE_PHASE_META,
  formatEta,
  formatMeters,
  formatReason,
  formatScope,
  formatTimeShort
} from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

const props = defineProps<{
  demo?: boolean
}>()

const store = usePathGuardStore()
const role = computed(() => store.currentRole)
const elder = computed(() => store.elders.find((e) => e.elder_id === store.selectedElderId))
const latest = computed(() => store.effectiveLatestState)
const activeAlert = computed(() => store.activeAlert)
const rescue = computed(() => store.rescue)
const rescueActive = computed(() => Boolean(rescue.value && rescue.value.phase !== 'none'))
const rescueMeta = computed(() =>
  rescue.value ? RESCUE_PHASE_META[rescue.value.phase] : RESCUE_PHASE_META.none
)

const hasOpenTask = computed(() => {
  if (!activeAlert.value) return false
  return store.tasks.some((t) => t.alert_id === activeAlert.value!.alert_id && !t.end_time)
})

const topWorkers = computed(() =>
  [...store.nearbyWorkers]
    .sort((a, b) => Number(Boolean(b.assigned)) - Number(Boolean(a.assigned)) || a.distance_m - b.distance_m)
    .slice(0, 3)
)

const corridorText = computed(() => {
  const sim = store.simState
  if (!sim?.playback_enabled || !store.canSeeElderLocation) return '--'
  if (sim.in_corridor == null) return '等待定位'
  return sim.in_corridor ? '路线内' : `偏离 ${formatMeters(sim.distance_to_corridor_m)}`
})

const workerStats = computed(() => {
  const features = store.mapLayers?.workers?.features ?? []
  const total = features.length || 28
  const onDuty = features.filter((f) => f.properties.on_duty).length || 24
  return { total, onDuty, offDuty: Math.max(0, total - onDuty) }
})

const dangerZoneCount = computed(() => store.mapLayers?.danger_zones?.features?.length ?? 0)
const walkwayCount = computed(() => store.mapLayers?.walkways?.features?.length ?? 0)
const openTaskCount = computed(() => store.tasks.filter((t) => !t.end_time).length)

const adminWalkers = computed(() => {
  if (store.walkersSummary.length) return store.walkersSummary
  return store.elders.map((e) => {
    const w = store.walkers.find((item) => item.elder_id === e.elder_id)
    return {
      elder_id: e.elder_id,
      name: e.name,
      community: e.community ?? '',
      status: w?.status ?? 'idle',
      scenario: w?.scenario ?? 0,
      current_index: w?.current_index ?? 0,
      total_points: w?.total_points ?? 1,
      sim_time: null,
      active_alert_level: (w?.level ?? null) as 1 | 2 | 3 | null,
      offline: w?.offline ?? false,
      rescue: null,
      point: w?.point ?? null
    }
  })
})

function sendQuickAssist() {
  void store.injectEvent('assist')
}

function sendQuickSos() {
  if (role.value === 'elder' && !store.simState?.playback_enabled) {
    void store.triggerElderDeviceEvent('sos')
    return
  }
  void store.injectEvent('sos')
}
</script>

<template>
  <aside
    class="flex h-full w-full flex-col border-l border-zinc-200/90 bg-[#f9fafb] text-[13px] md:w-[356px] md:shrink-0"
    aria-label="实时守护侧栏"
  >
    <div class="pg-scroll flex-1 overflow-y-auto p-4 space-y-4">
      <!-- ================= FAMILY ROLE (strictly 1 own elder) ================= -->
      <template v-if="role === 'family'">
        <!-- Own Elder Status Card -->
        <section class="rounded-2xl border border-zinc-200/90 bg-white p-4 shadow-sm">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="text-[16px] font-semibold text-zinc-900">
                {{ elder?.name ?? '未绑定老人' }}
              </div>
              <div class="mt-0.5 flex items-center gap-1 text-[12px] text-zinc-500">
                <MapPin class="h-3.5 w-3.5" />
                <span>{{ elder?.community ?? '--' }}</span>
              </div>
            </div>
            <span
              class="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium"
              :class="
                latest?.offline
                  ? 'bg-zinc-100 text-zinc-600'
                  : 'bg-emerald-50 text-emerald-700'
              "
            >
              <WifiOff v-if="latest?.offline" class="h-3 w-3" />
              <Wifi v-else class="h-3 w-3" />
              {{ latest?.offline ? '离线' : '在线' }}
            </span>
          </div>

          <div class="mt-3.5 grid grid-cols-3 divide-x divide-zinc-100 border-t border-zinc-100 pt-3 text-[12px]">
            <div class="pr-2">
              <div class="text-[11px] text-zinc-400">电量</div>
              <div class="tabular mt-0.5 font-semibold text-zinc-900">
                {{ latest?.battery != null ? `${latest.battery}%` : '--' }}
              </div>
            </div>
            <div class="px-2.5">
              <div class="text-[11px] text-zinc-400">路线状态</div>
              <div
                class="mt-0.5 truncate font-semibold"
                :class="store.simState?.in_corridor === false ? 'text-amber-700' : 'text-zinc-900'"
              >
                {{ corridorText }}
              </div>
            </div>
            <div class="pl-2.5">
              <div class="text-[11px] text-zinc-400">最近定位</div>
              <div class="tabular mt-0.5 font-mono text-[11px] font-semibold text-zinc-800">
                {{ latest?.last_valid_at ? formatTimeShort(latest.last_valid_at) : '--:--' }}
              </div>
            </div>
          </div>
        </section>

        <!-- Rescue Progress Banner -->
        <section
          v-if="rescueActive && rescue"
          class="rounded-2xl border p-3.5"
          :class="rescueMeta.badgeClass"
        >
          <div class="flex items-center justify-between gap-2 text-[13px] font-semibold">
            <span class="inline-flex items-center gap-1.5">
              <CarFront v-if="rescue.transport === 'taxi'" class="h-4 w-4" />
              <span v-else class="h-2.5 w-2.5 rounded-full animate-pulse" :class="rescueMeta.dotClass" />
              {{ rescueMeta.label }}
            </span>
            <span v-if="rescue.eta_seconds != null" class="tabular font-mono text-[11px]">
              {{ formatEta(rescue.eta_seconds) }}
            </span>
          </div>
          <p class="mt-1 text-[12px] opacity-90">
            {{
              rescue.message ||
              [
                rescue.worker_name ? `网格员 ${rescue.worker_name}` : '',
                rescue.destination_name ? `前往 ${rescue.destination_name}` : '',
                rescue.remaining_m != null ? `剩 ${formatMeters(rescue.remaining_m)}` : ''
              ]
                .filter(Boolean)
                .join(' · ')
            }}
          </p>
        </section>

        <!-- Active Alert & Direct Actions -->
        <section
          class="rounded-2xl border p-4 shadow-sm"
          :class="
            activeAlert
              ? [ALERT_LEVEL_META[activeAlert.level].panelClass, ALERT_LEVEL_META[activeAlert.level].borderClass, 'border-l-[3px]']
              : 'border-zinc-200/90 bg-white'
          "
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 font-semibold text-zinc-900">
              <AlertOctagon v-if="activeAlert?.level === 3" class="h-4 w-4 text-red-600" />
              <AlertTriangle v-else-if="activeAlert" class="h-4 w-4 text-amber-600" />
              <span v-else class="h-2 w-2 rounded-full bg-emerald-500" />
              <span>{{ activeAlert ? ALERT_LEVEL_META[activeAlert.level].label : '暂无待处理告警' }}</span>
            </div>
            <button
              type="button"
              class="text-[11px] font-medium text-blue-600 hover:underline"
              @click="store.openModal('alerts')"
            >
              详情
            </button>
          </div>

          <ul v-if="activeAlert?.reason?.length" class="mt-2 space-y-0.5 pl-5 text-[12px] text-zinc-800">
            <li v-for="r in activeAlert.reason" :key="r" class="list-disc">{{ formatReason(r) }}</li>
          </ul>
          <p v-else class="mt-1 text-[12px] text-zinc-500">
            偏离路线、停留过久或触发求助时会第一时间提醒。
          </p>

          <div class="mt-3 flex flex-wrap gap-2">
            <ConfirmDialog
              v-if="activeAlert && store.permissions.can_confirm_safe"
              :title="`确认${elder?.name ?? '老人'}已平安？`"
              :description="`确认后将关闭告警 #${activeAlert.alert_id} 并收回网格员临时位置权限。`"
              confirm-text="确认平安"
              tone="success"
              @confirm="store.confirmSafe(activeAlert.alert_id)"
            >
              <template #trigger>
                <AppleButton variant="success" size="sm" :pill="false">
                  <CheckCircle2 class="h-3.5 w-3.5" />
                  <span>确认平安</span>
                </AppleButton>
              </template>
            </ConfirmDialog>

            <AppleButton
              v-if="activeAlert && store.permissions.can_request_assist && !hasOpenTask"
              variant="primary"
              size="sm"
              :pill="false"
              @click="store.requestAssist(activeAlert.alert_id)"
            >
              <UserPlus class="h-3.5 w-3.5" />
              <span>申请协助</span>
            </AppleButton>

            <template v-if="props.demo && store.simState?.playback_enabled && !rescueActive">
              <button
                type="button"
                class="apple-press inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 text-[12px] font-medium text-emerald-800 hover:bg-emerald-100"
                @click="sendQuickAssist"
              >
                <HandHelping class="h-3.5 w-3.5" />
                普通求助
              </button>
              <button
                type="button"
                class="apple-press inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-2.5 text-[12px] font-medium text-rose-800 hover:bg-rose-100"
                @click="sendQuickSos"
              >
                <Siren class="h-3.5 w-3.5" />
                SOS 送医
              </button>
            </template>
          </div>
        </section>

        <!-- Nearby 5km Dynamic Grid Workers -->
        <section class="rounded-2xl border border-zinc-200/90 bg-white p-4 shadow-sm">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <Users class="h-4 w-4 text-teal-600" />
              <span class="font-semibold text-zinc-900">
                5km 周边网格员
                <span class="ml-1 tabular text-teal-700">{{ store.nearbyWorkers.length }}人</span>
              </span>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-zinc-600 hover:bg-zinc-100 disabled:opacity-50"
              :disabled="store.nearbyLoading"
              @click="store.refreshNearbyWorkers(true)"
            >
              <RefreshCw class="h-3 w-3" :class="store.nearbyLoading ? 'animate-spin' : ''" />
              {{ store.nearbySecondsLeft }}s
            </button>
          </div>

          <ul v-if="topWorkers.length" class="mt-2.5 divide-y divide-zinc-100">
            <li
              v-for="w in topWorkers"
              :key="w.user_id"
              class="flex items-center justify-between py-2 text-[12px]"
            >
              <div class="flex items-center gap-2 min-w-0">
                <span
                  class="h-2 w-2 rounded-full shrink-0"
                  :class="w.assigned ? 'bg-amber-500 animate-pulse' : w.on_duty ? 'bg-teal-600' : 'bg-zinc-300'"
                />
                <span class="truncate font-medium text-zinc-800">{{ w.name }}</span>
                <span
                  v-if="w.assigned"
                  class="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800"
                >
                  {{
                    rescue?.phase === 'arrived_hospital'
                      ? '已送医'
                      : rescue?.phase === 'completed_home'
                        ? '已护送'
                        : rescue?.phase === 'escorting_home'
                          ? '护送中'
                          : rescue?.phase === 'taxi_to_hospital'
                            ? '送医中'
                            : '赶往中'
                  }}
                </span>
              </div>
              <span class="tabular font-mono text-[11px] text-zinc-500">
                {{ formatMeters(w.distance_m) }}
              </span>
            </li>
          </ul>
          <p v-else class="mt-2 text-[12px] text-zinc-400">正在同步附近在岗人员...</p>
        </section>

        <!-- Quick Modal Shortcuts -->
        <section class="grid grid-cols-2 gap-2">
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('health')"
          >
            <HeartPulse class="h-4 w-4 text-blue-600" />
            <span>心率与健康</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('corridors')"
          >
            <Route class="h-4 w-4 text-teal-600" />
            <span>行程与走廊</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('places')"
          >
            <MapPin class="h-4 w-4 text-emerald-600" />
            <span>常去地点</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('compare')"
          >
            <Layers class="h-4 w-4 text-amber-600" />
            <span>围栏对比</span>
          </button>
          <button
            type="button"
            class="apple-press col-span-2 flex items-center justify-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2 text-[12px] font-medium text-zinc-700 hover:bg-zinc-50"
            @click="store.openModal('settings')"
          >
            <Settings class="h-3.5 w-3.5 text-zinc-500" />
            <span>底图与系统设置</span>
          </button>
        </section>
      </template>

      <!-- ================= ELDER ROLE (large calm self-care view) ================= -->
      <template v-else-if="role === 'elder'">
        <section
          class="rounded-2xl border p-5 shadow-sm"
          :class="
            activeAlert || rescueActive
              ? 'border-amber-200 bg-amber-50/80'
              : 'border-emerald-200 bg-emerald-50/75'
          "
        >
          <div class="flex items-center gap-2.5 text-[20px] font-semibold text-zinc-900">
            <ShieldCheck v-if="!activeAlert && !rescueActive" class="h-7 w-7 text-emerald-600" />
            <AlertTriangle v-else class="h-7 w-7 text-amber-600" />
            <span>{{ rescueActive ? rescueMeta.label : activeAlert ? '已发出提醒' : '一切正常' }}</span>
          </div>
          <p class="mt-2 text-[15px] leading-relaxed text-zinc-700">
            {{
              rescueActive && rescue?.message
                ? rescue.message
                : activeAlert
                  ? '已通知家人和附近网格员，请安心原地等待。'
                  : `${elder?.name ?? '您好'}，手表正在为您守护日常出行。`
            }}
          </p>
        </section>

        <!-- Big Clear Help Buttons -->
        <section class="grid grid-cols-1 gap-3">
          <button
            type="button"
            class="apple-press flex h-14 w-full items-center justify-center gap-2.5 rounded-2xl bg-red-600 text-[18px] font-semibold text-white shadow-md hover:bg-red-700"
            @click="sendQuickSos"
          >
            <Siren class="h-6 w-6" />
            <span>SOS 紧急求助</span>
          </button>
          <button
            type="button"
            class="apple-press flex h-12 w-full items-center justify-center gap-2 rounded-2xl border border-emerald-300 bg-emerald-50 text-[16px] font-semibold text-emerald-900 hover:bg-emerald-100"
            @click="sendQuickAssist"
          >
            <HandHelping class="h-5 w-5" />
            <span>普通求助（送我回家）</span>
          </button>
        </section>

        <!-- Device Status -->
        <section class="rounded-2xl border border-zinc-200/90 bg-white p-4 shadow-sm">
          <div class="grid grid-cols-2 gap-3 text-[15px]">
            <div class="flex items-center gap-2">
              <BatteryCharging class="h-5 w-5 text-emerald-600" />
              <span class="tabular font-semibold text-zinc-900">
                电量 {{ latest?.battery != null ? `${latest.battery}%` : '--' }}
              </span>
            </div>
            <div class="flex items-center gap-2">
              <Wifi v-if="!latest?.offline" class="h-5 w-5 text-blue-600" />
              <WifiOff v-else class="h-5 w-5 text-zinc-400" />
              <span class="font-semibold text-zinc-900">
                {{ latest?.offline ? '手表离线' : '定位正常' }}
              </span>
            </div>
          </div>
        </section>

        <!-- Who can see my location -->
        <section class="rounded-2xl border border-zinc-200/90 bg-white p-4 shadow-sm space-y-2.5">
          <div class="flex items-center justify-between">
            <h3 class="text-[15px] font-semibold text-zinc-900">谁能看到我的位置</h3>
            <button
              type="button"
              class="text-[13px] font-medium text-blue-600 hover:underline"
              @click="store.openModal('access')"
            >
              管理授权
            </button>
          </div>
          <ul v-if="store.accessList.length" class="divide-y divide-zinc-100 text-[14px]">
            <li
              v-for="item in store.accessList"
              :key="`${item.user_id}-${item.scope}`"
              class="flex items-center justify-between py-2"
            >
              <span class="font-medium text-zinc-900">{{ item.user_name || `#${item.user_id}` }}</span>
              <span class="text-zinc-500">{{ formatScope(item.scope) }}</span>
            </li>
          </ul>
          <p v-else class="text-[14px] text-zinc-400">当前没有对外授权。</p>
        </section>

        <section class="grid grid-cols-2 gap-2">
          <button
            type="button"
            class="apple-press flex items-center justify-center gap-2 rounded-xl border border-zinc-200 bg-white py-3 text-[15px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('health')"
          >
            <HeartPulse class="h-5 w-5 text-blue-600" />
            <span>我的心率</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center justify-center gap-2 rounded-xl border border-zinc-200 bg-white py-3 text-[15px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('settings')"
          >
            <Settings class="h-5 w-5 text-zinc-500" />
            <span>设置</span>
          </button>
        </section>
      </template>

      <!-- ================= ADMIN ROLE (global overview & infrastructure) ================= -->
      <template v-else>
        <!-- Infrastructure Summary -->
        <section class="rounded-2xl border border-zinc-200/90 bg-white p-4 shadow-sm space-y-3">
          <div class="flex items-center justify-between">
            <h3 class="text-[14px] font-semibold text-zinc-900">杭州基础设施</h3>
            <span class="rounded-full bg-zinc-100 px-2 py-0.5 text-[11px] font-medium text-zinc-600">
              PostGIS
            </span>
          </div>
          <div class="grid grid-cols-2 gap-2.5">
            <div class="rounded-xl bg-[#f5f6f8] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-zinc-500">
                <Hospital class="h-3.5 w-3.5 text-rose-500" />
                <span>杭州医院</span>
              </div>
              <div class="tabular mt-1 text-[20px] font-semibold text-zinc-900">
                {{ store.totalHospitalCount }} <span class="text-[12px] font-normal text-zinc-500">家</span>
              </div>
            </div>
            <div class="rounded-xl bg-[#f5f6f8] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-zinc-500">
                <Users class="h-3.5 w-3.5 text-teal-600" />
                <span>网格员</span>
              </div>
              <div class="tabular mt-1 text-[20px] font-semibold text-zinc-900">
                {{ workerStats.onDuty }}<span class="text-[12px] font-normal text-zinc-500"> / {{ workerStats.total }} 在岗</span>
              </div>
            </div>
            <div class="rounded-xl bg-[#f5f6f8] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-zinc-500">
                <AlertTriangle class="h-3.5 w-3.5 text-amber-500" />
                <span>风险区</span>
              </div>
              <div class="tabular mt-1 text-[18px] font-semibold text-zinc-900">
                {{ dangerZoneCount }} <span class="text-[12px] font-normal text-zinc-500">处</span>
              </div>
            </div>
            <div class="rounded-xl bg-[#f5f6f8] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-zinc-500">
                <Compass class="h-3.5 w-3.5 text-blue-600" />
                <span>参考步道</span>
              </div>
              <div class="tabular mt-1 text-[18px] font-semibold text-zinc-900">
                {{ walkwayCount }} <span class="text-[12px] font-normal text-zinc-500">条</span>
              </div>
            </div>
          </div>
          <div class="flex items-center justify-between border-t border-zinc-100 pt-2.5 text-[12px]">
            <span class="inline-flex items-center gap-1.5 text-zinc-600">
              <ClipboardList class="h-3.5 w-3.5 text-zinc-400" />
              活跃协助工单
            </span>
            <span class="tabular font-semibold text-zinc-900">{{ openTaskCount }} 单</span>
          </div>
        </section>

        <!-- All 4 Elders Live Overview -->
        <section class="rounded-2xl border border-zinc-200/90 bg-white p-4 shadow-sm space-y-2.5">
          <div class="flex items-center justify-between">
            <h3 class="text-[14px] font-semibold text-zinc-900">四位老人运行总览</h3>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-[11px] font-medium text-blue-600 hover:underline"
              @click="store.refreshWalkersSummary()"
            >
              <RefreshCw class="h-3 w-3" />
              刷新
            </button>
          </div>
          <div class="divide-y divide-zinc-100">
            <button
              v-for="item in adminWalkers"
              :key="item.elder_id"
              type="button"
              class="flex w-full items-center justify-between gap-2 py-2.5 text-left transition-colors hover:bg-zinc-50 rounded-lg px-1"
              @click="store.focusPerson(item.elder_id)"
            >
              <div class="min-w-0">
                <div class="font-medium text-zinc-900">{{ item.name }}</div>
                <div class="text-[11px] text-zinc-500">
                  {{ item.community }} ·
                  {{
                    item.rescue && item.rescue.phase !== 'none'
                      ? RESCUE_PHASE_META[item.rescue.phase].label
                      : item.status === 'running'
                        ? '回放中'
                        : item.status === 'finished'
                          ? '已结束'
                          : '待机'
                  }}
                </div>
              </div>
              <div class="text-right shrink-0">
                <span
                  class="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                  :class="
                    item.offline
                      ? 'bg-zinc-100 text-zinc-600'
                      : item.active_alert_level === 3
                        ? 'bg-red-100 text-red-700'
                        : item.active_alert_level
                          ? 'bg-amber-100 text-amber-800'
                          : 'bg-emerald-50 text-emerald-700'
                  "
                >
                  {{ item.offline ? '离线' : item.active_alert_level ? `L${item.active_alert_level}` : '正常' }}
                </span>
                <div class="mt-0.5 tabular font-mono text-[10px] text-zinc-400">
                  {{ Math.round((100 * item.current_index) / Math.max(1, item.total_points - 1)) }}%
                </div>
              </div>
            </button>
            <p v-if="!adminWalkers.length" class="py-4 text-center text-[12px] text-zinc-400">
              暂无运行记录
            </p>
          </div>
        </section>

        <!-- Admin Actions -->
        <section class="grid grid-cols-2 gap-2">
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('spatial')"
          >
            <Compass class="h-4 w-4 text-blue-600" />
            <span>空间绘制</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('devices')"
          >
            <Smartphone class="h-4 w-4 text-teal-600" />
            <span>设备绑定</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('users')"
          >
            <UserCog class="h-4 w-4 text-zinc-700" />
            <span>账号管理</span>
          </button>
          <button
            type="button"
            class="apple-press flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-white px-3 py-2.5 text-[12px] font-medium text-zinc-800 hover:bg-zinc-50"
            @click="store.openModal('settings')"
          >
            <Settings class="h-4 w-4 text-zinc-500" />
            <span>系统设置</span>
          </button>
        </section>
      </template>
    </div>

    <!-- Subtle Status Footer -->
    <div class="flex shrink-0 items-center justify-between border-t border-zinc-200/80 bg-white px-4 py-2 text-[11px] text-zinc-500">
      <span class="inline-flex items-center gap-1.5">
        <Activity class="h-3.5 w-3.5" :class="store.sseState === 'open' ? 'text-emerald-600' : 'text-amber-500'" />
        {{ store.sseState === 'open' ? '实时连接正常' : '连接已断开' }}
      </span>
      <span class="font-mono text-[10px] text-zinc-400">
        {{ store.dataMode === 'postgres' ? 'PostGIS' : 'Mock' }}
      </span>
    </div>
  </aside>
</template>
