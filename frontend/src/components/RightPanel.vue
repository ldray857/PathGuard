<script setup lang="ts">
import { computed, ref, type Component } from 'vue'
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
import { usePathGuardStore, type ModalKey } from '@/stores/pathguard'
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

interface ServiceShortcut {
  key: Exclude<ModalKey, null>
  label: string
  icon: Component
  badge?: string | number | null
  badgeTone?: 'blue' | 'warn' | 'danger'
  spanFull?: boolean
}

const props = defineProps<{
  demo?: boolean
}>()

const store = usePathGuardStore()
const role = computed(() => store.currentRole)
const pg = computed(() => store.dataMode === 'postgres')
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
  const total = features.length
  const onDuty = features.filter((f) => f.properties.on_duty).length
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

const familyServices = computed<ServiceShortcut[]>(() => {
  const items: ServiceShortcut[] = [
    { key: 'health', label: '心率与健康', icon: HeartPulse },
    {
      key: 'alerts',
      label: '告警详情',
      icon: AlertTriangle,
      badge: activeAlert.value ? `L${activeAlert.value.level}` : null,
      badgeTone: activeAlert.value?.level === 3 ? 'danger' : 'warn'
    },
    {
      key: 'tasks',
      label: '协助工单',
      icon: ClipboardList,
      badge: openTaskCount.value || null,
      badgeTone: 'warn'
    }
  ]
  if (store.permissions.can_view_location) {
    if (pg.value) items.push({ key: 'corridors', label: '行程与走廊', icon: Route })
    items.push({ key: 'places', label: '常去地点', icon: MapPin })
    items.push({ key: 'compare', label: '围栏对比', icon: Layers })
  }
  items.push({
    key: 'settings',
    label: '系统设置',
    icon: Settings,
    spanFull: items.length % 2 === 0
  })
  return items
})

const elderServices = computed<ServiceShortcut[]>(() => {
  const items: ServiceShortcut[] = [
    { key: 'health', label: '心率记录', icon: HeartPulse },
    { key: 'access', label: '授权管理', icon: ShieldCheck }
  ]
  if (pg.value) items.push({ key: 'corridors', label: '我的走廊', icon: Route })
  items.push({
    key: 'settings',
    label: '系统设置',
    icon: Settings,
    spanFull: items.length % 2 === 0
  })
  return items
})

const adminServices = computed<ServiceShortcut[]>(() => {
  const items: ServiceShortcut[] = [{ key: 'spatial', label: '空间绘制', icon: Compass }]
  if (pg.value) {
    items.push({ key: 'devices', label: '设备绑定', icon: Smartphone })
    items.push({ key: 'users', label: '账号管理', icon: UserCog })
    items.push({
      key: 'fleet',
      label: '多人总览',
      icon: Users,
      badge: store.walkersSummary.length || store.elders.length || null,
      badgeTone: 'blue'
    })
  }
  items.push({
    key: 'settings',
    label: '系统设置',
    icon: Settings,
    spanFull: items.length % 2 === 0
  })
  return items
})

function badgeClass(tone?: ServiceShortcut['badgeTone'], active?: boolean) {
  if (tone === 'danger') return 'bg-red-50 text-red-700 border border-red-200'
  if (tone === 'warn') return 'bg-amber-50 text-amber-800 border border-amber-200'
  if (active) return 'bg-white text-[#003F88] border border-[#C5D7EE]'
  return 'bg-[#EEF4FB] text-[#003F88] border border-[#D8E1EC]'
}

function progressPercent(index: number, total: number) {
  const denom = Math.max(1, total - 1)
  return Math.min(100, Math.max(0, Math.round((100 * index) / denom)))
}

function assignedWorkerLabel() {
  switch (rescue.value?.phase) {
    case 'arrived_hospital':
      return '已送医'
    case 'completed_home':
      return '已护送'
    case 'escorting_home':
      return '护送中'
    case 'taxi_to_hospital':
      return '送医中'
    case 'waiting_worker':
      return '赶往中'
    default:
      return '已指派'
  }
}

const actionBusy = ref(false)

async function sendQuickAssist() {
  if (actionBusy.value) return
  actionBusy.value = true
  try {
    if (role.value === 'elder' && !store.simState?.playback_enabled) {
      if (activeAlert.value && store.permissions.can_request_assist) {
        await store.requestAssist(activeAlert.value.alert_id)
      } else {
        store.notify('当前未开启模拟回放，紧急情况请点击 SOS 紧急求助', 'info')
      }
      return
    }
    await store.injectEvent('assist')
  } finally {
    actionBusy.value = false
  }
}

async function sendQuickSos() {
  if (actionBusy.value) return
  actionBusy.value = true
  try {
    if (role.value === 'elder' && !store.simState?.playback_enabled) {
      await store.triggerElderDeviceEvent('sos')
      return
    }
    await store.injectEvent('sos')
  } finally {
    actionBusy.value = false
  }
}

async function handleRequestAssist(alertId: number) {
  if (actionBusy.value) return
  actionBusy.value = true
  try {
    await store.requestAssist(alertId)
  } finally {
    actionBusy.value = false
  }
}
</script>

<template>
  <aside
    class="flex h-full w-full flex-col border-l border-[#E2E8F0] bg-white text-[13px] text-[#0F172A] md:w-[360px] md:shrink-0"
    aria-label="实时守护工作台"
  >
    <div class="pg-scroll flex-1 overflow-y-auto divide-y divide-[#E2E8F0]">
      <!-- ================= FAMILY ROLE (strictly 1 own elder) ================= -->
      <template v-if="role === 'family'">
        <!-- Own Elder Status -->
        <section class="px-5 py-4">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <div class="truncate text-[16px] font-semibold tracking-tight text-[#0F172A]">
                {{ elder?.name ?? '未绑定老人' }}
              </div>
              <div class="mt-0.5 flex items-center gap-1 text-[12px] text-[#64748B]">
                <MapPin class="h-3.5 w-3.5 shrink-0" />
                <span class="truncate">{{ elder?.community ?? '--' }}</span>
              </div>
            </div>
            <span
              class="inline-flex shrink-0 items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium"
              :class="
                latest?.offline
                  ? 'border-[#E2E8F0] bg-[#F7F9FC] text-[#64748B]'
                  : 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
              "
            >
              <WifiOff v-if="latest?.offline" class="h-3 w-3" />
              <Wifi v-else class="h-3 w-3" />
              {{ latest?.offline ? '离线' : '在线' }}
            </span>
          </div>

          <div class="mt-4 grid grid-cols-3 divide-x divide-[#E2E8F0] rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] py-2.5 text-[12px]">
            <div class="px-3">
              <div class="text-[11px] text-[#64748B]">电量</div>
              <div class="tabular mt-0.5 font-semibold text-[#0F172A]">
                {{ latest?.battery != null ? `${latest.battery}%` : '--' }}
              </div>
            </div>
            <div class="px-3">
              <div class="text-[11px] text-[#64748B]">路线状态</div>
              <div
                class="mt-0.5 truncate font-semibold"
                :class="store.simState?.in_corridor === false ? 'text-amber-700' : 'text-[#0F172A]'"
              >
                {{ corridorText }}
              </div>
            </div>
            <div class="px-3">
              <div class="text-[11px] text-[#64748B]">最近定位</div>
              <div class="tabular mt-0.5 font-semibold text-[#334155]">
                {{ latest?.last_valid_at ? formatTimeShort(latest.last_valid_at) : '--:--' }}
              </div>
            </div>
          </div>
        </section>

        <!-- Rescue Progress Banner -->
        <section v-if="rescueActive && rescue" class="px-5 py-3.5">
          <div class="rounded-lg border px-3.5 py-3" :class="rescueMeta.badgeClass">
            <div class="flex items-center justify-between gap-2 text-[13px] font-semibold">
              <span class="inline-flex items-center gap-1.5">
                <CarFront v-if="rescue.transport === 'taxi'" class="h-4 w-4" />
                <span v-else class="h-2 w-2 rounded-full animate-pulse" :class="rescueMeta.dotClass" />
                {{ rescueMeta.label }}
              </span>
              <span v-if="rescue.eta_seconds != null" class="tabular text-[11px]">
                {{ formatEta(rescue.eta_seconds) }}
              </span>
            </div>
            <p class="mt-1 text-[12px] leading-relaxed opacity-90">
              {{
                rescue.message ||
                [
                  rescue.worker_name ? `网格员 ${rescue.worker_name}` : '',
                  rescue.destination_name ? `前往 ${rescue.destination_name}` : '',
                  rescue.remaining_m != null ? `剩 ${formatMeters(rescue.remaining_m)}` : ''
                ]
                  .filter(Boolean)
                  .join(' ')
              }}
            </p>
          </div>
        </section>

        <!-- Active Alert & Direct Actions -->
        <section
          class="px-5 py-4"
          :class="
            activeAlert
              ? [ALERT_LEVEL_META[activeAlert.level].panelClass, ALERT_LEVEL_META[activeAlert.level].borderClass, 'border-l-[3px]']
              : ''
          "
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 font-semibold text-[#0F172A]">
              <AlertOctagon v-if="activeAlert?.level === 3" class="h-4 w-4 text-red-600" />
              <AlertTriangle v-else-if="activeAlert" class="h-4 w-4 text-amber-600" />
              <span v-else class="h-2 w-2 rounded-full bg-[#003F88]" aria-hidden="true" />
              <span>{{ activeAlert ? ALERT_LEVEL_META[activeAlert.level].label : '暂无待处理告警' }}</span>
            </div>
            <button
              type="button"
              class="text-[12px] font-medium text-[#003F88] hover:underline"
              @click="store.openModal('alerts')"
            >
              查看详情
            </button>
          </div>

          <ul v-if="activeAlert?.reason?.length" class="mt-2 space-y-0.5 pl-5 text-[12px] text-[#334155]">
            <li v-for="r in activeAlert.reason" :key="r" class="list-disc">{{ formatReason(r) }}</li>
          </ul>
          <p v-else class="mt-1.5 text-[12px] leading-relaxed text-[#64748B]">
            偏离路线、停留过久或触发求助时会第一时间提醒。
          </p>

          <div v-if="activeAlert || (props.demo && store.simState?.playback_enabled && !rescueActive)" class="mt-3 flex flex-wrap gap-2">
            <ConfirmDialog
              v-if="activeAlert && store.permissions.can_confirm_safe"
              :title="`确认${elder?.name ?? '老人'}已平安？`"
              :description="`确认后将关闭告警 #${activeAlert.alert_id} 并收回网格员临时位置权限。`"
              confirm-text="确认平安"
              tone="primary"
              @confirm="store.confirmSafe(activeAlert.alert_id)"
            >
              <template #trigger>
                <AppleButton variant="primary" size="sm" :pill="false" :disabled="actionBusy">
                  <CheckCircle2 class="h-3.5 w-3.5" />
                  <span>确认平安</span>
                </AppleButton>
              </template>
            </ConfirmDialog>

            <AppleButton
              v-if="activeAlert && store.permissions.can_request_assist && !hasOpenTask"
              variant="soft"
              size="sm"
              :pill="false"
              :disabled="actionBusy"
              @click="handleRequestAssist(activeAlert.alert_id)"
            >
              <UserPlus class="h-3.5 w-3.5" />
              <span>申请协助</span>
            </AppleButton>

            <template v-if="props.demo && store.simState?.playback_enabled && !rescueActive">
              <button
                type="button"
                class="apple-press inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#C5D7EE] bg-[#EEF4FB] px-2.5 text-[12px] font-medium text-[#003F88] hover:bg-[#E3EDF9] disabled:opacity-50"
                :disabled="actionBusy"
                @click="sendQuickAssist"
              >
                <HandHelping class="h-3.5 w-3.5" />
                普通求助
              </button>
              <button
                type="button"
                class="apple-press inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-2.5 text-[12px] font-medium text-rose-800 hover:bg-rose-100 disabled:opacity-50"
                :disabled="actionBusy"
                @click="sendQuickSos"
              >
                <Siren class="h-3.5 w-3.5" />
                SOS 送医
              </button>
            </template>
          </div>
        </section>

        <!-- Nearby 5km Dynamic Grid Workers -->
        <section class="px-5 py-4">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <Users class="h-4 w-4 text-[#003F88]" />
              <span class="font-semibold text-[#0F172A]">
                5km 周边网格员
                <span class="ml-1 tabular text-[#003F88]">{{ store.nearbyWorkers.length }} 人</span>
              </span>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-[#64748B] transition-colors hover:bg-[#EEF4FB] hover:text-[#003F88] disabled:opacity-50"
              :disabled="store.nearbyLoading"
              @click="store.refreshNearbyWorkers(true)"
            >
              <RefreshCw class="h-3 w-3" :class="store.nearbyLoading ? 'animate-spin' : ''" />
              {{ store.nearbySecondsLeft }}s
            </button>
          </div>

          <ul v-if="topWorkers.length" class="mt-2.5 divide-y divide-[#F1F5F9]">
            <li
              v-for="w in topWorkers"
              :key="w.user_id"
              class="flex items-center justify-between py-2 text-[12px]"
            >
              <div class="flex min-w-0 items-center gap-2">
                <span
                  class="h-2 w-2 shrink-0 rounded-full"
                  :class="w.assigned ? 'bg-amber-500 animate-pulse' : w.on_duty ? 'bg-[#003F88]' : 'bg-[#CBD5E1]'"
                  aria-hidden="true"
                />
                <span class="truncate font-medium text-[#334155]">{{ w.name }}</span>
                <span
                  v-if="w.assigned"
                  class="shrink-0 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 border border-amber-200"
                >
                  {{ assignedWorkerLabel() }}
                </span>
              </div>
              <span class="tabular shrink-0 text-[11px] text-[#64748B]">
                {{ formatMeters(w.distance_m) }}
              </span>
            </li>
          </ul>
          <p v-else class="mt-2 text-[12px] text-[#64748B]">正在同步附近在岗人员</p>
        </section>

        <!-- Service Workbench Navigation (migrated from top bar) -->
        <section class="px-5 py-4" aria-label="功能服务入口">
          <div class="mb-3 flex items-center justify-between">
            <h2 class="text-[13px] font-semibold text-[#0F172A]">功能服务</h2>
            <span class="text-[11px] text-[#64748B]">{{ familyServices.length }} 项</span>
          </div>
          <nav class="grid grid-cols-2 gap-2" aria-label="家属功能菜单">
            <button
              v-for="item in familyServices"
              :key="item.key"
              type="button"
              class="apple-press flex h-10 items-center justify-between gap-2 rounded-lg border px-3 text-[12px] font-medium transition-colors"
              :class="[
                item.spanFull ? 'col-span-2' : '',
                store.activeModal === item.key
                  ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                  : 'border-[#E2E8F0] bg-white text-[#334155] hover:border-[#C5D7EE] hover:bg-[#F7F9FC] hover:text-[#003F88]'
              ]"
              :aria-pressed="store.activeModal === item.key"
              @click="store.openModal(item.key)"
            >
              <span class="flex min-w-0 items-center gap-2">
                <component
                  :is="item.icon"
                  class="h-4 w-4 shrink-0"
                  :class="store.activeModal === item.key ? 'text-[#003F88]' : 'text-[#64748B]'"
                />
                <span class="truncate">{{ item.label }}</span>
              </span>
              <span
                v-if="item.badge != null"
                class="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold leading-none tabular"
                :class="badgeClass(item.badgeTone, store.activeModal === item.key)"
              >
                {{ item.badge }}
              </span>
            </button>
          </nav>
        </section>
      </template>

      <!-- ================= ELDER ROLE (large calm self-care view) ================= -->
      <template v-else-if="role === 'elder'">
        <section
          class="px-5 py-5"
          :class="
            activeAlert || rescueActive
              ? 'bg-amber-50/70'
              : 'bg-[#EEF4FB]'
          "
        >
          <div class="flex items-center gap-2.5 text-[20px] font-semibold text-[#0F172A]">
            <ShieldCheck v-if="!activeAlert && !rescueActive" class="h-7 w-7 text-[#003F88]" />
            <AlertTriangle v-else class="h-7 w-7 text-amber-600" />
            <span>{{ rescueActive ? rescueMeta.label : activeAlert ? '已发出提醒' : '一切正常' }}</span>
          </div>
          <p class="mt-2 text-[15px] leading-relaxed text-[#334155]">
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
        <section class="space-y-3 px-5 py-4">
          <button
            type="button"
            class="apple-press flex h-14 w-full items-center justify-center gap-2.5 rounded-xl bg-red-600 text-[18px] font-semibold text-white transition-colors hover:bg-red-700 disabled:opacity-50"
            :disabled="actionBusy"
            @click="sendQuickSos"
          >
            <Siren class="h-6 w-6" />
            <span>SOS 紧急求助</span>
          </button>
          <button
            type="button"
            class="apple-press flex h-12 w-full items-center justify-center gap-2 rounded-xl border border-[#C5D7EE] bg-[#EEF4FB] text-[16px] font-semibold text-[#003F88] transition-colors hover:bg-[#E3EDF9] disabled:opacity-50"
            :disabled="actionBusy"
            @click="sendQuickAssist"
          >
            <HandHelping class="h-5 w-5" />
            <span>普通求助（送我回家）</span>
          </button>
        </section>

        <!-- Device Status -->
        <section class="px-5 py-4">
          <div class="grid grid-cols-2 divide-x divide-[#E2E8F0] rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] py-3 text-[15px]">
            <div class="flex items-center justify-center gap-2 px-3">
              <BatteryCharging class="h-5 w-5 text-[#003F88]" />
              <span class="tabular font-semibold text-[#0F172A]">
                电量 {{ latest?.battery != null ? `${latest.battery}%` : '--' }}
              </span>
            </div>
            <div class="flex items-center justify-center gap-2 px-3">
              <Wifi v-if="!latest?.offline" class="h-5 w-5 text-[#003F88]" />
              <WifiOff v-else class="h-5 w-5 text-[#64748B]" />
              <span class="font-semibold text-[#0F172A]">
                {{ latest?.offline ? '手表离线' : '定位正常' }}
              </span>
            </div>
          </div>
        </section>

        <!-- Who can see my location -->
        <section class="px-5 py-4 space-y-2.5">
          <div class="flex items-center justify-between">
            <h3 class="text-[15px] font-semibold text-[#0F172A]">谁能看到我的位置</h3>
            <button
              type="button"
              class="text-[13px] font-medium text-[#003F88] hover:underline"
              @click="store.openModal('access')"
            >
              管理
            </button>
          </div>
          <ul v-if="store.accessList.length" class="divide-y divide-[#F1F5F9] text-[14px]">
            <li
              v-for="item in store.accessList"
              :key="`${item.user_id}-${item.scope}`"
              class="flex items-center justify-between py-2"
            >
              <span class="font-medium text-[#0F172A]">{{ item.user_name || `#${item.user_id}` }}</span>
              <span class="text-[#64748B]">{{ formatScope(item.scope) }}</span>
            </li>
          </ul>
          <p v-else class="text-[14px] text-[#64748B]">当前没有对外授权。</p>
        </section>

        <!-- Elder Service Navigation (migrated from top bar) -->
        <section class="px-5 py-4" aria-label="功能服务入口">
          <h2 class="mb-3 text-[15px] font-semibold text-[#0F172A]">我的服务</h2>
          <nav class="grid grid-cols-2 gap-2.5" aria-label="老人功能菜单">
            <button
              v-for="item in elderServices"
              :key="item.key"
              type="button"
              class="apple-press flex h-12 items-center justify-center gap-2 rounded-lg border px-3 text-[15px] font-medium transition-colors"
              :class="[
                item.spanFull ? 'col-span-2' : '',
                store.activeModal === item.key
                  ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                  : 'border-[#E2E8F0] bg-white text-[#334155] hover:border-[#C5D7EE] hover:bg-[#F7F9FC] hover:text-[#003F88]'
              ]"
              :aria-pressed="store.activeModal === item.key"
              @click="store.openModal(item.key)"
            >
              <component
                :is="item.icon"
                class="h-5 w-5 shrink-0"
                :class="store.activeModal === item.key ? 'text-[#003F88]' : 'text-[#64748B]'"
              />
              <span>{{ item.label }}</span>
            </button>
          </nav>
        </section>
      </template>

      <!-- ================= ADMIN ROLE (global overview & infrastructure) ================= -->
      <template v-else>
        <!-- Infrastructure Summary -->
        <section class="px-5 py-4 space-y-3">
          <div class="flex items-center justify-between">
            <h3 class="text-[14px] font-semibold text-[#0F172A]">杭州基础设施</h3>
            <span class="rounded-md border border-[#E2E8F0] bg-[#F7F9FC] px-2 py-0.5 text-[11px] font-medium text-[#334155]">
              PostGIS
            </span>
          </div>
          <div class="grid grid-cols-2 overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
            <div class="border-b border-r border-[#E2E8F0] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-[#64748B]">
                <Hospital class="h-3.5 w-3.5 text-[#003F88]" />
                <span>杭州医院</span>
              </div>
              <div class="tabular mt-1 text-[20px] font-semibold text-[#0F172A]">
                {{ store.totalHospitalCount }}
                <span class="text-[12px] font-normal text-[#64748B]">家</span>
              </div>
            </div>
            <div class="border-b border-[#E2E8F0] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-[#64748B]">
                <Users class="h-3.5 w-3.5 text-[#003F88]" />
                <span>网格员</span>
              </div>
              <div class="tabular mt-1 text-[20px] font-semibold text-[#0F172A]">
                {{ workerStats.onDuty }}
                <span class="text-[12px] font-normal text-[#64748B]">/ {{ workerStats.total }} 在岗</span>
              </div>
            </div>
            <div class="border-r border-[#E2E8F0] p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-[#64748B]">
                <AlertTriangle class="h-3.5 w-3.5 text-amber-600" />
                <span>风险区</span>
              </div>
              <div class="tabular mt-1 text-[18px] font-semibold text-[#0F172A]">
                {{ dangerZoneCount }}
                <span class="text-[12px] font-normal text-[#64748B]">处</span>
              </div>
            </div>
            <div class="p-3">
              <div class="flex items-center gap-1.5 text-[11px] text-[#64748B]">
                <Compass class="h-3.5 w-3.5 text-[#003F88]" />
                <span>参考步道</span>
              </div>
              <div class="tabular mt-1 text-[18px] font-semibold text-[#0F172A]">
                {{ walkwayCount }}
                <span class="text-[12px] font-normal text-[#64748B]">条</span>
              </div>
            </div>
          </div>
          <div class="flex items-center justify-between text-[12px]">
            <span class="inline-flex items-center gap-1.5 text-[#64748B]">
              <ClipboardList class="h-3.5 w-3.5 text-[#64748B]" />
              活跃协助工单
            </span>
            <span class="tabular font-semibold text-[#0F172A]">{{ openTaskCount }} 单</span>
          </div>
        </section>

        <!-- All 4 Elders Live Overview -->
        <section class="px-5 py-4 space-y-2">
          <div class="flex items-center justify-between">
            <h3 class="text-[14px] font-semibold text-[#0F172A]">四位老人运行总览</h3>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-[12px] font-medium text-[#003F88] hover:underline"
              @click="store.refreshWalkersSummary()"
            >
              <RefreshCw class="h-3 w-3" />
              刷新
            </button>
          </div>
          <div class="divide-y divide-[#F1F5F9]">
            <button
              v-for="item in adminWalkers"
              :key="item.elder_id"
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-md px-1.5 py-2.5 text-left transition-colors hover:bg-[#EEF4FB]"
              @click="store.focusPerson(item.elder_id)"
            >
              <div class="min-w-0">
                <div class="font-medium text-[#0F172A]">{{ item.name }}</div>
                <div class="mt-0.5 flex items-center gap-2 text-[11px] text-[#64748B]">
                  <span>{{ item.community }}</span>
                  <span>
                    {{
                      item.rescue && item.rescue.phase !== 'none'
                        ? RESCUE_PHASE_META[item.rescue.phase].label
                        : item.status === 'running'
                          ? '回放中'
                          : item.status === 'finished'
                            ? '已结束'
                            : '待机'
                    }}
                  </span>
                </div>
              </div>
              <div class="shrink-0 text-right">
                <span
                  class="rounded border px-1.5 py-0.5 text-[10px] font-semibold"
                  :class="
                    item.offline
                      ? 'border-[#E2E8F0] bg-[#F7F9FC] text-[#64748B]'
                      : item.active_alert_level === 3
                        ? 'border-red-200 bg-red-50 text-red-700'
                        : item.active_alert_level
                          ? 'border-amber-200 bg-amber-50 text-amber-800'
                          : 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                  "
                >
                  {{ item.offline ? '离线' : item.active_alert_level ? `L${item.active_alert_level}` : '正常' }}
                </span>
                <div class="mt-0.5 tabular text-[10px] text-[#64748B]">
                  {{ progressPercent(item.current_index, item.total_points) }}%
                </div>
              </div>
            </button>
            <p v-if="!adminWalkers.length" class="py-4 text-center text-[12px] text-[#64748B]">
              暂无运行记录
            </p>
          </div>
        </section>

        <!-- Admin Service Navigation (migrated from top bar) -->
        <section class="px-5 py-4" aria-label="管理工作台入口">
          <div class="mb-3 flex items-center justify-between">
            <h2 class="text-[13px] font-semibold text-[#0F172A]">管理功能</h2>
            <span class="text-[11px] text-[#64748B]">{{ adminServices.length }} 项</span>
          </div>
          <nav class="grid grid-cols-2 gap-2" aria-label="管理员功能菜单">
            <button
              v-for="item in adminServices"
              :key="item.key"
              type="button"
              class="apple-press flex h-10 items-center justify-between gap-2 rounded-lg border px-3 text-[12px] font-medium transition-colors"
              :class="[
                item.spanFull ? 'col-span-2' : '',
                store.activeModal === item.key
                  ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                  : 'border-[#E2E8F0] bg-white text-[#334155] hover:border-[#C5D7EE] hover:bg-[#F7F9FC] hover:text-[#003F88]'
              ]"
              :aria-pressed="store.activeModal === item.key"
              @click="store.openModal(item.key)"
            >
              <span class="flex min-w-0 items-center gap-2">
                <component
                  :is="item.icon"
                  class="h-4 w-4 shrink-0"
                  :class="store.activeModal === item.key ? 'text-[#003F88]' : 'text-[#64748B]'"
                />
                <span class="truncate">{{ item.label }}</span>
              </span>
              <span
                v-if="item.badge != null"
                class="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold leading-none tabular"
                :class="badgeClass(item.badgeTone, store.activeModal === item.key)"
              >
                {{ item.badge }}
              </span>
            </button>
          </nav>
        </section>
      </template>
    </div>

    <!-- Subtle Status Footer -->
    <div class="flex shrink-0 items-center justify-between border-t border-[#E2E8F0] bg-[#F7F9FC] px-5 py-2.5 text-[11px] text-[#64748B]">
      <span class="inline-flex items-center gap-1.5">
        <Activity class="h-3.5 w-3.5" :class="store.sseState === 'open' ? 'text-[#003F88]' : 'text-amber-600'" />
        {{ store.sseState === 'open' ? '实时连接正常' : '连接已断开' }}
      </span>
      <span class="font-medium text-[#64748B]">
        {{ store.dataMode === 'postgres' ? 'PostGIS' : 'Mock' }}
      </span>
    </div>
  </aside>
</template>
