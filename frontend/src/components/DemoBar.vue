<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Activity,
  CarFront,
  Compass,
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
  WifiOff,
  X
} from 'lucide-vue-next'
import {
  PopoverContent,
  PopoverPortal,
  PopoverRoot,
  PopoverTrigger,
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

const store = usePathGuardStore()
const auto = useDemoAutoStore()
const prefs = usePreferencesStore()

const demoTab = ref<'manual' | 'auto'>('manual')
const autoElderId = ref<number>(store.selectedElderId)
const resetDialogOpen = ref(false)
const pendingAction = ref<(() => void) | null>(null)

watch(
  () => store.selectedElderId,
  (id) => {
    autoElderId.value = id
  }
)

const scenes = ['日常出行', '走错路', '偏离后停留', '沿路徘徊']
const isFamilyPg = computed(() => store.currentRole === 'family' && store.dataMode === 'postgres')
const isAdminPg = computed(() => store.currentRole === 'admin' && store.dataMode === 'postgres')
const canPickScene = computed(() => (isFamilyPg.value || isAdminPg.value) && Boolean(store.simState?.playback_enabled))
const canPickElderInDemo = computed(() => isAdminPg.value && store.elders.length > 1)
const canFleetDemo = computed(() => store.dataMode === 'postgres')
const totalPoints = computed(() => Math.max(1, store.simState?.total_points ?? 1))
const maxIndex = computed(() => Math.max(0, totalPoints.value - 1))
const currentIndex = computed(() => store.simState?.current_index ?? 0)
const sliderModel = computed<number[]>({
  get: () => [Math.min(maxIndex.value, Math.max(0, currentIndex.value))],
  set: (vals) => {
    const idx = vals[0]
    if (typeof idx === 'number') {
      void store.controlSim('seek', { index: idx })
    }
  }
})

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
  { type: 'assist', label: '普通求助', icon: HandHelping, tone: 'border-emerald-200 bg-emerald-50 text-emerald-900 hover:bg-emerald-100' },
  { type: 'sos', label: 'SOS 送医', icon: Siren, tone: 'border-rose-200 bg-rose-50 text-rose-900 hover:bg-rose-100' },
  { type: 'fall', label: '跌倒上报', icon: Activity, tone: 'border-orange-200 bg-orange-50 text-orange-900 hover:bg-orange-100' },
  { type: 'return_corridor', label: '回归走廊', icon: Compass, tone: 'border-sky-200 bg-sky-50 text-sky-900 hover:bg-sky-100' },
  { type: 'drift', label: 'GPS 漂移', icon: SlidersHorizontal, tone: 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100' },
  { type: 'disconnect', label: '断联', icon: WifiOff, tone: 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100' },
  { type: 'reconnect', label: '重连', icon: Wifi, tone: 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100' }
]

const milestones = computed(() => {
  const state = store.simState
  if (!state || !state.scenario) return []
  const list: Array<{ label: string; time: string; index: number }> = []
  const add = (index: number, label: string) => {
    const safeIdx = Math.max(0, Math.min(maxIndex.value, index))
    const time = new Date((8 * 3600 + safeIdx * 10) * 1000).toISOString().slice(11, 19)
    list.push({ index: safeIdx, label, time })
  }
  if (state.first_deviation != null) add(state.first_deviation, '跳至偏离点')
  if (state.scenario === 2) {
    add(maxIndex.value - 36, '停留起点')
    add(maxIndex.value - 5, '滞留告警')
  } else if (state.scenario === 3) {
    add(maxIndex.value - 60, '折返起点')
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

function togglePlay() {
  if (isPlaying.value) {
    void store.controlSim('pause')
  } else if (store.simState?.status === 'paused') {
    void store.controlSim('resume', { speed: prefs.playbackSpeed })
  } else {
    void store.controlSim('start', { speed: prefs.playbackSpeed })
  }
}

function setSpeed(spd: number) {
  prefs.playbackSpeed = spd
  if (isPlaying.value) {
    void store.controlSim('resume', { speed: spd })
  }
}

const { space, arrowRight, arrowLeft } = useMagicKeys()
watch(space, (v) => {
  if (!v || store.activeModal || store.showAll || store.switchingScene) return
  if (document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON'].includes(document.activeElement.tagName)) return
  togglePlay()
})
watch(arrowRight, (v) => {
  if (!v || store.activeModal || store.showAll || store.switchingScene) return
  if (document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return
  void store.controlSim('step')
})
watch(arrowLeft, (v) => {
  if (!v || store.activeModal || store.showAll || store.switchingScene) return
  if (document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return
  runWithConfirm(() => void store.controlSim('seek', { index: Math.max(0, currentIndex.value - 1) }))
})
</script>

<template>
  <div class="absolute left-3.5 top-1/2 z-[520] -translate-y-1/2">
    <PopoverRoot v-model:open="store.demoPanelOpen">
      <PopoverTrigger as-child>
        <button
          type="button"
          class="pg-float-pill apple-press flex items-center gap-2 rounded-full px-3.5 py-2.5 text-[13px] font-medium text-zinc-800 hover:bg-white"
          :class="
            auto.isRunning || isPlaying
              ? 'ring-2 ring-blue-500/30 border-blue-200'
              : ''
          "
          aria-label="打开演示控制面板"
        >
          <span
            class="h-2 w-2 rounded-full shrink-0"
            :class="
              auto.isRunning
                ? 'bg-emerald-500 animate-pulse'
                : isPlaying
                  ? 'bg-blue-500 animate-pulse'
                  : 'bg-zinc-400'
            "
          />
          <span>演示</span>
          <span
            v-if="auto.isRunning"
            class="rounded-full bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700"
          >
            自动
          </span>
        </button>
      </PopoverTrigger>

      <PopoverPortal>
        <PopoverContent
          side="right"
          align="center"
          :side-offset="12"
          aria-label="演示控制台"
          class="pg-popover-anim z-[580] w-[min(90vw,336px)] rounded-2xl border border-slate-200 bg-white p-3.5 shadow-2xl focus:outline-none"
        >
          <div class="flex items-center justify-between pb-2.5">
            <div class="text-[14px] font-semibold text-zinc-900">演示控制</div>
            <button
              type="button"
              class="flex h-7 w-7 items-center justify-center rounded-full text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700"
              aria-label="收起演示面板"
              @click="store.demoPanelOpen = false"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <TabsRoot v-model="demoTab" class="w-full">
            <TabsList
              class="grid w-full grid-cols-2 rounded-xl bg-[#f1f3f5] p-1"
              aria-label="演示模式"
            >
              <TabsTrigger
                value="manual"
                class="rounded-lg py-1.5 text-[12px] font-medium text-zinc-500 transition-all data-[state=active]:bg-white data-[state=active]:text-zinc-900 data-[state=active]:shadow-sm"
              >
                手动模式
              </TabsTrigger>
              <TabsTrigger
                value="auto"
                class="rounded-lg py-1.5 text-[12px] font-medium text-zinc-500 transition-all data-[state=active]:bg-white data-[state=active]:text-zinc-900 data-[state=active]:shadow-sm"
              >
                自动模式
              </TabsTrigger>
            </TabsList>

            <!-- 手动模式 -->
            <TabsContent value="manual" class="mt-3 space-y-3 focus:outline-none">
              <!-- Live Rescue Status Pill -->
              <div
                v-if="activeRescue && rescue"
                class="rounded-xl border px-3 py-2 text-[12px]"
                :class="rescueMeta.badgeClass"
              >
                <div class="flex items-center justify-between gap-2 font-semibold">
                  <span class="inline-flex items-center gap-1.5">
                    <CarFront v-if="rescue.transport === 'taxi'" class="h-3.5 w-3.5" />
                    <span v-else class="h-2 w-2 rounded-full" :class="rescueMeta.dotClass" />
                    {{ rescueMeta.label }}
                  </span>
                  <span v-if="rescue.eta_seconds != null" class="tabular font-mono text-[11px] opacity-85">
                    约 {{ formatEta(rescue.eta_seconds) }}
                  </span>
                </div>
                <p class="mt-0.5 text-[11px] opacity-90">
                  {{
                    rescue.message ||
                    (rescue.destination_name
                      ? `前往 ${rescue.destination_name}${rescue.remaining_m != null ? ` · 剩余 ${formatMeters(rescue.remaining_m)}` : ''}`
                      : rescue.worker_name
                        ? `由 ${rescue.worker_name} 响应`
                        : '')
                  }}
                </p>
              </div>

              <!-- Elder & Scenario (strictly 1 elder for family; picker only for admin demo) -->
              <div v-if="canPickElderInDemo || canPickScene" class="grid grid-cols-2 gap-2">
                <label v-if="canPickElderInDemo" class="block">
                  <span class="mb-1 block text-[11px] text-zinc-500">当前老人</span>
                  <select
                    aria-label="演示老人"
                    :value="store.selectedElderId"
                    :disabled="store.switchingScene"
                    class="w-full rounded-lg border border-zinc-200 bg-white px-2 py-1.5 text-[12px] text-zinc-800 focus:border-blue-500 focus:outline-none"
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

                <label v-if="canPickScene" class="block" :class="!canPickElderInDemo ? 'col-span-2' : ''">
                  <span class="mb-1 block text-[11px] text-zinc-500">出行场景</span>
                  <select
                    aria-label="选择场景"
                    :value="store.simState?.scenario ?? 0"
                    :disabled="store.switchingScene"
                    class="w-full rounded-lg border border-zinc-200 bg-white px-2 py-1.5 text-[12px] text-zinc-800 focus:border-blue-500 focus:outline-none"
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

              <!-- Playback Controls -->
              <div class="rounded-xl border border-zinc-200/90 bg-[#f8f9fb] p-2.5 space-y-2.5">
                <div class="flex items-center gap-1.5">
                  <button
                    type="button"
                    class="apple-press flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-zinc-900 py-1.5 text-[12px] font-medium text-white hover:bg-zinc-800 disabled:opacity-50"
                    :disabled="store.switchingScene || store.showAll"
                    @click="togglePlay"
                  >
                    <component :is="isPlaying ? Pause : Play" class="h-3.5 w-3.5" />
                    {{ isPlaying ? '暂停' : '播放' }}
                  </button>
                  <button
                    type="button"
                    class="flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50 disabled:opacity-50"
                    aria-label="前进十秒"
                    :disabled="store.switchingScene || store.showAll"
                    @click="store.controlSim('step')"
                  >
                    <SkipForward class="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    class="flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50 disabled:opacity-50"
                    aria-label="重置回放至 08:00"
                    :disabled="store.switchingScene"
                    @click="runWithConfirm(() => void store.controlSim('reset'))"
                  >
                    <RotateCcw class="h-3.5 w-3.5" />
                  </button>
                  <select
                    aria-label="播放倍速"
                    :value="prefs.playbackSpeed"
                    class="h-8 rounded-lg border border-zinc-200 bg-white px-1.5 text-[11px] font-medium text-zinc-700"
                    @change="setSpeed(Number(($event.target as HTMLSelectElement).value))"
                  >
                    <option v-for="n in [1, 5, 15, 30, 60]" :key="n" :value="n">{{ n }}×</option>
                  </select>
                </div>

                <!-- Reka UI Slider -->
                <div class="space-y-1">
                  <SliderRoot
                    v-model="sliderModel"
                    :min="0"
                    :max="maxIndex"
                    :step="1"
                    :disabled="store.switchingScene || store.showAll"
                    class="relative flex h-5 w-full touch-none select-none items-center"
                    aria-label="回放进度"
                  >
                    <SliderTrack class="relative h-1.5 grow rounded-full bg-zinc-200">
                      <SliderRange class="absolute h-full rounded-full bg-blue-500" />
                    </SliderTrack>
                    <SliderThumb
                      class="block h-3.5 w-3.5 rounded-full border border-blue-500 bg-white shadow focus:outline-none focus:ring-2 focus:ring-blue-400/40"
                    />
                  </SliderRoot>
                  <div class="flex items-center justify-between text-[11px] text-zinc-500">
                    <time class="tabular font-mono text-zinc-700">
                      {{ store.simState?.sim_time ? formatTimeShort(store.simState.sim_time) : '08:00:00' }}
                    </time>
                    <span class="tabular font-mono">{{ currentIndex }} / {{ maxIndex }}</span>
                  </div>
                </div>

                <!-- Quick milestone jump -->
                <div v-if="milestones.length" class="flex flex-wrap gap-1">
                  <button
                    v-for="m in milestones"
                    :key="m.label"
                    type="button"
                    class="rounded-md border border-zinc-200 bg-white px-2 py-0.5 text-[11px] text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900"
                    :disabled="store.switchingScene || store.showAll"
                    @click="runWithConfirm(() => void store.controlSim('seek', { index: m.index }))"
                  >
                    {{ m.label }}
                  </button>
                </div>
              </div>

              <!-- Signal & Anomaly Buttons -->
              <div>
                <div class="mb-1.5 text-[11px] font-medium text-zinc-500">信号与异常</div>
                <div class="grid grid-cols-2 gap-1.5">
                  <button
                    v-for="item in quickInjections"
                    :key="item.type"
                    type="button"
                    class="apple-press flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[12px] font-medium disabled:opacity-50"
                    :class="[item.tone, item.type === 'reconnect' ? 'col-span-2 justify-center' : '']"
                    :disabled="store.switchingScene || store.showAll"
                    @click="store.injectEvent(item.type)"
                  >
                    <component :is="item.icon" class="h-3.5 w-3.5 shrink-0" />
                    <span class="truncate">{{ item.label }}</span>
                  </button>
                </div>
              </div>
            </TabsContent>

            <!-- 自动模式 -->
            <TabsContent value="auto" class="mt-3 space-y-3 focus:outline-none">
              <!-- Live stage progress card -->
              <div
                v-if="auto.currentStage"
                class="rounded-xl border border-blue-200 bg-blue-50/75 p-3 text-[12px]"
              >
                <div class="flex items-center justify-between">
                  <span class="font-semibold text-blue-950">{{ auto.currentStage.label }}</span>
                  <span class="tabular rounded-full bg-white/80 px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-700">
                    {{ auto.currentStage.index }} / {{ auto.currentStage.total }}
                  </span>
                </div>
                <p class="mt-1 text-[11px] leading-relaxed text-blue-900/80">
                  {{ auto.currentStage.detail }}
                </p>
                <div class="mt-2.5 flex items-center gap-1.5">
                  <button
                    v-if="auto.mode === 'single'"
                    type="button"
                    class="flex-1 rounded-lg border border-blue-200 bg-white py-1 text-[11px] font-medium text-blue-900 hover:bg-blue-50"
                    @click="auto.togglePause()"
                  >
                    {{ auto.paused ? '继续' : '暂停' }}
                  </button>
                  <button
                    type="button"
                    class="flex flex-1 items-center justify-center gap-1 rounded-lg bg-zinc-900 py-1 text-[11px] font-medium text-white hover:bg-zinc-800"
                    @click="auto.mode === 'fleet' ? auto.pauseFleet() : auto.stop()"
                  >
                    <Square class="h-3 w-3" />
                    停止
                  </button>
                </div>
              </div>

              <!-- Single Elder Multi-scenario Sequence -->
              <div class="rounded-xl border border-zinc-200 bg-white p-3 space-y-2.5">
                <div class="flex items-start justify-between gap-2">
                  <div>
                    <div class="text-[13px] font-semibold text-zinc-900">单老人多场景</div>
                    <p class="mt-0.5 text-[11px] leading-relaxed text-zinc-500">
                      日常出行 → 偏离后普通求助(护送回家) → SOS 打车送往最近医院
                    </p>
                  </div>
                </div>
                <div class="flex items-center gap-2">
                  <select
                    v-if="canPickElderInDemo"
                    v-model.number="autoElderId"
                    aria-label="自动演示老人"
                    class="h-8 flex-1 rounded-lg border border-zinc-200 bg-white px-2 text-[12px] text-zinc-800"
                  >
                    <option v-for="e in store.elders" :key="e.elder_id" :value="e.elder_id">
                      {{ e.name }}（{{ e.community }}）
                    </option>
                  </select>
                  <button
                    type="button"
                    class="apple-press flex h-8 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 text-[12px] font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                    :class="!canPickElderInDemo ? 'w-full' : ''"
                    :disabled="store.switchingScene"
                    @click="auto.startSingleSequence(autoElderId)"
                  >
                    <Play class="h-3.5 w-3.5" />
                    开始自动演示
                  </button>
                </div>
              </div>

              <!-- 4-Elder Concurrent Demo -->
              <div
                v-if="canFleetDemo"
                class="rounded-xl border border-zinc-200 bg-white p-3 space-y-2.5"
              >
                <div>
                  <div class="flex items-center gap-1.5 text-[13px] font-semibold text-zinc-900">
                    <Users class="h-4 w-4 text-zinc-600" />
                    四人并发演示
                  </div>
                  <p class="mt-0.5 text-[11px] leading-relaxed text-zinc-500">
                    同时运行 4 位老人：日常、走错路求助、SOS 送医、沿路徘徊，同步显示周边 5km 网格员。
                  </p>
                </div>
                <div class="flex gap-2">
                  <button
                    type="button"
                    class="apple-press flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg bg-zinc-900 px-3 text-[12px] font-medium text-white hover:bg-zinc-800 disabled:opacity-50"
                    :disabled="store.switchingScene"
                    @click="auto.startFleetConcurrent()"
                  >
                    <Play class="h-3.5 w-3.5" />
                    启动四人并发
                  </button>
                  <button
                    type="button"
                    class="h-8 rounded-lg border border-zinc-200 bg-white px-3 text-[12px] font-medium text-zinc-700 hover:bg-zinc-50"
                    @click="auto.pauseFleet()"
                  >
                    全部暂停
                  </button>
                </div>
              </div>
            </TabsContent>
          </TabsRoot>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>

    <ConfirmDialog
      v-model:open="resetDialogOpen"
      title="重置当前回放状态？"
      description="切换场景或跳转进度将重建当前老人的回放、告警及协助记录。"
      confirm-text="继续"
      tone="primary"
      @confirm="executePending"
    />
  </div>
</template>
