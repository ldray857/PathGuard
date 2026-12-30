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
  // admin
  return [
    { key: 'spatial', group: '空间', label: '空间绘制', icon: Compass },
    ...(pg.value
      ? [
          { key: 'devices', group: '管理', label: '设备绑定', icon: Smartphone },
          { key: 'users', group: '管理', label: '账号管理', icon: UserCog },
          { key: 'fleet', group: '监控', label: '多人总览', icon: Users, badge: s.walkersSummary.length || 4 }
        ]
      : []),
    { key: 'settings', group: '系统', label: '系统设置', icon: Settings }
  ]
})

const topNavButtons = computed(() => {
  if (family.value) return navItems.value.filter((i) => ['health', 'corridors', 'places', 'compare', 'settings'].includes(i.key))
  if (elder.value) return navItems.value.filter((i) => ['health', 'access', 'settings'].includes(i.key))
  return navItems.value.filter((i) => ['spatial', 'devices', 'users', 'settings'].includes(i.key))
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
  Object.assign(s.layers, {
    road: false,
    poi: false,
    boundary: false,
    water: false,
    waterway: false,
    corridor: !spatial,
    circularFence: s.activeModal === 'compare',
    familiarPlaces: s.activeModal === 'places',
    dangerZones: true,
    walkways: spatial,
    tracks: !spatial,
    workers: spatial,
    guidance: false,
    nearbyWorkers: true,
    nearbyRadius: true,
    hospitals: true
  })
  s.closeMapPopover()
  s.pickPlaceMode = false
  s.drawPolygon = false
  s.modalPickingHint = ''
}

watch(
  () => s.currentUserId,
  () => {
    s.closeModal()
    s.demoPanelOpen = false
    mobilePanelOpen.value = false
  }
)
watch([role, () => s.selectedElderId], resetLayers, { immediate: true })
watch(
  () => s.activeModal,
  (v, old) => {
    if (v === 'compare' || old === 'compare') s.layers.circularFence = v === 'compare'
    if (v === 'places') s.layers.familiarPlaces = true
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

async function enter() {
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
  }
}

function expire() {
  s.cleanup()
  ready.value = false
  error.value = '登录已过期，请重新登录'
}

async function leave() {
  s.cleanup()
  try {
    await logout()
  } finally {
    location.reload()
  }
}

onMounted(() => {
  window.addEventListener('pg-expired', expire)
  void enter()
})

onUnmounted(() => {
  window.removeEventListener('pg-expired', expire)
  s.cleanup()
})
</script>

<template>
  <div class="work flex h-[100dvh] w-screen flex-col overflow-hidden bg-[#edf2f6]">
    <!-- Login View -->
    <div v-if="!ready" class="flex h-full w-full items-center justify-center bg-[#edf2f6] p-4">
      <form class="sheet login" @submit.prevent="enter">
        <div class="flex items-center gap-2.5">
          <ShieldCheck :size="28" class="text-blue-600" />
          <h1 class="text-[20px] font-semibold text-zinc-900">知归 · {{ loading ? '连接中' : '登录' }}</h1>
        </div>
        <template v-if="!demo && !loading">
          <label>
            账号编号
            <input v-model.number="uid" type="number" min="1" required />
          </label>
          <label>
            登录凭据
            <input v-model="credential" type="password" autocomplete="current-password" required />
          </label>
        </template>
        <p v-if="error" role="alert">{{ error }}</p>
        <button v-if="!loading" class="primary">{{ demo ? '重新连接' : '登录' }}</button>
      </form>
    </div>

    <!-- Persistent Top Bar + Left Map + Persistent Right Panel -->
    <template v-else>
      <header
        class="z-[520] flex h-[52px] shrink-0 items-center justify-between gap-3 border-b border-zinc-200/90 bg-white px-3.5 md:px-5"
      >
        <!-- Left: Brand + Role Context -->
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="flex items-center gap-1.5 text-[16px] font-semibold text-zinc-900 shrink-0">
            <ShieldCheck :size="20" class="text-blue-600" />
            <span>知归</span>
          </div>

          <span class="hidden h-4 w-px bg-zinc-200 sm:inline-block" />

          <!-- Admin badge -->
          <span
            v-if="admin"
            class="rounded-full bg-zinc-900 px-2.5 py-0.5 text-[11px] font-medium text-white shrink-0"
          >
            管理后台
          </span>

          <!-- Family / Elder strictly 1 own elder pill -->
          <div v-else-if="activeElder" class="flex items-center gap-1.5 min-w-0 text-[13px]">
            <span class="truncate font-medium text-zinc-900">{{ activeElder.name }}</span>
            <span class="hidden text-zinc-400 sm:inline">·</span>
            <span class="hidden text-[12px] text-zinc-500 sm:inline">{{ activeElder.community }}</span>
            <span
              class="ml-1 shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium"
              :class="
                s.rescue && s.rescue.phase !== 'none'
                  ? 'bg-rose-50 text-rose-700'
                  : s.activeAlert
                    ? 'bg-amber-50 text-amber-800'
                    : s.effectiveLatestState?.offline
                      ? 'bg-zinc-100 text-zinc-600'
                      : 'bg-emerald-50 text-emerald-700'
              "
            >
              {{ topStatusText }}
            </span>
          </div>
        </div>

        <!-- Center: Concise Modal Triggers (tailored per role) -->
        <nav class="hidden items-center gap-1 lg:flex" aria-label="功能弹窗导航">
          <button
            v-for="item in topNavButtons"
            :key="item.key"
            type="button"
            class="apple-press flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[13px] font-medium transition-colors"
            :class="
              s.activeModal === item.key
                ? 'bg-zinc-100 text-zinc-900'
                : 'text-zinc-600 hover:bg-zinc-50 hover:text-zinc-900'
            "
            @click="s.openModal(item.key as Exclude<ModalKey, null>)"
          >
            <component :is="item.icon" class="h-3.5 w-3.5" />
            <span>{{ item.label }}</span>
          </button>
        </nav>

        <!-- Right: Reconnect + Mobile Panel Toggle + AccountSwitcher -->
        <div class="flex items-center gap-2 shrink-0">
          <button
            v-if="s.sseState !== 'open'"
            type="button"
            class="inline-flex h-8 items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 text-[12px] font-medium text-amber-800"
            @click="s.bootstrap()"
          >
            <RefreshCw class="h-3.5 w-3.5" />
            <span class="hidden sm:inline">重连</span>
          </button>

          <button
            type="button"
            class="flex h-8 items-center gap-1 rounded-lg border border-zinc-200 bg-white px-2.5 text-[12px] font-medium text-zinc-700 md:hidden"
            :aria-pressed="mobilePanelOpen"
            @click="mobilePanelOpen = !mobilePanelOpen"
          >
            <PanelRightClose v-if="mobilePanelOpen" class="h-4 w-4" />
            <PanelRightOpen v-else class="h-4 w-4" />
            <span>{{ mobilePanelOpen ? '收起' : '面板' }}</span>
          </button>

          <AccountSwitcher :demo="demo" side="bottom" @logout="leave" />
        </div>
      </header>

      <!-- Main Body: Live Map (Left Flex-1) + Persistent Right Panel (356px) -->
      <div class="relative flex min-h-0 flex-1 overflow-hidden">
        <!-- Map Container (NO right-panel overlap) -->
        <main class="relative min-w-0 flex-1 h-full" :class="{ picking: isPickingOnMap }">
          <MapCanvas :demo="demo" :key="`${role}-${s.selectedElderId}`" @reset="resetLayers" />

          <!-- Left-side Demo Trigger Button -->
          <DemoBar v-if="canPlay" />

          <!-- Compact Top Banner While Minimized for Map Picking / Drawing -->
          <div
            v-if="isPickingOnMap"
            class="pg-float-pill absolute left-1/2 top-4 z-[600] flex -translate-x-1/2 items-center gap-3 rounded-full px-4 py-2 text-[12px] font-medium text-zinc-900"
          >
            <Crosshair class="h-4 w-4 text-blue-600" />
            <span>{{ s.modalPickingHint || (s.drawPolygon ? '请在地图上绘制区域边界' : '请在地图上点击目标位置') }}</span>
            <button
              type="button"
              class="rounded-full bg-zinc-900 px-3 py-1 text-[11px] font-medium text-white hover:bg-zinc-800"
              @click="cancelMapPick"
            >
              返回窗口
            </button>
          </div>
        </main>

        <!-- Persistent Right Side Panel (Always visible on desktop >= 768px) -->
        <div
          class="hidden h-full md:flex"
        >
          <RightPanel :demo="demo" />
        </div>

        <!-- Mobile Slide-up Drawer for Right Panel -->
        <div
          v-if="mobilePanelOpen"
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
          <p v-else class="rounded-xl border border-zinc-200 p-5 text-[13px] text-zinc-500">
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
            <div class="flex items-center justify-between text-[12px] text-zinc-500">
              <span>点击任意老人可切换视角并回到地图</span>
            </div>
            <div class="pg-group-list overflow-hidden">
              <button
                v-for="w in s.walkersSummary"
                :key="w.elder_id"
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-[13px] hover:bg-zinc-50"
                @click="
                  () => {
                    s.showAll = false
                    s.closeModal()
                    s.focusPerson(w.elder_id)
                  }
                "
              >
                <div>
                  <div class="font-medium text-zinc-900">{{ w.name }}</div>
                  <div class="text-[12px] text-zinc-500">
                    {{ w.community }} ·
                    {{
                      w.offline
                        ? '离线'
                        : w.status === 'running'
                          ? '运行中'
                          : w.status === 'finished'
                            ? '已结束'
                            : '已暂停'
                    }}
                  </div>
                </div>
                <div class="text-right">
                  <span
                    class="rounded-full px-2 py-0.5 text-[11px] font-medium"
                    :class="
                      w.offline
                        ? 'bg-zinc-100 text-zinc-600'
                        : w.active_alert_level === 3
                          ? 'bg-red-100 text-red-700'
                          : w.active_alert_level
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-50 text-emerald-700'
                    "
                  >
                    {{ w.offline ? '离线' : w.active_alert_level ? `L${w.active_alert_level}` : '正常' }}
                  </span>
                  <div class="mt-0.5 tabular font-mono text-[11px] text-zinc-400">
                    {{ Math.round((100 * w.current_index) / Math.max(1, w.total_points - 1)) }}%
                  </div>
                </div>
              </button>
              <p v-if="!s.walkersSummary.length" class="px-4 py-6 text-center text-[12px] text-zinc-400">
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
