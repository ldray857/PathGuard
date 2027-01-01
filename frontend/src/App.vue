<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  AlertTriangle,
  ClipboardList,
  Compass,
  Crosshair,
  HeartPulse,
  Layers,
  MapPin,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  Route,
  Settings,
  ShieldCheck,
  Smartphone,
  UserCog,
  Users
} from 'lucide-vue-next'
import { login, logout } from './api/client'
import ToastHost from './components/ToastHost.vue'
import AccountSwitcher from './components/AccountSwitcher.vue'
import RightPanel from './components/RightPanel.vue'
import ModalDialog, { type ModalNavItem } from './components/ui/ModalDialog.vue'
import { usePathGuardStore, type ModalKey } from './stores/pathguard'
import { RESCUE_PHASE_META } from './utils/format'
import './styles/workspace.css'

const MapCanvas = defineAsyncComponent(() => import('./components/MapCanvas.vue'))
const DemoBar = defineAsyncComponent(() => import('./components/DemoBar.vue'))
const AlertsTab = defineAsyncComponent(() => import('./components/AlertsTab.vue'))
const TasksTab = defineAsyncComponent(() => import('./components/TasksTab.vue'))
const HealthTab = defineAsyncComponent(() => import('./components/HealthTab.vue'))
const AccessTab = defineAsyncComponent(() => import('./components/AccessTab.vue'))
const ManagementTab = defineAsyncComponent(() => import('./components/ManagementTab.vue'))
const Records = defineAsyncComponent(() => import('./components/Records.vue'))
const SpatialEditor = defineAsyncComponent(() => import('./components/SpatialEditor.vue'))
const SpatialComparisonCard = defineAsyncComponent(
  () => import('./components/map/SpatialComparisonCard.vue')
)
const SettingsModalContent = defineAsyncComponent(
  () => import('./components/SettingsModalContent.vue')
)

const s = usePathGuardStore()
const pg = computed(() => s.dataMode === 'postgres')
const role = computed(() => s.currentRole)
const family = computed(() => role.value === 'family')
const elder = computed(() => role.value === 'elder')
const worker = computed(() => role.value === 'worker')
const admin = computed(() => role.value === 'admin')

const ready = ref(false)
const demo = ref(false)
const loading = ref(true)
const uid = ref<number>()
const credential = ref('')
const error = ref('')
const mobilePanelOpen = ref(false)
const routeEditor = ref<{ load: () => Promise<void> }>()

const canPlay = computed(
  () =>
    demo.value &&
    (admin.value ||
      (Boolean(s.simState?.playback_enabled) &&
        (family.value || elder.value) &&
        s.permissions.can_view_location))
)
const activeElder = computed(() => s.elders.find((e) => e.elder_id === s.selectedElderId))
const openTaskCount = computed(() => s.tasks.filter((t) => !t.end_time).length)

const isPickingOnMap = computed(() => Boolean(s.pickPlaceMode || s.drawPolygon))
const modalVisible = computed({
  get: () => s.activeModal !== null,
  set: (v: boolean) => {
    if (!v) s.closeModal()
  }
})

const topStatusText = computed(() => {
  if (s.rescue && s.rescue.phase !== 'none') return RESCUE_PHASE_META[s.rescue.phase].label
  if (s.activeAlert) return `L${s.activeAlert.level} 告警`
  if (s.effectiveLatestState?.offline) return '离线'
  return elder.value ? '一切正常' : '正常'
})

const navItems = computed<ModalNavItem[]>(() => {
  if (family.value) {
    const items: ModalNavItem[] = [
      { key: 'health', group: '健康', label: '心率与健康', icon: HeartPulse },
      {
        key: 'alerts',
        group: '守护',
        label: '告警详情',
        icon: AlertTriangle,
        badge: s.activeAlert ? `L${s.activeAlert.level}` : null,
        badgeTone: s.activeAlert?.level === 3 ? 'danger' : 'warn'
      },
      {
        key: 'tasks',
        group: '守护',
        label: '协助工单',
        icon: ClipboardList,
        badge: openTaskCount.value || null,
        badgeTone: 'warn'
      }
    ]
    if (s.permissions.can_view_location) {
      if (pg.value) items.push({ key: 'corridors', group: '空间', label: '行程与走廊', icon: Route })
      items.push({ key: 'places', group: '空间', label: '常去地点', icon: MapPin })
      items.push({ key: 'compare', group: '空间', label: '围栏对比', icon: Layers })
    }
    items.push({ key: 'settings', group: '系统', label: '系统设置', icon: Settings })
    return items
  }
  if (elder.value) {
    return [
      { key: 'health', group: '我的守护', label: '心率记录', icon: HeartPulse },
      { key: 'access', group: '我的守护', label: '授权管理', icon: ShieldCheck },
      ...(pg.value ? [{ key: 'corridors', group: '我的守护', label: '我的走廊', icon: Route }] : []),
      { key: 'settings', group: '系统', label: '系统设置', icon: Settings }
    ]
  }
  if (worker.value) {
    return [
      {
        key: 'tasks',
        group: '执勤',
        label: '协助任务',
        icon: ClipboardList,
        badge: openTaskCount.value || null,
        badgeTone: 'warn'
      },
      {
        key: 'alerts',
        group: '执勤',
        label: '告警摘要',
        icon: AlertTriangle,
        badge: s.activeAlert ? `L${s.activeAlert.level}` : null,
        badgeTone: s.activeAlert?.level === 3 ? 'danger' : 'warn'
      },
      ...(pg.value ? [{ key: 'duty', group: '执勤', label: '值班位置', icon: MapPin }] : []),
      { key: 'settings', group: '系统', label: '系统设置', icon: Settings }
    ]
  }
  // admin
  return [
    { key: 'spatial', group: '空间', label: '空间绘制', icon: Compass },
    ...(pg.value
      ? [
          { key: 'devices', group: '管理', label: '设备绑定', icon: Smartphone },
          { key: 'users', group: '管理', label: '账号管理', icon: UserCog },
          {
            key: 'fleet',
            group: '监控',
            label: '多人总览',
            icon: Users,
            badge: s.walkersSummary.length || s.elders.length || null
          }
        ]
      : []),
    { key: 'settings', group: '系统', label: '系统设置', icon: Settings }
  ]
})

const modalMeta = computed(() => {
  const key = s.activeModal
  const elderName = activeElder.value?.name ? `${activeElder.value.name} · ` : ''
  const map: Record<Exclude<ModalKey, null>, { title: string; subtitle: string }> = {
    alerts: {
      title: `${elderName}告警与时间线`,
      subtitle: '查看告警触发原因、处理记录以及周边 5km 网格员响应。'
    },
    tasks: {
      title: '协助工单',
      subtitle: '查看社区网格员接单与护送进度。'
    },
    health: {
      title: `${elderName}心率与健康`,
      subtitle: elder.value ? '查看近期心率趋势并随时发起求助。' : '查看授权范围内的心率变化与异常记录。'
    },
    compare: {
      title: '习惯走廊与圆形围栏对比',
      subtitle: '对比贴合日常路线的习惯走廊与传统圆形电子围栏的面积和判定差异。'
    },
    corridors: {
      title: '行程与习惯走廊',
      subtitle: '管理日常出行路线样本并重算走廊范围。'
    },
    places: {
      title: '常去地点',
      subtitle: '添加住址、菜场、公园等熟悉地点，停留期间不触发陌生滞留告警。'
    },
    access: {
      title: '授权与隐私',
      subtitle: '管理自动协助开关与家属查看范围。'
    },
    duty: {
      title: '值班位置',
      subtitle: '在地图上更新在岗位置。'
    },
    spatial: {
      title: '空间绘制与设施管理',
      subtitle: '维护社区风险区与参考步道，点击选点/绘制时自动收起弹窗操作地图。'
    },
    devices: {
      title: '设备与绑定',
      subtitle: '管理手表设备状态与老人绑定关系。'
    },
    users: {
      title: '账号管理',
      subtitle: '维护家属、老人与管理员账号信息。'
    },
    fleet: {
      title: '四位老人总览',
      subtitle: '点击任意老人可在地图上聚焦查看。'
    },
    settings: {
      title: '系统设置',
      subtitle: '调整默认底图、图层显示与回放倍速偏好。'
    }
  }
  return key ? map[key] : { title: '', subtitle: '' }
})

function resetLayers() {
  const spatial = admin.value
  const onDutyWorker = worker.value
  Object.assign(s.layers, {
    road: false,
    poi: false,
    boundary: false,
    water: false,
    waterway: false,
    corridor: !spatial && !onDutyWorker,
    circularFence: !onDutyWorker && s.activeModal === 'compare',
    familiarPlaces: !onDutyWorker && s.activeModal === 'places',
    dangerZones: true,
    walkways: spatial || onDutyWorker,
    tracks: !spatial && !onDutyWorker,
    workers: spatial || onDutyWorker,
    guidance: onDutyWorker,
    nearbyWorkers: !onDutyWorker,
    nearbyRadius: !onDutyWorker,
    hospitals: true
  })
  s.closeMapPopover()
  s.pickPlaceMode = false
  s.drawPolygon = false
  s.modalPickingHint = ''
}

function progressPercent(index: number, total: number) {
  const denom = Math.max(1, total - 1)
  return Math.min(100, Math.max(0, Math.round((100 * index) / denom)))
}

watch(
  () => s.currentUserId,
  () => {
    s.closeModal()
    s.demoPanelOpen = false
    mobilePanelOpen.value = false
    cancelMapPick()
  }
)
watch([role, () => s.selectedElderId], resetLayers, { immediate: true })
watch(
  () => s.activeModal,
  (v, old) => {
    if (v === 'compare' || old === 'compare') s.layers.circularFence = v === 'compare'
    if (v === 'places') s.layers.familiarPlaces = true
    if (v === 'fleet' && admin.value) void s.refreshWalkersSummary()
    if (v !== null) mobilePanelOpen.value = false
  }
)

watch(
  () => pg.value && demo.value && (admin.value || s.showAll || s.demoPanelOpen),
  (active, _, stop) => {
    if (!active) return
    let pending = false
    async function poll() {
      if (pending || document.hidden) return
      pending = true
      try {
        await s.refreshWalkers()
      } catch {
        // Ignore transient poll errors; next tick will retry
      } finally {
        pending = false
      }
    }
    void poll()
    const id = setInterval(poll, 2000)
    stop(() => clearInterval(id))
  },
  { immediate: true }
)

function cancelMapPick() {
  s.pickPlaceMode = false
  s.drawPolygon = false
  s.modalPickingHint = ''
}

let entering = false
async function enter() {
  if (entering) return
  entering = true
  loading.value = true
  error.value = ''
  try {
    const mode = await fetch('/api/auth/mode')
    if (!mode.ok) throw Error('无法获取服务模式')
    demo.value = (await mode.json()).demo
    if (demo.value) uid.value = 202
    if (!uid.value || (!demo.value && !credential.value)) return
    await login(uid.value, credential.value)
    s.currentUserId = uid.value
    await s.bootstrap()
    if (s.backendError) throw Error(s.backendError)
    ready.value = true
  } catch (e) {
    error.value = e instanceof Error ? e.message : '登录失败'
  } finally {
    credential.value = ''
    loading.value = false
    entering = false
  }
}

function expire() {
  s.cleanup()
  s.demoPanelOpen = false
  mobilePanelOpen.value = false
  cancelMapPick()
  ready.value = false
  error.value = '登录已过期，请重新登录'
}

async function leave() {
  s.cleanup()
  s.demoPanelOpen = false
  mobilePanelOpen.value = false
  cancelMapPick()
  try {
    await logout()
  } finally {
    location.reload()
  }
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && mobilePanelOpen.value && s.activeModal === null) {
    mobilePanelOpen.value = false
  }
}

onMounted(() => {
  window.addEventListener('pg-expired', expire)
  window.addEventListener('keydown', handleKeydown)
  void enter()
})

onUnmounted(() => {
  window.removeEventListener('pg-expired', expire)
  window.removeEventListener('keydown', handleKeydown)
  s.cleanup()
})
</script>

<template>
  <div class="work flex h-[100dvh] w-screen flex-col overflow-hidden bg-white text-[#0F172A]">
    <!-- Login View -->
    <div v-if="!ready" class="flex h-full w-full items-center justify-center bg-[#F7F9FC] p-4">
      <form
        class="sheet login !m-0 !grid !w-[min(368px,92%)] !gap-4 !rounded-xl !border !border-[#E2E8F0] !bg-white !p-7 !shadow-[0_12px_32px_rgba(0,47,104,0.08)]"
        @submit.prevent="enter"
      >
        <div class="flex items-center gap-3">
          <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#003F88] text-white">
            <ShieldCheck :size="22" />
          </div>
          <div>
            <h1 class="text-[19px] font-semibold tracking-tight text-[#0F172A]">知归 PathGuard</h1>
            <p class="mt-0.5 text-[12px] text-[#64748B]">
              {{ loading ? '正在连接守护服务' : demo ? '演示环境连接' : '请输入账号信息登录' }}
            </p>
          </div>
        </div>
        <template v-if="!demo && !loading">
          <label class="text-[12px] font-medium text-[#334155]">
            账号编号
            <input
              v-model.number="uid"
              type="number"
              min="1"
              required
              class="mt-1.5 block w-full rounded-lg border border-[#D8E1EC] bg-white px-3 py-2 text-[13px] text-[#0F172A] focus:border-[#003F88] focus:outline-none focus:ring-2 focus:ring-[#003F88]/20"
            />
          </label>
          <label class="text-[12px] font-medium text-[#334155]">
            登录凭据
            <input
              v-model="credential"
              type="password"
              autocomplete="current-password"
              required
              class="mt-1.5 block w-full rounded-lg border border-[#D8E1EC] bg-white px-3 py-2 text-[13px] text-[#0F172A] focus:border-[#003F88] focus:outline-none focus:ring-2 focus:ring-[#003F88]/20"
            />
          </label>
        </template>
        <p v-if="error" role="alert" class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-800">
          {{ error }}
        </p>
        <button
          v-if="!loading"
          type="submit"
          :disabled="loading"
          class="inline-flex h-10 w-full items-center justify-center rounded-lg bg-[#003F88] px-4 text-[13px] font-medium text-white transition-colors hover:bg-[#003371] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#003F88] disabled:opacity-60"
        >
          {{ demo ? '重新连接' : '登录' }}
        </button>
      </form>
    </div>

    <!-- Persistent Top Bar + Left Map + Persistent Right Panel -->
    <template v-else>
      <header
        class="z-[520] flex h-[52px] shrink-0 items-center justify-between gap-4 border-b border-[#E2E8F0] bg-white px-4 md:px-5"
      >
        <!-- Left: ZJU Blue Brand + Minimal Role Context -->
        <div class="flex min-w-0 items-center gap-3">
          <div class="flex shrink-0 items-center gap-2 text-[#0F172A]">
            <span class="flex h-7 w-7 items-center justify-center rounded-md bg-[#003F88] text-white">
              <ShieldCheck :size="16" />
            </span>
            <span class="text-[15px] font-semibold tracking-tight">知归</span>
            <span class="hidden text-[12px] font-normal text-[#64748B] sm:inline">PathGuard</span>
          </div>

          <span class="hidden h-4 w-px bg-[#E2E8F0] sm:inline-block" aria-hidden="true" />

          <!-- Admin context badge -->
          <span
            v-if="admin"
            class="shrink-0 rounded-md border border-[#C5D7EE] bg-[#EEF4FB] px-2 py-0.5 text-[11px] font-medium text-[#003F88]"
          >
            管理后台
          </span>

          <!-- Worker context badge -->
          <div v-else-if="worker" class="flex min-w-0 items-center gap-2 text-[13px]">
            <span class="shrink-0 rounded-md border border-[#C5D7EE] bg-[#EEF4FB] px-2 py-0.5 text-[11px] font-medium text-[#003F88]">
              网格值班
            </span>
            <span class="hidden truncate text-[12px] text-[#64748B] sm:inline">
              {{ s.currentUser?.community || '社区' }}
            </span>
          </div>

          <!-- Family / Elder active elder status -->
          <div v-else-if="activeElder" class="flex min-w-0 items-center gap-2 text-[13px]">
            <span class="truncate font-medium text-[#0F172A]">{{ activeElder.name }}</span>
            <span class="hidden truncate text-[12px] text-[#64748B] sm:inline">{{ activeElder.community }}</span>
            <span
              class="shrink-0 rounded-md border px-2 py-0.5 text-[11px] font-medium"
              :class="
                s.rescue && s.rescue.phase !== 'none'
                  ? 'border-rose-200 bg-rose-50 text-rose-700'
                  : s.activeAlert
                    ? s.activeAlert.level === 3
                      ? 'border-red-200 bg-red-50 text-red-700'
                      : 'border-amber-200 bg-amber-50 text-amber-800'
                    : s.effectiveLatestState?.offline
                      ? 'border-[#E2E8F0] bg-[#F7F9FC] text-[#64748B]'
                      : 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
              "
            >
              {{ topStatusText }}
            </span>
          </div>
        </div>

        <!-- Right: Reconnect + Mobile Panel Toggle + AccountSwitcher -->
        <div class="flex shrink-0 items-center gap-2">
          <button
            v-if="s.sseState !== 'open'"
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 text-[12px] font-medium text-amber-800 transition-colors hover:bg-amber-100"
            @click="s.bootstrap()"
          >
            <RefreshCw class="h-3.5 w-3.5" />
            <span class="hidden sm:inline">重连</span>
          </button>

          <button
            type="button"
            class="flex h-8 items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[12px] font-medium text-[#334155] transition-colors hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] md:hidden"
            :aria-pressed="mobilePanelOpen"
            @click="mobilePanelOpen = !mobilePanelOpen"
          >
            <PanelRightClose v-if="mobilePanelOpen" class="h-4 w-4" />
            <PanelRightOpen v-else class="h-4 w-4" />
            <span>{{ mobilePanelOpen ? '收起' : '工作台' }}</span>
          </button>

          <AccountSwitcher :demo="demo" side="bottom" @logout="leave" />
        </div>
      </header>

      <!-- Main Body: Live Map (Left Flex-1) + Persistent Right Panel -->
      <div class="relative flex min-h-0 flex-1 overflow-hidden">
        <!-- Map Container: isolated relative context so DemoBar anchors bottom-left inside map -->
        <main class="relative h-full min-w-0 flex-1" :class="{ picking: isPickingOnMap }">
          <MapCanvas :demo="demo" :key="`${role}-${s.selectedElderId}`" @reset="resetLayers" />

          <!-- Bottom-left Demo Trigger & Draggable Panel -->
          <DemoBar v-if="canPlay" />

          <!-- Compact Top Banner While Minimized for Map Picking / Drawing -->
          <div
            v-if="isPickingOnMap"
            class="absolute left-1/2 top-4 z-[600] flex -translate-x-1/2 items-center gap-3 rounded-lg border border-[#C5D7EE] bg-white px-4 py-2 text-[12px] font-medium text-[#0F172A] shadow-[0_6px_20px_rgba(0,47,104,0.12)]"
          >
            <Crosshair class="h-4 w-4 text-[#003F88]" />
            <span>{{ s.modalPickingHint || (s.drawPolygon ? '请在地图上绘制区域边界' : '请在地图上点击目标位置') }}</span>
            <button
              type="button"
              class="rounded-md bg-[#003F88] px-3 py-1 text-[11px] font-medium text-white transition-colors hover:bg-[#003371]"
              @click="cancelMapPick"
            >
              返回窗口
            </button>
          </div>
        </main>

        <!-- Persistent Right Side Panel (Always visible on desktop >= 768px) -->
        <div class="hidden h-full md:flex">
          <RightPanel :demo="demo" />
        </div>

        <!-- Mobile Slide-up Drawer for Right Panel -->
        <div
          v-if="mobilePanelOpen"
          role="dialog"
          aria-label="实时守护工作台抽屉"
          class="fixed inset-x-0 bottom-0 top-[52px] z-[560] flex bg-white md:hidden"
        >
          <RightPanel :demo="demo" />
        </div>
      </div>

      <!-- Centered Frosted-Grey Dual-Column Modal Dialog -->
      <ModalDialog
        v-model:open="modalVisible"
        :minimized="isPickingOnMap"
        :title="modalMeta.title"
        :subtitle="modalMeta.subtitle"
        :active-key="s.activeModal ?? ''"
        :nav-items="navItems"
        @select="(k) => s.openModal(k as Exclude<ModalKey, null>)"
      >
        <template #sidebarFooter>
          <AccountSwitcher :demo="demo" side="top" compact @logout="leave" />
        </template>

        <template v-if="s.activeModal === 'alerts'">
          <AlertsTab />
        </template>
        <template v-else-if="s.activeModal === 'tasks'">
          <TasksTab :demo="canPlay" />
        </template>
        <template v-else-if="s.activeModal === 'health'">
          <HealthTab />
        </template>
        <template v-else-if="s.activeModal === 'compare'">
          <SpatialComparisonCard />
        </template>
        <template v-else-if="s.activeModal === 'corridors'">
          <Records ref="routeEditor" mode="corridors" />
          <ManagementTab class="mt-5" @review="routeEditor?.load()" />
        </template>
        <template v-else-if="s.activeModal === 'places'">
          <AccessTab mode="places" />
        </template>
        <template v-else-if="s.activeModal === 'access'">
          <AccessTab mode="access" />
        </template>
        <template v-else-if="s.activeModal === 'duty'">
          <ManagementTab />
        </template>
        <template v-else-if="s.activeModal === 'spatial'">
          <SpatialEditor
            v-if="pg"
            @pick-start="
              () => {
                s.pickPlaceMode = true
                s.modalPickingHint = '请在地图上点击或绘制空间范围'
              }
            "
            @pick-end="cancelMapPick"
          />
          <p v-else class="rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-5 text-[13px] text-[#64748B]">
            模拟模式仅展示公共地图，编辑空间设施需要连接 PostgreSQL。
          </p>
        </template>
        <template v-else-if="s.activeModal === 'devices'">
          <ManagementTab devices-only />
          <Records class="mt-5" mode="bindings" />
        </template>
        <template v-else-if="s.activeModal === 'users'">
          <Records mode="users" />
        </template>
        <template v-else-if="s.activeModal === 'fleet'">
          <div class="space-y-3">
            <div class="flex items-center justify-between text-[12px] text-[#64748B]">
              <span>点击任意老人可切换视角并回到地图</span>
            </div>
            <div class="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white divide-y divide-[#E2E8F0]">
              <button
                v-for="w in s.walkersSummary"
                :key="w.elder_id"
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-[13px] transition-colors hover:bg-[#EEF4FB]"
                @click="
                  () => {
                    s.showAll = false
                    s.closeModal()
                    s.focusPerson(w.elder_id)
                  }
                "
              >
                <div>
                  <div class="font-medium text-[#0F172A]">{{ w.name }}</div>
                  <div class="mt-0.5 text-[12px] text-[#64748B]">
                    {{ w.community }}
                    <span v-if="demo" class="ml-2">
                      {{
                        w.offline
                          ? '离线'
                          : w.status === 'running'
                            ? '运行中'
                            : w.status === 'finished'
                              ? '已结束'
                              : '已暂停'
                      }}
                    </span>
                    <span v-else class="ml-2">
                      {{ w.bound && w.device_id ? `已绑定设备 #${w.device_id}` : '未绑定设备' }}
                    </span>
                  </div>
                </div>
                <div class="text-right">
                  <template v-if="demo">
                    <span
                      class="rounded-md border px-2 py-0.5 text-[11px] font-medium"
                      :class="
                        w.offline
                          ? 'border-[#E2E8F0] bg-[#F7F9FC] text-[#64748B]'
                          : w.active_alert_level === 3
                            ? 'border-red-200 bg-red-50 text-red-700'
                            : w.active_alert_level
                              ? 'border-amber-200 bg-amber-50 text-amber-800'
                              : 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                      "
                    >
                      {{ w.offline ? '离线' : w.active_alert_level ? `L${w.active_alert_level}` : '正常' }}
                    </span>
                    <div class="mt-0.5 tabular text-[11px] text-[#64748B]">
                      {{ progressPercent(w.current_index, w.total_points) }}%
                    </div>
                  </template>
                  <span
                    v-else
                    class="rounded-md border px-2 py-0.5 text-[11px] font-medium"
                    :class="
                      w.bound && w.device_status === 'online'
                        ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                        : 'border-[#E2E8F0] bg-[#F7F9FC] text-[#64748B]'
                    "
                  >
                    {{
                      !w.bound
                        ? '未绑定'
                        : w.device_status === 'online'
                          ? '在线'
                          : w.device_status === 'maintenance'
                            ? '检修中'
                            : w.device_status === 'offline'
                              ? '离线'
                              : '未启用'
                    }}
                  </span>
                </div>
              </button>
              <p v-if="!s.walkersSummary.length" class="px-4 py-6 text-center text-[12px] text-[#64748B]">
                暂无并发行程数据。
              </p>
            </div>
          </div>
        </template>
        <template v-else-if="s.activeModal === 'settings'">
          <SettingsModalContent />
        </template>
      </ModalDialog>

      <ToastHost />
    </template>
  </div>
</template>
