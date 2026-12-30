<script setup lang="ts">
import { computed } from 'vue'
import { BarChart3, Lock, X } from 'lucide-vue-next'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatAreaWan, formatMeters } from '@/utils/format'
import StatusPill from '@/components/ui/StatusPill.vue'

use([CanvasRenderer, BarChart, GridComponent, TooltipComponent])

const props = withDefaults(
  defineProps<{
    hideClose?: boolean
  }>(),
  {
    hideClose: false
  }
)

const emit = defineEmits<{
  close: []
}>()

const store = usePathGuardStore()

const corridorAreaM2 = computed(() => {
  if (store.simState?.playback_enabled && (store.simState.corridor_area_m2 ?? 0) > 0) {
    return store.simState.corridor_area_m2 ?? 0
  }
  const feats = store.overview?.habit_corridors?.features ?? []
  return feats.reduce((sum, f) => sum + (Number(f.properties?.area_m2) || 0), 0)
})

const radius = computed(() => store.overview?.circular_fence?.radius_m)
const circleAreaM2 = computed(() => {
  if (store.simState?.playback_enabled && (store.simState.circular_fence_area_m2 ?? 0) > 0) {
    return store.simState.circular_fence_area_m2 ?? 0
  }
  return store.overview?.circular_fence?.area_m2 ?? 0
})

const areaRatio = computed(() => {
  if (corridorAreaM2.value <= 0 || circleAreaM2.value <= 0) return 0
  return circleAreaM2.value / corridorAreaM2.value
})

const reducedPct = computed(() => {
  if (circleAreaM2.value <= 0 || corridorAreaM2.value <= 0) return null
  const pct = (1 - corridorAreaM2.value / circleAreaM2.value) * 100
  return pct > 0 ? Math.round(pct) : null
})

const chartOption = computed(() => ({
  animationDuration: 380,
  grid: { left: 6, right: 86, top: 8, bottom: 8, containLabel: true },
  tooltip: {
    trigger: 'axis',
    axisPointer: { type: 'none' },
    backgroundColor: 'rgba(255,255,255,0.97)',
    borderColor: '#DCE5F1',
    textStyle: { color: '#0F1D2F', fontSize: 11 },
    formatter: (params: Array<{ name: string; value: number }>) => {
      const p = params[0]
      return p ? `${p.name}：${formatAreaWan(p.value)}` : ''
    }
  },
  xAxis: { type: 'value', show: false },
  yAxis: {
    type: 'category',
    data: ['圆形围栏', '习惯走廊'],
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: '#334155', fontSize: 11, fontWeight: 600 }
  },
  series: [
    {
      type: 'bar',
      barWidth: 14,
      showBackground: true,
      backgroundStyle: { color: '#F1F5F9', borderRadius: 7 },
      label: {
        show: true,
        position: 'right',
        fontSize: 11,
        fontFamily: 'SF Mono, JetBrains Mono, ui-monospace, monospace',
        color: '#0F172A',
        formatter: (p: { value: number }) => formatAreaWan(p.value)
      },
      data: [
        { value: Math.round(circleAreaM2.value), itemStyle: { color: '#94A3B8', borderRadius: 7 } },
        { value: Math.round(corridorAreaM2.value), itemStyle: { color: '#0F5C78', borderRadius: 7 } }
      ]
    }
  ]
}))

const distanceToCorridor = computed(() => store.simState?.distance_to_corridor_m ?? null)
const distanceToDanger = computed(() => store.simState?.distance_to_danger_m ?? null)
const distanceToHome = computed(() => store.simState?.distance_to_home_m ?? null)
const inCorridor = computed(() => store.simState?.in_corridor ?? null)
const inCircle = computed(() => store.simState?.in_circular_fence ?? null)

const showComparisonValues = computed(
  () =>
    store.currentRole === 'elder' ||
    store.currentRole === 'family' ||
    Boolean(store.acceptedTaskWithGuidance)
)

function handleClose() {
  store.closeMapPopover()
  emit('close')
}
</script>

<template>
  <section
    class="w-full rounded-2xl border border-slate-200/80 bg-white/95 p-4 shadow-sm"
    role="region"
    aria-label="习惯走廊与圆形围栏面积对比"
  >
    <div class="flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-[#0F5C78]">
          <BarChart3 class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <div>
          <h3 class="text-xs font-bold text-slate-900">走廊与圆形围栏对比</h3>
          <p v-if="reducedPct != null" class="text-[10px] text-slate-500">
            监控范围缩减 {{ reducedPct }}%，误报更少
          </p>
        </div>
      </div>
      <div class="flex items-center gap-1.5">
        <span
          class="tabular rounded-full bg-sky-50 px-2 py-0.5 font-mono text-[11px] font-bold text-[#0F5C78]"
        >
          {{ areaRatio ? areaRatio.toFixed(1) + 'x' : '--' }}
        </span>
        <button
          v-if="!props.hideClose"
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          aria-label="关闭走廊对比"
          @click="handleClose"
        >
          <X class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>

    <div class="mt-2 h-[88px] w-full">
      <VChart :option="chartOption" autoresize class="h-full w-full" />
    </div>

    <div
      v-if="radius"
      class="mt-1 flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1 text-[11px] text-slate-500"
    >
      <span>对照圆半径</span>
      <span class="tabular font-mono font-semibold text-slate-800">{{ formatMeters(radius) }}</span>
    </div>

    <div v-if="showComparisonValues" class="mt-3 space-y-2 border-t border-slate-200/80 pt-3">
      <div class="grid grid-cols-3 gap-1.5">
        <div class="rounded-xl border border-slate-200/70 bg-slate-50/80 px-2.5 py-2">
          <div class="text-[10px] text-slate-500">距走廊</div>
          <div
            class="tabular mt-0.5 font-mono text-xs font-bold"
            :class="distanceToCorridor != null && distanceToCorridor > 0 ? 'text-orange-600' : 'text-[#0F5C78]'"
          >
            {{ formatMeters(distanceToCorridor) }}
          </div>
        </div>
        <div class="rounded-xl border border-slate-200/70 bg-slate-50/80 px-2.5 py-2">
          <div class="text-[10px] text-slate-500">距风险区</div>
          <div
            class="tabular mt-0.5 font-mono text-xs font-bold"
            :class="distanceToDanger != null && distanceToDanger <= 15 ? 'text-red-600' : 'text-slate-800'"
          >
            {{ formatMeters(distanceToDanger) }}
          </div>
        </div>
        <div class="rounded-xl border border-slate-200/70 bg-slate-50/80 px-2.5 py-2">
          <div class="text-[10px] text-slate-500">距家</div>
          <div class="tabular mt-0.5 font-mono text-xs font-bold text-slate-800">
            {{ formatMeters(distanceToHome) }}
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-1.5 rounded-xl border border-slate-200/70 bg-slate-50/80 px-2.5 py-1.5">
        <StatusPill :tone="inCorridor == null ? 'neutral' : inCorridor ? 'zju' : 'warning'" dot>
          {{
            inCorridor == null
              ? store.simState?.last_reported_at
                ? '暂无适用走廊'
                : '等待定位'
              : inCorridor
                ? '走廊内'
                : '已偏离走廊'
          }}
        </StatusPill>
        <StatusPill :tone="inCircle === false ? 'danger' : 'neutral'">
          {{ inCircle == null ? '暂无对照圆判断' : inCircle ? '对照圆内' : '已出对照圆' }}
        </StatusPill>
      </div>
    </div>

    <div
      v-else
      class="mt-3 flex items-center gap-2 rounded-xl bg-slate-100/90 px-3 py-2 text-[11px] text-slate-600"
    >
      <Lock class="h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
      <span>当前账号暂无权查看实时偏离距离</span>
    </div>
  </section>
</template>
