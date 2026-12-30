<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Activity,
  CarFront,
  ChevronDown,
  ChevronUp,
  Compass,
  GripHorizontal,
  HandHelping,
  Pause,
  Play,
  RotateCcw,
  Siren,
  SkipForward,
  SlidersHorizontal,
  Square,
  Users,
  Wifi,
  WifiOff
} from 'lucide-vue-next'
import {
  SliderRange,
  SliderRoot,
  SliderThumb,
  SliderTrack,
  TabsContent,
  TabsList,
  TabsRoot,
  TabsTrigger
} from 'reka-ui'
import { useMagicKeys } from '@vueuse/core'
import type { InjectionType } from '@/types/api'
import { usePathGuardStore } from '@/stores/pathguard'
import { useDemoAutoStore } from '@/stores/demoAuto'
import { usePreferencesStore } from '@/stores/preferences'
import { formatEta, formatMeters, formatTimeShort, RESCUE_PHASE_META } from '@/utils/format'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

const PANEL_MARGIN = 12
const HEADER_SAFE_TOP = 60
const TRIGGER_GAP = 12

const store = usePathGuardStore()
const auto = useDemoAutoStore()
const prefs = usePreferencesStore()

// 独立显式受控展开状态：仅由左下角「演示」按钮切换（或切换登录账号时重置），
// 绝不会因点击地图、按 Esc、切换场景、打开/关闭其他弹窗而自动收回。
const isOpen = ref(false)
const demoTab = ref<'manual' | 'auto'>('manual')
const autoElderId = ref<number>(store.selectedElderId)
const resetDialogOpen = ref(false)
const pendingAction = ref<(() => void) | null>(null)

// 触发按钮、浮动面板与拖拽状态
const triggerRef = ref<HTMLButtonElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
const headerRef = ref<HTMLElement | null>(null)
const gripBtnRef = ref<HTMLButtonElement | null>(null)

const position = ref({ x: PANEL_MARGIN, y: HEADER_SAFE_TOP })
const hasPlaced = ref(false)
const isPositioned = ref(false)
const isDragging = ref(false)
const dragAnnouncement = ref('')

let activePointerId: number | null = null
let dragStartPointer = { x: 0, y: 0 }
let dragStartPos = { x: 0, y: 0 }
let didMoveDuringDrag = false
let resizeObserver: ResizeObserver | null = null
let announceDelayTimer: number | null = null
let announceClearTimer: number | null = null
const isScrubbing = ref(false)
const scrubValue = ref<number | null>(null)
const isActionBusy = ref(false)

watch(
  () => store.selectedElderId,
  (id) => {
    autoElderId.value = id
    isScrubbing.value = false
    scrubValue.value = null
  }
)

watch(
  () => store.currentUserId,
  () => {
    isOpen.value = false
    store.demoPanelOpen = false
    hasPlaced.value = false
    isPositioned.value = false
    resetDialogOpen.value = false
    pendingAction.value = null
    isScrubbing.value = false
    scrubValue.value = null
    isActionBusy.value = false
  }
)

function clampPosition(x: number, y: number): { x: number; y: number } {
  const vw = window.innerWidth
  const vh = window.innerHeight
  const rect = panelRef.value?.getBoundingClientRect()
  const width = rect?.width || Math.min(428, vw - 32)
  const height = rect?.height || Math.min(Math.round(vh * 0.72), 580)

  const maxX = Math.max(PANEL_MARGIN, vw - width - PANEL_MARGIN)
  const minY = height + HEADER_SAFE_TOP + PANEL_MARGIN <= vh ? HEADER_SAFE_TOP : PANEL_MARGIN
  const maxY = Math.max(minY, vh - height - PANEL_MARGIN)

  return {
    x: Math.round(Math.min(maxX, Math.max(PANEL_MARGIN, x))),
    y: Math.round(Math.min(maxY, Math.max(minY, y)))
  }
}

function placeAboveTrigger() {
  const triggerRect = triggerRef.value?.getBoundingClientRect()
  const panelRect = panelRef.value?.getBoundingClientRect()
  const panelHeight = panelRect?.height || 520

  const desiredX = triggerRect ? triggerRect.left : 20
  const desiredY = triggerRect
    ? triggerRect.top - panelHeight - TRIGGER_GAP
    : window.innerHeight - panelHeight - 80

  position.value = clampPosition(desiredX, desiredY)
  hasPlaced.value = true
  isPositioned.value = true
}

function reClamp() {
  if (!isOpen.value || !hasPlaced.value) return
  position.value = clampPosition(position.value.x, position.value.y)
}

function announce(text: string) {
  dragAnnouncement.value = ''
  if (announceDelayTimer !== null) window.clearTimeout(announceDelayTimer)
  if (announceClearTimer !== null) window.clearTimeout(announceClearTimer)
  announceDelayTimer = window.setTimeout(() => {
    dragAnnouncement.value = text
    announceDelayTimer = null
  }, 10)
  announceClearTimer = window.setTimeout(() => {
    dragAnnouncement.value = ''
    announceClearTimer = null
  }, 1200)
}

function togglePanel() {
  const next = !isOpen.value
  isOpen.value = next
  // 单向同步给 store，仅用于 App.vue 判断是否轮询 walkersSummary
  store.demoPanelOpen = next
}

watch(isOpen, async (open) => {
  if (open) {
    isPositioned.value = false
    await nextTick()
    if (!hasPlaced.value) {
      placeAboveTrigger()
    } else {
      position.value = clampPosition(position.value.x, position.value.y)
      isPositioned.value = true
    }
    if (panelRef.value) {
      resizeObserver?.disconnect()
      resizeObserver = new ResizeObserver(() => {
        reClamp()
      })
      resizeObserver.observe(panelRef.value)
    }
  } else {
    resizeObserver?.disconnect()
    resizeObserver = null
    isScrubbing.value = false
    scrubValue.value = null
    finishDrag()
  }
})

watch(demoTab, async () => {
  if (!isOpen.value) return
  await nextTick()
  reClamp()
})

function onHandlePointerDown(event: PointerEvent) {
  if (event.button !== 0) return
  const target = event.target as HTMLElement | null
  const interactive = target?.closest('button, input, select, textarea, a')
  if (interactive && interactive !== gripBtnRef.value) return

  const header = headerRef.value
  if (!header) return

  activePointerId = event.pointerId
  dragStartPointer = { x: event.clientX, y: event.clientY }
  dragStartPos = { x: position.value.x, y: position.value.y }
  didMoveDuringDrag = false
  isDragging.value = true
  header.setPointerCapture(event.pointerId)
}

function onHandlePointerMove(event: PointerEvent) {
  if (!isDragging.value || activePointerId !== event.pointerId) return
  const dx = event.clientX - dragStartPointer.x
  const dy = event.clientY - dragStartPointer.y
  if (Math.abs(dx) > 2 || Math.abs(dy) > 2) didMoveDuringDrag = true
  position.value = clampPosition(dragStartPos.x + dx, dragStartPos.y + dy)
}

function finishDrag(event?: PointerEvent) {
  if (!isDragging.value) return
  if (event && activePointerId !== null && event.pointerId !== activePointerId) return
  const header = headerRef.value
  if (header && activePointerId !== null && header.hasPointerCapture(activePointerId)) {
    try {
      header.releasePointerCapture(activePointerId)
    } catch {
      // 忽略已释放的 pointer capture
    }
  }
  const moved = didMoveDuringDrag
  isDragging.value = false
  activePointerId = null
  didMoveDuringDrag = false
  if (moved) {
    announce('演示控制台已移动')
  }
}

function onHandleKeydown(event: KeyboardEvent) {
  const step = event.shiftKey ? 40 : 16
  let dx = 0
  let dy = 0
  let direction = ''
  if (event.key === 'ArrowLeft') {
    dx = -step
    direction = '向左'
  } else if (event.key === 'ArrowRight') {
    dx = step
    direction = '向右'
  } else if (event.key === 'ArrowUp') {
    dy = -step
    direction = '向上'
  } else if (event.key === 'ArrowDown') {
    dy = step
    direction = '向下'
  } else {
    return
  }
  event.preventDefault()
  event.stopPropagation()
  position.value = clampPosition(position.value.x + dx, position.value.y + dy)
  announce(`演示控制台已${direction}移动`)
}

function onWindowResize() {
  reClamp()
}

function onWindowBlur() {
  finishDrag()
  if (isScrubbing.value) {
    isScrubbing.value = false
    scrubValue.value = null
  }
}

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  window.addEventListener('blur', onWindowBlur)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
  window.removeEventListener('blur', onWindowBlur)
  resizeObserver?.disconnect()
  if (announceDelayTimer !== null) window.clearTimeout(announceDelayTimer)
  if (announceClearTimer !== null) window.clearTimeout(announceClearTimer)
  finishDrag()
})

const scenes = ['日常出行', '走错路', '偏离后停留', '沿路徘徊']
const isFamilyPg = computed(() => store.currentRole === 'family' && store.dataMode === 'postgres')
const isAdminPg = computed(() => store.currentRole === 'admin' && store.dataMode === 'postgres')
const canPickScene = computed(
  () => (isFamilyPg.value || isAdminPg.value) && Boolean(store.simState?.playback_enabled)
)
const canPickElderInDemo = computed(() => isAdminPg.value && store.elders.length > 1)
const canFleetDemo = computed(() => store.dataMode === 'postgres')
const totalPoints = computed(() => Math.max(1, store.simState?.total_points ?? 1))
const maxIndex = computed(() => Math.max(0, totalPoints.value - 1))
const currentIndex = computed(() => store.simState?.current_index ?? 0)
const sliderValue = computed<number[]>(() => {
  const raw = isScrubbing.value && scrubValue.value !== null ? scrubValue.value : currentIndex.value
  return [Math.min(maxIndex.value, Math.max(0, raw))]
})

function onSliderUpdate(vals: number[] | undefined) {
  const idx = vals?.[0]
  if (typeof idx !== 'number' || !Number.isFinite(idx)) return
  isScrubbing.value = true
  scrubValue.value = Math.min(maxIndex.value, Math.max(0, Math.round(idx)))
}

async function onSliderCommit(vals: number[]) {
  const idx = vals[0]
  isScrubbing.value = false
  scrubValue.value = null
  if (typeof idx !== 'number' || !Number.isFinite(idx)) return
  const clamped = Math.min(maxIndex.value, Math.max(0, Math.round(idx)))
  await runSimAction(() => store.controlSim('seek', { index: clamped }))
}

const isPlaying = computed(
  () => store.simState?.status === 'running' || store.simState?.status === 'playing'
)
const rescue = computed(() => store.rescue)
const activeRescue = computed(() => rescue.value && rescue.value.phase !== 'none')

const rescueMeta = computed(() =>
  rescue.value ? RESCUE_PHASE_META[rescue.value.phase] : RESCUE_PHASE_META.none
)

const quickInjections: Array<{
  type: InjectionType
  label: string
  icon: unknown
  tone: string
}> = [
  {
    type: 'assist',
    label: '普通求助',
    icon: HandHelping,
    tone: 'border-[#9FBEE3] bg-[#E3EDF9] text-[#002F6C] hover:bg-[#D5E5F6] hover:border-[#003F88]'
  },
  {
    type: 'sos',
    label: 'SOS 送医',
    icon: Siren,
    tone: 'border-rose-200 bg-rose-50 text-rose-900 hover:bg-rose-100 hover:border-rose-300'
  },
  {
    type: 'fall',
    label: '跌倒上报',
    icon: Activity,
    tone: 'border-orange-200 bg-orange-50 text-orange-900 hover:bg-orange-100 hover:border-orange-300'
  },
  {
    type: 'return_corridor',
    label: '回归走廊',
    icon: Compass,
    tone: 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88] hover:bg-[#E3EDF9] hover:border-[#9FBEE3]'
  },
  {
    type: 'drift',
    label: 'GPS 漂移',
    icon: SlidersHorizontal,
    tone: 'border-[#D8E1EC] bg-[#F7F9FC] text-[#334155] hover:bg-[#EEF2F7] hover:border-[#CBD5E1]'
  },
  {
    type: 'disconnect',
    label: '断联',
    icon: WifiOff,
    tone: 'border-[#D8E1EC] bg-[#F7F9FC] text-[#334155] hover:bg-[#EEF2F7] hover:border-[#CBD5E1]'
  },
  {
    type: 'reconnect',
    label: '重连',
    icon: Wifi,
    tone: 'border-[#D8E1EC] bg-white text-[#0F172A] hover:bg-[#EEF4FB] hover:border-[#C5D7EE] hover:text-[#003F88]'
  }
]

const milestones = computed(() => {
  const state = store.simState
  if (!state || !state.scenario) return []
  const list: Array<{ label: string; time: string; index: number }> = []
  const seenIndices = new Set<number>()
  const add = (index: number, label: string) => {
    if (!Number.isFinite(index)) return
    const safeIdx = Math.max(0, Math.min(maxIndex.value, Math.round(index)))
    if (seenIndices.has(safeIdx)) return
    seenIndices.add(safeIdx)
    const time = new Date((8 * 3600 + safeIdx * 10) * 1000).toISOString().slice(11, 19)
    list.push({ index: safeIdx, label, time })
  }
  if (state.first_deviation != null && Number.isFinite(state.first_deviation)) {
    add(state.first_deviation, '跳至偏离点')
  }
  if (state.scenario === 2) {
    if (maxIndex.value >= 36) add(maxIndex.value - 36, '停留起点')
    if (maxIndex.value >= 5) add(maxIndex.value - 5, '滞留告警')
  } else if (state.scenario === 3) {
    if (maxIndex.value >= 60) add(maxIndex.value - 60, '折返起点')
    add(maxIndex.value, '徘徊告警')
  } else {
    add(maxIndex.value, '偏离终点')
  }
  return list
})

function runWithConfirm(fn: () => void) {
  if (!store.activeAlert) {
    fn()
    return
  }
  pendingAction.value = fn
  resetDialogOpen.value = true
}

function executePending() {
  const fn = pendingAction.value
  pendingAction.value = null
  fn?.()
}

async function runSimAction(fn: () => Promise<unknown>) {
  if (isActionBusy.value) return
  isActionBusy.value = true
  try {
    await fn()
  } finally {
    isActionBusy.value = false
  }
}

function togglePlay() {
  if (isPlaying.value) {
    void runSimAction(() => store.controlSim('pause'))
  } else if (store.simState?.status === 'paused') {
    void runSimAction(() => store.controlSim('resume', { speed: prefs.playbackSpeed }))
  } else {
    void runSimAction(() => store.controlSim('start', { speed: prefs.playbackSpeed }))
  }
}

function setSpeed(spd: number) {
  prefs.playbackSpeed = spd
  if (isPlaying.value) {
    void runSimAction(() => store.controlSim('resume', { speed: spd }))
  }
}

function shouldIgnoreShortcut(): boolean {
  if (
    store.activeModal ||
    store.showAll ||
    store.switchingScene ||
    resetDialogOpen.value ||
    isDragging.value ||
    isScrubbing.value
  ) {
    return true
  }
  const active = document.activeElement as HTMLElement | null
  if (!active) return false
  if (panelRef.value?.contains(active)) return true
  if (active.isContentEditable) return true
  const role = active.getAttribute('role')
  if (role && ['slider', 'tab', 'menuitem', 'option', 'combobox', 'textbox'].includes(role)) {
    return true
  }
  return ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON'].includes(active.tagName)
}

const { space, arrowRight, arrowLeft, control, meta, alt } = useMagicKeys()
const hasModifier = computed(() => Boolean(control.value || meta.value || alt.value))
watch(space, (v) => {
  if (!v || hasModifier.value || shouldIgnoreShortcut()) return
  togglePlay()
})
watch(arrowRight, (v) => {
  if (!v || hasModifier.value || shouldIgnoreShortcut()) return
  void runSimAction(() => store.controlSim('step'))
})
watch(arrowLeft, (v) => {
  if (!v || hasModifier.value || shouldIgnoreShortcut()) return
  runWithConfirm(() => void runSimAction(() => store.controlSim('seek', { index: Math.max(0, currentIndex.value - 1) })))
})
</script>

<template>
  <!-- 地图左下角固定「演示」触发按钮：唯一开关，展开态为醒目浙大蓝实心底白字 -->
  <div class="absolute bottom-5 left-5 z-[520]">
    <button
      ref="triggerRef"
      type="button"
      data-testid="demo-trigger"
      :aria-expanded="isOpen"
      :aria-controls="isOpen ? 'pg-demo-console-panel' : undefined"
      :aria-label="isOpen ? '收起演示控制面板' : '打开演示控制面板'"
      :title="isOpen ? '点击收起演示控制台' : '点击打开演示控制台'"
      class="apple-press flex h-11 items-center gap-2.5 rounded-xl border px-4 text-[14px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#003F88]"
      :class="
        isOpen
          ? 'border-[#002F6C] bg-[#003F88] text-white shadow-[0_6px_18px_rgba(0,63,136,0.28)] hover:bg-[#003371]'
          : auto.isRunning || isPlaying
            ? 'border-[#C5D7EE] bg-white text-[#003F88] shadow-[0_4px_14px_rgba(15,23,42,0.1)] ring-2 ring-[#003F88]/15 hover:bg-[#EEF4FB]'
            : 'border-[#D8E1EC] bg-white text-[#0F172A] shadow-[0_4px_14px_rgba(15,23,42,0.1)] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88]'
      "
      @pointerdown.stop
      @mousedown.stop
      @click.stop="togglePanel"
    >
      <span
        class="h-2 w-2 shrink-0 rounded-full"
        :class="
          isOpen
            ? auto.isRunning || isPlaying
              ? 'bg-white animate-pulse'
              : 'bg-white/85'
            : auto.isRunning || isPlaying
              ? 'bg-[#003F88] animate-pulse'
              : 'bg-slate-400'
        "
      />
      <span>演示</span>
      <span
        v-if="auto.isRunning"
        class="rounded px-1.5 py-0.5 text-[11px] font-semibold leading-none"
        :class="isOpen ? 'bg-white/20 text-white' : 'bg-[#EEF4FB] text-[#003F88] border border-[#C5D7EE]'"
      >
        自动
      </span>
      <ChevronDown v-if="isOpen" class="h-4 w-4 shrink-0 text-white/90" aria-hidden="true" />
      <ChevronUp v-else class="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
    </button>
  </div>

  <!-- 可自由拖动的非模态控制台面板：Teleport 到 body，仅由左下角「演示」按钮控制显隐 -->
  <Teleport to="body">
    <section
      v-if="isOpen"
      id="pg-demo-console-panel"
      ref="panelRef"
      data-testid="demo-panel"
      role="region"
      aria-label="演示控制台"
      class="fixed left-0 top-0 z-[580] flex max-h-[min(82vh,760px)] w-[min(428px,calc(100vw-32px))] flex-col overflow-hidden rounded-xl border border-[#D8E1EC] bg-white shadow-[0_14px_38px_rgba(15,23,42,0.14),0_2px_6px_rgba(15,23,42,0.06)]"
      :class="[
        isPositioned ? 'visible' : 'invisible',
        isDragging ? 'will-change-transform' : ''
      ]"
      :style="{ transform: `translate3d(${position.x}px, ${position.y}px, 0)` }"
      @pointerdown.stop
      @mousedown.stop
      @dblclick.stop
      @wheel.stop
      @click.stop
    >
      <!-- 屏幕阅读器移动反馈 -->
      <div class="sr-only" aria-live="polite">{{ dragAnnouncement }}</div>

      <!-- 顶部拖拽标题栏（无关闭叉号，仅可通过左下角「演示」按钮收起） -->
      <header
        ref="headerRef"
        data-testid="demo-drag-handle"
        class="pg-demo-drag-handle flex shrink-0 items-center justify-between gap-3 border-b border-[#E2E8F0] bg-[#F7F9FC] px-4 py-3"
        :class="isDragging ? 'is-dragging' : ''"
        @pointerdown="onHandlePointerDown"
        @pointermove="onHandlePointerMove"
        @pointerup="finishDrag"
        @pointercancel="finishDrag"
        @lostpointercapture="finishDrag()"
      >
        <div class="flex min-w-0 items-center gap-2.5">
          <button
            ref="gripBtnRef"
            type="button"
            aria-label="拖动演示控制台，可使用方向键微调位置"
            title="拖动移动面板，或聚焦后按方向键微调"
            class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-[#D8E1EC] bg-white text-[#64748B] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#003F88]"
            @keydown="onHandleKeydown"
          >
            <GripHorizontal class="h-4 w-4" aria-hidden="true" />
          </button>
          <div class="min-w-0">
            <h2 class="truncate text-[15px] font-semibold leading-tight text-[#0F172A]">
              演示控制台
            </h2>
            <p class="mt-0.5 truncate text-[12px] leading-tight text-[#64748B]">
              拖动标题栏调整位置，再次点击左下角「演示」收起
            </p>
          </div>
        </div>

        <span
          class="shrink-0 rounded-md border px-2 py-1 text-[11px] font-semibold leading-none"
          :class="
            auto.isRunning
              ? 'border-[#003F88] bg-[#003F88] text-white'
              : isPlaying
                ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#003F88]'
                : 'border-[#E2E8F0] bg-white text-[#64748B]'
          "
        >
          {{ auto.isRunning ? '自动中' : isPlaying ? '播放中' : '已就绪' }}
        </span>
      </header>

      <!-- 内容区：内部平滑滚动 -->
      <div class="pg-scroll min-h-0 flex-1 overflow-y-auto px-4 py-3.5">
        <TabsRoot v-model="demoTab" class="w-full">
          <TabsList
            class="grid w-full grid-cols-2 gap-1 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-1"
            aria-label="演示模式"
          >
            <TabsTrigger
              value="manual"
              data-testid="demo-tab-manual"
              class="h-8 rounded-md text-[13px] font-medium text-[#64748B] transition-colors hover:text-[#0F172A] data-[state=active]:bg-[#003F88] data-[state=active]:font-semibold data-[state=active]:text-white data-[state=active]:shadow-sm"
            >
              手动模式
            </TabsTrigger>
            <TabsTrigger
              value="auto"
              data-testid="demo-tab-auto"
              class="h-8 rounded-md text-[13px] font-medium text-[#64748B] transition-colors hover:text-[#0F172A] data-[state=active]:bg-[#003F88] data-[state=active]:font-semibold data-[state=active]:text-white data-[state=active]:shadow-sm"
            >
              自动模式
            </TabsTrigger>
          </TabsList>

          <!-- 手动模式 -->
          <TabsContent value="manual" class="mt-3.5 space-y-3.5 focus:outline-none">
            <!-- 实时救援状态条 -->
            <div
              v-if="activeRescue && rescue"
              class="rounded-lg border px-3.5 py-2.5 text-[13px]"
              :class="rescueMeta.badgeClass"
            >
              <div class="flex items-center justify-between gap-2 font-semibold">
                <span class="inline-flex items-center gap-1.5">
                  <CarFront v-if="rescue.transport === 'taxi'" class="h-4 w-4" />
                  <span v-else class="h-2 w-2 rounded-full" :class="rescueMeta.dotClass" />
                  {{ rescueMeta.label }}
                </span>
                <span v-if="rescue.eta_seconds != null" class="tabular font-mono text-[12px] opacity-85">
                  约 {{ formatEta(rescue.eta_seconds) }}
                </span>
              </div>
              <p class="mt-1 text-[12px] leading-relaxed opacity-90">
                {{
                  rescue.message ||
                  (rescue.destination_name
                    ? `前往 ${rescue.destination_name}${rescue.remaining_m != null ? `，剩余 ${formatMeters(rescue.remaining_m)}` : ''}`
                    : rescue.worker_name
                      ? `由 ${rescue.worker_name} 响应`
                      : '')
                }}
              </p>
            </div>

            <!-- 场景与对象选择 -->
            <section v-if="canPickElderInDemo || canPickScene" class="space-y-2.5">
              <h3 class="text-[12px] font-semibold text-[#334155]">场景选择</h3>
              <div class="grid grid-cols-2 gap-3">
                <label v-if="canPickElderInDemo" class="block">
                  <span class="mb-1.5 block text-[12px] text-[#64748B]">当前老人</span>
                  <select
                    data-testid="demo-elder-select"
                    aria-label="演示老人"
                    :value="store.selectedElderId"
                    :disabled="store.switchingScene"
                    class="h-10 w-full rounded-lg border border-[#D8E1EC] bg-white px-3 text-[13px] text-[#0F172A] transition-colors hover:border-[#9FBEE3] focus:border-[#003F88] focus:outline-none focus:ring-2 focus:ring-[#003F88]/20 disabled:opacity-50"
                    @change="
                      (ev) => {
                        const v = Number((ev.target as HTMLSelectElement).value)
                        void store.focusPerson(v)
                      }
                    "
                  >
                    <option v-for="e in store.elders" :key="e.elder_id" :value="e.elder_id">
                      {{ e.name }}
                    </option>
                  </select>
                </label>

                <label
                  v-if="canPickScene"
                  class="block"
                  :class="!canPickElderInDemo ? 'col-span-2' : ''"
                >
                  <span class="mb-1.5 block text-[12px] text-[#64748B]">出行场景</span>
                  <select
                    data-testid="demo-scene-select"
                    aria-label="选择场景"
                    :value="store.simState?.scenario ?? 0"
                    :disabled="store.switchingScene"
                    class="h-10 w-full rounded-lg border border-[#D8E1EC] bg-white px-3 text-[13px] text-[#0F172A] transition-colors hover:border-[#9FBEE3] focus:border-[#003F88] focus:outline-none focus:ring-2 focus:ring-[#003F88]/20 disabled:opacity-50"
                    @change="
                      (ev) => {
                        const el = ev.target as HTMLSelectElement
                        const nextScene = Number(el.value)
                        el.value = String(store.simState?.scenario ?? 0)
                        runWithConfirm(() => void store.chooseScene(store.selectedElderId, nextScene))
                      }
                    "
                  >
                    <option v-for="(label, idx) in scenes" :key="idx" :value="idx">{{ label }}</option>
                  </select>
                </label>
              </div>
            </section>

            <!-- 播放与进度时间轴 -->
            <section class="space-y-2.5 border-t border-[#E2E8F0] pt-3.5">
              <div class="flex items-center justify-between">
                <h3 class="text-[12px] font-semibold text-[#334155]">播放与进度时间轴</h3>
                <time class="tabular font-mono text-[12px] font-medium text-[#003F88]">
                  {{ store.simState?.sim_time ? formatTimeShort(store.simState.sim_time) : '08:00:00' }}
                </time>
              </div>

              <div class="flex items-center gap-2">
                <button
                  type="button"
                  data-testid="demo-play-toggle"
                  class="apple-press flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-[#003F88] px-4 text-[13px] font-semibold text-white hover:bg-[#003371] disabled:opacity-50"
                  :disabled="store.switchingScene || store.showAll"
                  @click="togglePlay"
                >
                  <component :is="isPlaying ? Pause : Play" class="h-4 w-4" aria-hidden="true" />
                  <span>{{ isPlaying ? '暂停' : '播放' }}</span>
                </button>
                <button
                  type="button"
                  data-testid="demo-step-btn"
                  class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-[#D8E1EC] bg-white text-[#334155] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] disabled:opacity-50"
                  aria-label="前进十秒"
                  title="前进十秒"
                  :disabled="store.switchingScene || store.showAll || isActionBusy"
                  @click="runSimAction(() => store.controlSim('step'))"
                >
                  <SkipForward class="h-4 w-4" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  data-testid="demo-reset-btn"
                  class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-[#D8E1EC] bg-white text-[#334155] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] disabled:opacity-50"
                  aria-label="重置回放至 08:00"
                  title="重置回放至 08:00"
                  :disabled="store.switchingScene"
                  @click="runWithConfirm(() => void store.controlSim('reset'))"
                >
                  <RotateCcw class="h-4 w-4" aria-hidden="true" />
                </button>
                <select
                  data-testid="demo-speed-select"
                  aria-label="播放倍速"
                  :value="prefs.playbackSpeed"
                  class="h-10 rounded-lg border border-[#D8E1EC] bg-white px-2.5 text-[13px] font-medium text-[#0F172A] hover:border-[#9FBEE3] focus:border-[#003F88] focus:outline-none focus:ring-2 focus:ring-[#003F88]/20"
                  @change="setSpeed(Number(($event.target as HTMLSelectElement).value))"
                >
                  <option v-for="n in [1, 5, 15, 30, 60]" :key="n" :value="n">{{ n }}×</option>
                </select>
              </div>

              <!-- 进度滑块 -->
              <div class="rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-3.5 py-2">
                <SliderRoot
                  :model-value="sliderValue"
                  data-testid="demo-progress-slider"
                  :min="0"
                  :max="maxIndex"
                  :step="1"
                  :disabled="store.switchingScene || store.showAll || maxIndex <= 0"
                  class="relative flex h-6 w-full touch-none select-none items-center"
                  aria-label="回放进度"
                  @update:model-value="onSliderUpdate"
                  @value-commit="onSliderCommit"
                >
                  <SliderTrack class="relative h-2 grow rounded-full bg-[#DCE5F1]">
                    <SliderRange class="absolute h-full rounded-full bg-[#003F88]" />
                  </SliderTrack>
                  <SliderThumb
                    class="block h-4 w-4 rounded-full border-2 border-[#003F88] bg-white shadow-sm focus:outline-none focus:ring-2 focus:ring-[#003F88]/30"
                  />
                </SliderRoot>
                <div class="mt-1 flex items-center justify-between text-[12px] text-[#64748B]">
                  <span>轨迹采样点</span>
                  <span class="tabular font-mono font-medium text-[#334155]">
                    {{ sliderValue[0] }} / {{ maxIndex }}
                  </span>
                </div>
              </div>

              <!-- 快速跳转点 -->
              <div v-if="milestones.length" data-testid="demo-milestones" class="space-y-2">
                <div class="text-[12px] text-[#64748B]">快速跳转点</div>
                <div class="flex flex-wrap gap-2">
                  <button
                    v-for="m in milestones"
                    :key="m.label"
                    type="button"
                    class="apple-press inline-flex h-8 items-center gap-1.5 rounded-md border border-[#C5D7EE] bg-[#EEF4FB] px-3 text-[12px] font-medium text-[#003F88] hover:border-[#003F88] hover:bg-[#E3EDF9] disabled:opacity-50"
                    :disabled="store.switchingScene || store.showAll"
                    @click="runWithConfirm(() => void store.controlSim('seek', { index: m.index }))"
                  >
                    <span>{{ m.label }}</span>
                    <span class="tabular font-mono text-[11px] opacity-75">{{ m.time }}</span>
                  </button>
                </div>
              </div>
            </section>

            <!-- 异常事件模拟 -->
            <section class="space-y-2 border-t border-[#E2E8F0] pt-3.5">
              <h3 class="text-[12px] font-semibold text-[#334155]">异常事件模拟</h3>
              <div class="grid grid-cols-2 gap-2">
                <button
                  v-for="item in quickInjections"
                  :key="item.type"
                  type="button"
                  :data-testid="`demo-inject-${item.type}`"
                  class="apple-press flex h-9 items-center gap-2 rounded-lg border px-3 text-[13px] font-medium disabled:opacity-50"
                  :class="[item.tone, item.type === 'reconnect' ? 'col-span-2 justify-center' : '']"
                  :disabled="store.switchingScene || store.showAll || isActionBusy"
                  @click="void runSimAction(() => store.injectEvent(item.type))"
                >
                  <component :is="item.icon" class="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span class="truncate">{{ item.label }}</span>
                </button>
              </div>
            </section>
          </TabsContent>

          <!-- 自动模式 -->
          <TabsContent value="auto" class="mt-4 space-y-4 focus:outline-none">
            <!-- 当前自动演示阶段状态 -->
            <div
              v-if="auto.currentStage"
              class="rounded-lg border border-[#C5D7EE] bg-[#EEF4FB] p-3.5 text-[13px]"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="font-semibold text-[#002F6C]">{{ auto.currentStage.label }}</span>
                <span
                  class="tabular rounded-md border border-[#C5D7EE] bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-[#003F88]"
                >
                  {{ auto.currentStage.index }} / {{ auto.currentStage.total }}
                </span>
              </div>
              <p class="mt-1.5 text-[12px] leading-relaxed text-[#334155]">
                {{ auto.currentStage.detail }}
              </p>
              <div class="mt-3 flex items-center gap-2">
                <button
                  v-if="auto.mode === 'single'"
                  type="button"
                  class="h-9 flex-1 rounded-lg border border-[#C5D7EE] bg-white text-[13px] font-medium text-[#003F88] hover:bg-[#E3EDF9]"
                  @click="auto.togglePause()"
                >
                  {{ auto.paused ? '继续' : '暂停' }}
                </button>
                <button
                  type="button"
                  class="flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[#0F172A] text-[13px] font-medium text-white hover:bg-[#1E293B]"
                  @click="auto.mode === 'fleet' ? auto.pauseFleet() : auto.stop()"
                >
                  <Square class="h-3.5 w-3.5" aria-hidden="true" />
                  <span>停止</span>
                </button>
              </div>
            </div>

            <!-- 单老人多场景自动演示 -->
            <section class="space-y-3 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-4">
              <div>
                <h3 class="text-[14px] font-semibold text-[#0F172A]">单老人多场景</h3>
                <p class="mt-1 text-[12px] leading-relaxed text-[#64748B]">
                  依次演示日常出行、偏离后普通求助（护送回家）、SOS 打车送往最近医院。
                </p>
              </div>
              <div class="flex flex-col gap-2.5 sm:flex-row sm:items-center">
                <select
                  v-if="canPickElderInDemo"
                  v-model.number="autoElderId"
                  aria-label="自动演示老人"
                  class="h-10 flex-1 rounded-lg border border-[#D8E1EC] bg-white px-3 text-[13px] text-[#0F172A] focus:border-[#003F88] focus:outline-none focus:ring-2 focus:ring-[#003F88]/20"
                >
                  <option v-for="e in store.elders" :key="e.elder_id" :value="e.elder_id">
                    {{ e.name }}（{{ e.community }}）
                  </option>
                </select>
                <button
                  type="button"
                  data-testid="demo-auto-single-btn"
                  class="apple-press flex h-10 shrink-0 items-center justify-center gap-2 rounded-lg bg-[#003F88] px-4 text-[13px] font-semibold text-white hover:bg-[#003371] disabled:opacity-50"
                  :class="!canPickElderInDemo ? 'w-full' : ''"
                  :disabled="store.switchingScene"
                  @click="auto.startSingleSequence(autoElderId)"
                >
                  <Play class="h-4 w-4" aria-hidden="true" />
                  <span>开始自动演示</span>
                </button>
              </div>
            </section>

            <!-- 四人并发演示 -->
            <section
              v-if="canFleetDemo"
              class="space-y-3 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-4"
            >
              <div>
                <h3 class="flex items-center gap-2 text-[14px] font-semibold text-[#0F172A]">
                  <Users class="h-4 w-4 text-[#003F88]" aria-hidden="true" />
                  <span>四人并发演示</span>
                </h3>
                <p class="mt-1 text-[12px] leading-relaxed text-[#64748B]">
                  同时运行 4 位老人：日常出行、走错路求助、SOS 送医、沿路徘徊，同步展示周边 5km 网格员响应。
                </p>
              </div>
              <div class="flex gap-2.5">
                <button
                  type="button"
                  data-testid="demo-auto-fleet-btn"
                  class="apple-press flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-[#002F6C] px-4 text-[13px] font-semibold text-white hover:bg-[#002454] disabled:opacity-50"
                  :disabled="store.switchingScene"
                  @click="auto.startFleetConcurrent()"
                >
                  <Play class="h-4 w-4" aria-hidden="true" />
                  <span>启动四人并发</span>
                </button>
                <button
                  type="button"
                  data-testid="demo-auto-fleet-pause-btn"
                  class="h-10 rounded-lg border border-[#D8E1EC] bg-white px-4 text-[13px] font-medium text-[#334155] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88]"
                  @click="auto.pauseFleet()"
                >
                  全部暂停
                </button>
              </div>
            </section>
          </TabsContent>
        </TabsRoot>
      </div>
    </section>
  </Teleport>

  <ConfirmDialog
    v-model:open="resetDialogOpen"
    title="重置当前回放状态？"
    description="切换场景或跳转进度将重建当前老人的回放、告警及协助记录。"
    confirm-text="继续"
    tone="primary"
    @confirm="executePending"
  />
</template>

<style scoped>
.pg-demo-drag-handle {
  cursor: grab;
  touch-action: none;
  -webkit-user-select: none;
  user-select: none;
}

.pg-demo-drag-handle.is-dragging {
  cursor: grabbing;
}
</style>
