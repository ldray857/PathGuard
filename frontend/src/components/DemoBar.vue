<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { Play, Pause, RotateCcw, SkipForward } from 'lucide-vue-next'
import type { InjectionType } from '@/types/api'
import { usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import { formatTimeShort } from '@/utils/format'
defineProps<{ group: boolean }>()
const store = usePathGuardStore()
const prefs = usePreferencesStore()
const scenes = ['日常出行', '走错路', '偏离后停留', '沿路徘徊']
const events = {
  drift: 'GPS 漂移',
  disconnect: '手表断联',
  reconnect: '恢复连接',
  sos: 'SOS 求助',
  fall: '跌倒上报',
  return_corridor: '回归走廊'
}
const family = computed(() => store.currentRole === 'family' && store.dataMode === 'postgres')
interface Milestone {
  label: string
  time: string
  index: number
  level: 'neutral' | 'l1' | 'l2' | 'l3'
}

const totalPoints = computed(() => Math.max(1, store.simState?.total_points ?? 1))
const maxIndex = computed(() => Math.max(0, totalPoints.value - 1))

const MILESTONES = computed<Milestone[]>(() => {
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
  } else if (state?.scenario === 3) {
    add(maxIndex.value - 60, '开始折返', 'neutral')
    add(maxIndex.value, '疑似徘徊', 'l2')
  } else add(maxIndex.value, state?.scenario ? '偏离终点' : '到达', 'neutral')
  return result
})

const currentIndex = computed(() => store.simState?.current_index ?? 0)
const isPlaying = computed(() => store.simState?.status === 'running' || store.simState?.status === 'playing')
const currentSpeed = computed(() => prefs.playbackSpeed)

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

function confirmReset() {
  return !store.activeAlert || window.confirm('将重建当前老人的回放、告警与协助任务，继续吗？')
}
function select(e: Event, kind: string) {
  const el = e.target as HTMLSelectElement
  const v = el.value
  if (kind === 'scene') {
    el.value = String(store.simState?.scenario ?? 0)
    if (confirmReset()) void store.chooseScene(store.selectedElderId, Number(v))
    return
  }
  el.value = ''
  if (kind === 'jump') {
    if (confirmReset()) void store.controlSim('seek', { index: Number(v) })
  } else void store.injectEvent(v as InjectionType)
}
function key(e: KeyboardEvent) {
  if (
    e.target !== document.body ||
    document.querySelector('[role=dialog]') ||
    store.showAll ||
    store.switchingScene
  )
    return
  if (e.code === 'Space') {
    e.preventDefault()
    togglePlay()
  }
  if (e.key === 'ArrowRight') void store.controlSim('step')
  if (e.key === 'ArrowLeft' && confirmReset())
    void store.controlSim('seek', { index: Math.max(0, currentIndex.value - 1) })
}
onMounted(() => document.addEventListener('keydown', key))
onUnmounted(() => document.removeEventListener('keydown', key))
</script>
<template>
  <footer aria-label="工作台场景" class="demo-bar">
    <b>模拟演示</b>
    <fieldset :disabled="store.switchingScene || store.showAll">
      <select
        v-if="family"
        aria-label="选择场景"
        :value="store.simState?.scenario"
        @change="select($event, 'scene')"
      >
        <option v-for="(label, i) in scenes" :key="i" :value="i">{{ label }}</option>
      </select>
      <button aria-label="重置回放至 08:00" @click="confirmReset() && store.controlSim('reset')">
        <RotateCcw :size="16" />
      </button>
      <button class="primary" @click="togglePlay">
        <component :is="isPlaying ? Pause : Play" :size="14" />{{ isPlaying ? '暂停' : '播放' }}
      </button>
      <button aria-label="前进十秒" @click="store.controlSim('step')"><SkipForward :size="16" /></button>
      <input
        type="range"
        min="0"
        :max="maxIndex"
        :value="currentIndex"
        aria-label="回放进度"
        @change="
          confirmReset() &&
          store.controlSim('seek', { index: Number(($event.target as HTMLInputElement).value) })
        "
      />
      <time>{{ store.simState?.sim_time ? formatTimeShort(store.simState.sim_time) : '08:00:00' }}</time>
      <select aria-label="跳转里程碑" @change="select($event, 'jump')">
        <option value="" disabled selected>跳转至</option>
        <option v-for="m in MILESTONES" :key="m.label" :value="m.index">{{ m.label }} · {{ m.time }}</option>
      </select>
      <select
        aria-label="播放倍速"
        :value="currentSpeed"
        @change="setSpeed(Number(($event.target as HTMLSelectElement).value))"
      >
        <option v-for="n in [1, 5, 15, 30, 60]" :key="n" :value="n">{{ n }}×</option>
      </select>
      <select aria-label="异常注入" @change="select($event, 'inject')">
        <option disabled selected value="">异常注入</option>
        <option v-for="(label, id) in events" :key="id" :value="id">{{ label }}</option>
      </select>
    </fieldset>
    <template v-if="family && group && store.elders.length > 1"
      ><button class="tool" :disabled="store.switchingScene" @click="store.controlGroup('start')">
        全部运行</button
      ><button class="tool" :disabled="store.switchingScene" @click="store.controlGroup('pause')">
        全部暂停
      </button></template
    >
  </footer>
</template>
