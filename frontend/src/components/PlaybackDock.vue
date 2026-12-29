<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useDraggable } from '@vueuse/core'
import { SliderRange, SliderRoot, SliderThumb, SliderTrack } from 'reka-ui'
import {
  ChevronDown,
  ChevronUp,
  GripHorizontal,
  Pause,
  Play,
  RotateCcw,
  SkipForward
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import { formatTimeShort } from '@/utils/format'
import SegmentedControl, { type SegmentOption } from '@/components/ui/SegmentedControl.vue'
import LiquidCapsule from '@/components/ui/LiquidCapsule.vue'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const SPEED_OPTIONS: SegmentOption<number>[] = [
  { value: 1, label: '1x' },
  { value: 5, label: '5x' },
  { value: 15, label: '15x' },
  { value: 30, label: '30x' },
  { value: 60, label: '60x' }
]

interface Milestone {
  label: string
  time: string
  index: number
  level: 'neutral' | 'l1' | 'l2' | 'l3'
}

const original: Milestone[] = [
  { label: '岔路', time: '08:07:40', index: 46, level: 'neutral' },
  { label: '一级', time: '08:08:20', index: 50, level: 'l1' },
  { label: '二级滞留', time: '08:15:10', index: 91, level: 'l2' },
  { label: '三级临水', time: '08:18:00', index: 108, level: 'l3' }
]

const totalPoints = computed(() => Math.max(1, store.simState?.total_points ?? 181))
const maxIndex = computed(() => Math.max(0, totalPoints.value - 1))

const MILESTONES = computed<Milestone[]>(() => {
  if (store.selectedElderId === 1) return original
  const state = store.simState
  const result: Milestone[] = []
  const add = (index: number, label: string, level: Milestone['level']) => {
    const time = new Date((8 * 3600 + index * 10) * 1000).toISOString().slice(11, 19)
    result.push({ index, label, level, time })
  }
  if (state?.first_deviation != null) add(state.first_deviation, '一级偏离', 'l1')
  if (state?.scenario === 2) {
    add(maxIndex.value - 36, '停留', 'neutral')
    add(maxIndex.value - 5, '二级滞留', 'l2')
  } else add(maxIndex.value, state?.scenario ? '偏离终点' : '到达', 'neutral')
  return result
})

const currentIndex = computed(() => store.simState?.current_index ?? 0)
const isPlaying = computed(
  () => store.simState?.status === 'running' || store.simState?.status === 'playing'
)
const currentSpeed = computed(() => prefs.playbackSpeed)

const scrubDraft = ref<number | null>(null)
const displayIndex = computed(() => scrubDraft.value ?? currentIndex.value)

const sliderValue = computed({
  get: () => [displayIndex.value],
  set: (vals: number[]) => {
    if (vals.length > 0) scrubDraft.value = vals[0]
  }
})

const displayTime = computed(() => {
  if (scrubDraft.value !== null) {
    const secs = scrubDraft.value * 10
    const mins = Math.floor(secs / 60)
    const rem = secs % 60
    return `08:${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`
  }
  return store.simState?.sim_time ? formatTimeShort(store.simState.sim_time) : '08:00:00'
})

function togglePlay() {
  if (isPlaying.value) {
    void store.controlSim('pause')
  } else if (store.simState?.status === 'paused') {
    void store.controlSim('resume', { speed: currentSpeed.value })
  } else {
    void store.controlSim('start', { speed: currentSpeed.value })
  }
}

function setSpeed(spd: number) {
  prefs.playbackSpeed = spd
  if (isPlaying.value) {
    void store.controlSim('resume', { speed: spd })
  }
}

function onSliderCommit(vals: number[]) {
  const val = vals[0]
  scrubDraft.value = null
  if (typeof val === 'number') {
    void store.controlSim('seek', { index: val })
  }
}

function jumpMilestone(idx: number) {
  scrubDraft.value = null
  void store.controlSim('seek', { index: Math.min(idx, maxIndex.value) })
}

function milestonePercent(idx: number): string {
  if (maxIndex.value <= 0) return '0%'
  return `${(Math.min(idx, maxIndex.value) / maxIndex.value) * 100}%`
}

// Draggable floating dock
const dockRef = ref<HTMLElement | null>(null)
const handleRef = ref<HTMLElement | null>(null)
const dragged = ref(false)
const { x, y } = useDraggable(dockRef, {
  handle: handleRef,
  preventDefault: true,
  onStart: () => {
    dragged.value = true
  }
})

watch(
  () => prefs.layoutResetSeq,
  () => {
    dragged.value = false
  }
)

const dockStyle = computed(() => {
  if (!dragged.value) return undefined
  const clampedX = Math.max(12, Math.min(window.innerWidth - 260, x.value))
  const clampedY = Math.max(56, Math.min(window.innerHeight - 72, y.value))
  return {
    position: 'fixed' as const,
    left: `${clampedX}px`,
    top: `${clampedY}px`,
    zIndex: 460
  }
})
</script>

<template>
  <section
    ref="dockRef"
    :style="dockStyle"
    class="pointer-events-auto"
    :class="prefs.playbackCollapsed ? 'w-auto' : 'w-full max-w-[740px]'"
    aria-label="模拟回放时间轴控制台"
  >
    <LiquidCapsule :corner-radius="prefs.playbackCollapsed ? 999 : 16" :padding="prefs.playbackCollapsed ? '4px 8px' : '10px 14px'">
      <!-- Collapsed Mini Capsule -->
      <div v-if="prefs.playbackCollapsed" class="flex items-center gap-2">
        <button
          ref="handleRef"
          type="button"
          class="cursor-grab text-pg-ink-subtle hover:text-pg-ink active:cursor-grabbing"
          aria-label="拖动回放控制台"
        >
          <GripHorizontal class="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-full bg-zju-800 text-white shadow-sm hover:bg-zju-900"
          :aria-label="isPlaying ? '暂停回放' : '开始回放'"
          @click="togglePlay"
        >
          <Pause v-if="isPlaying" class="h-3.5 w-3.5" aria-hidden="true" />
          <Play v-else class="h-3.5 w-3.5 fill-current" aria-hidden="true" />
        </button>

        <span class="tabular font-mono text-xs font-bold text-zju-900">{{ displayTime }}</span>

        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-pg-ink-muted hover:bg-white/75 hover:text-zju-800"
          aria-label="展开回放控制台"
          @click="prefs.playbackCollapsed = false"
        >
          <ChevronUp class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      <!-- Full Collapsible Playback Bar -->
      <div v-else class="flex w-full flex-col gap-2.5 md:flex-row md:items-center md:gap-3.5">
        <!-- Drag Handle + Transport + Speed -->
        <div class="flex shrink-0 items-center justify-between gap-2 md:justify-start">
          <div class="flex items-center gap-1">
            <button
              ref="handleRef"
              type="button"
              class="flex h-8 w-5 cursor-grab items-center justify-center rounded-lg text-pg-ink-subtle hover:bg-white/60 hover:text-pg-ink active:cursor-grabbing"
              title="拖动"
              aria-label="拖动回放控制台"
            >
              <GripHorizontal class="h-3.5 w-3.5" aria-hidden="true" />
            </button>

            <button
              type="button"
              class="apple-press flex h-8 w-8 items-center justify-center rounded-full border border-pg-border bg-white/90 text-pg-ink-muted hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
              aria-label="重置回放至 08:00"
              title="重置"
              @click="store.controlSim('reset')"
            >
              <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
            </button>

            <button
              type="button"
              class="apple-press inline-flex h-9 items-center gap-1.5 rounded-full bg-zju-800 px-3.5 text-xs font-bold text-white shadow-apple-pill hover:bg-zju-900"
              :aria-label="isPlaying ? '暂停回放' : '开始回放'"
              @click="togglePlay"
            >
              <Pause v-if="isPlaying" class="h-3.5 w-3.5" aria-hidden="true" />
              <Play v-else class="h-3.5 w-3.5 fill-current" aria-hidden="true" />
              <span>{{ isPlaying ? '暂停' : '播放' }}</span>
            </button>

            <button
              type="button"
              class="apple-press flex h-8 w-8 items-center justify-center rounded-full border border-pg-border bg-white/90 text-pg-ink-muted hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
              aria-label="单步前进 10 秒"
              title="+10s (→)"
              @click="store.controlSim('step')"
            >
              <SkipForward class="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>

          <SegmentedControl
            :model-value="currentSpeed"
            :options="SPEED_OPTIONS"
            size="sm"
            aria-label="回放倍速"
            @update:model-value="setSpeed"
          />
        </div>

        <!-- Scrubber (Reka UI Slider) + Milestones -->
        <div class="min-w-0 flex-1">
          <div class="mb-1 flex flex-wrap items-center justify-between gap-1.5">
            <div class="flex items-center gap-1.5 text-xs">
              <span class="tabular font-mono font-bold text-zju-900">{{ displayTime }}</span>
              <span class="tabular text-[10px] text-pg-ink-subtle">
                {{ displayIndex + 1 }}/{{ totalPoints }}
              </span>
            </div>

            <div class="flex flex-wrap items-center gap-1">
              <button
                v-for="ms in MILESTONES"
                :key="ms.time"
                type="button"
                class="apple-press inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold transition-colors"
                :class="
                  ms.level === 'l3'
                    ? 'border-red-200 bg-red-50/90 text-red-700 hover:bg-red-100'
                    : ms.level === 'l2'
                      ? 'border-orange-200 bg-orange-50/90 text-orange-800 hover:bg-orange-100'
                      : ms.level === 'l1'
                        ? 'border-amber-200 bg-amber-50/90 text-amber-800 hover:bg-amber-100'
                        : 'border-zju-100 bg-zju-50/90 text-zju-800 hover:bg-zju-100'
                "
                :title="ms.time"
                @click="jumpMilestone(ms.index)"
              >
                <span>{{ ms.label }}</span>
              </button>

              <button
                type="button"
                class="apple-press ml-0.5 flex h-5 w-5 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-white/75 hover:text-pg-ink"
                title="折叠"
                aria-label="折叠回放控制台"
                @click="prefs.playbackCollapsed = true"
              >
                <ChevronDown class="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          <!-- Reka UI Accessible Slider -->
          <div class="relative flex h-5 items-center">
            <SliderRoot
              v-model="sliderValue"
              :min="0"
              :max="maxIndex"
              :step="1"
              class="relative flex w-full touch-none select-none items-center"
              aria-label="回放时间轴"
              @value-commit="onSliderCommit"
            >
              <SliderTrack class="relative h-1.5 w-full grow overflow-hidden rounded-full bg-slate-200/90">
                <SliderRange class="absolute h-full rounded-full bg-zju-800" />
              </SliderTrack>
              <SliderThumb
                class="block h-4 w-4 rounded-full border-[3px] border-zju-800 bg-white shadow-md transition-transform hover:scale-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-zju-600/35"
              />
            </SliderRoot>

            <div class="pointer-events-none absolute inset-x-2 -bottom-0.5 h-1">
              <span
                v-for="ms in MILESTONES"
                :key="ms.time"
                class="absolute h-1 w-1 -translate-x-1/2 rounded-full"
                :class="
                  ms.level === 'l3'
                    ? 'bg-red-500'
                    : ms.level === 'l2'
                      ? 'bg-orange-500'
                      : ms.level === 'l1'
                        ? 'bg-amber-500'
                        : 'bg-zju-400'
                "
                :style="{ left: milestonePercent(ms.index) }"
              />
            </div>
          </div>
        </div>
      </div>
    </LiquidCapsule>
  </section>
</template>
