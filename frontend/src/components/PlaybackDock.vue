<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Pause,
  Play,
  RotateCcw,
  SkipForward
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatTimeShort } from '@/utils/format'
import SegmentedControl, { type SegmentOption } from '@/components/ui/SegmentedControl.vue'

const store = usePathGuardStore()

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
    const time = new Date((8 * 3600 + index * 10) * 1000).toISOString().slice(11,19)
    result.push({ index, label, level, time })
  }
  if (state?.first_deviation != null) add(state.first_deviation, '一级偏离', 'l1')
  if (state?.scenario === 2) {
    add(maxIndex.value - 36, '停留开始', 'neutral')
    add(maxIndex.value - 5, '二级滞留', 'l2')
  } else add(maxIndex.value, state?.scenario ? '偏离终点' : '到达', 'neutral')
  return result
})
const currentIndex = computed(() => store.simState?.current_index ?? 0)
const isPlaying = computed(
  () => store.simState?.status === 'running' || store.simState?.status === 'playing'
)
const preferredSpeed = ref<number | null>(null)
const currentSpeed = computed(() => preferredSpeed.value ?? store.simState?.speed ?? 30)

const scrubDraft = ref<number | null>(null)
const displayIndex = computed(() => scrubDraft.value ?? currentIndex.value)
const scrubPct = computed(() => {
  if (maxIndex.value <= 0) return '0%'
  return `${(displayIndex.value / maxIndex.value) * 100}%`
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
  preferredSpeed.value = spd
  if (isPlaying.value) {
    void store.controlSim('resume', { speed: spd })
  }
}

function onScrubInput(e: Event) {
  scrubDraft.value = Number((e.target as HTMLInputElement).value)
}

function onScrubCommit(e: Event) {
  const val = Number((e.target as HTMLInputElement).value)
  scrubDraft.value = null
  void store.controlSim('seek', { index: val })
}

function jumpMilestone(idx: number) {
  scrubDraft.value = null
  void store.controlSim('seek', { index: Math.min(idx, maxIndex.value) })
}

function milestonePercent(idx: number): string {
  if (maxIndex.value <= 0) return '0%'
  return `${(Math.min(idx, maxIndex.value) / maxIndex.value) * 100}%`
}
</script>

<template>
  <section
    class="apple-glass-strong pointer-events-auto w-full max-w-[820px] rounded-[28px] px-4 py-3"
    aria-label="模拟回放时间轴控制台"
  >
    <div class="flex flex-col gap-3 md:flex-row md:items-center md:gap-4">
      <!-- Transport Buttons -->
      <div class="flex shrink-0 items-center justify-between gap-2 md:justify-start">
        <div class="flex items-center gap-1.5">
          <button
            type="button"
            class="apple-press flex h-9 w-9 items-center justify-center rounded-full border border-pg-border bg-white text-pg-ink-muted hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
            aria-label="重置回放至 08:00"
            title="重置回放"
            @click="store.controlSim('reset')"
          >
            <RotateCcw class="h-4 w-4" aria-hidden="true" />
          </button>

          <button
            type="button"
            class="apple-press inline-flex h-10 items-center gap-1.5 rounded-full bg-zju-800 px-4 text-xs font-bold text-white shadow-apple-pill hover:bg-zju-900"
            :aria-label="isPlaying ? '暂停回放' : '开始回放'"
            @click="togglePlay"
          >
            <Pause v-if="isPlaying" class="h-4 w-4" aria-hidden="true" />
            <Play v-else class="h-4 w-4 fill-current" aria-hidden="true" />
            <span>{{ isPlaying ? '暂停' : '播放' }}</span>
          </button>

          <button
            type="button"
            class="apple-press flex h-9 w-9 items-center justify-center rounded-full border border-pg-border bg-white text-pg-ink-muted hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
            aria-label="单步前进 10 秒"
            title="单步 +10s"
            @click="store.controlSim('step')"
          >
            <SkipForward class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <!-- Speed Segmented Control -->
        <SegmentedControl
          :model-value="currentSpeed"
          :options="SPEED_OPTIONS"
          size="sm"
          aria-label="回放倍速"
          @update:model-value="setSpeed"
        />
      </div>

      <!-- Scrubber + Milestone Jump Pills -->
      <div class="min-w-0 flex-1">
        <div class="mb-1.5 flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2 text-xs">
            <span class="tabular font-mono font-bold text-zju-900">{{ displayTime }}</span>
            <span class="tabular text-[11px] text-pg-ink-subtle">
              第 {{ displayIndex + 1 }} / {{ totalPoints }} 点
            </span>
          </div>

          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="ms in MILESTONES"
              :key="ms.time"
              type="button"
              class="apple-press inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold transition-colors"
              :class="
                ms.level === 'l3'
                  ? 'border-red-200 bg-red-50 text-red-700 hover:bg-red-100'
                  : ms.level === 'l2'
                    ? 'border-orange-200 bg-orange-50 text-orange-800 hover:bg-orange-100'
                    : ms.level === 'l1'
                      ? 'border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100'
                      : 'border-zju-100 bg-zju-50 text-zju-800 hover:bg-zju-100'
              "
              :title="`跳转至 ${ms.time} ${ms.label}`"
              @click="jumpMilestone(ms.index)"
            >
              <span class="tabular font-mono">{{ ms.time }}</span>
              <span>{{ ms.label }}</span>
            </button>
          </div>
        </div>

        <div class="relative flex h-6 items-center">
          <input
            type="range"
            class="pg-scrubber relative z-10 w-full"
            :style="{ '--scrub-pct': scrubPct }"
            :min="0"
            :max="maxIndex"
            :value="displayIndex"
            aria-label="回放时间轴"
            @input="onScrubInput"
            @change="onScrubCommit"
          />
          <div class="pointer-events-none absolute inset-x-2.5 bottom-0 h-1.5">
            <span
              v-for="ms in MILESTONES"
              :key="ms.time"
              class="absolute h-1.5 w-1 -translate-x-1/2 rounded-full"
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
  </section>
</template>
