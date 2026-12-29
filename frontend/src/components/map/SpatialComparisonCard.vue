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

const store = usePathGuardStore()

const corridorAreaM2 = computed(() => {
  if (store.simState?.playback_enabled) return store.simState.corridor_area_m2 ?? 0
  const feats = store.overview?.habit_corridors?.features ?? []
  return feats.reduce((sum, f) => sum + (Number(f.properties?.area_m2) || 0), 0)
})

const radius = computed(() => store.overview?.circular_fence?.radius_m)
const circleAreaM2 = computed(() => store.overview?.circular_fence?.area_m2 ?? 0)

const areaRatio = computed(() => {
  if (corridorAreaM2.value <= 0) return 0
  return circleAreaM2.value / corridorAreaM2.value
})

const chartOption = computed(() => ({
  animationDuration: 360,
  grid: { left: 4, right: 78, top: 6, bottom: 6, containLabel: true },
  tooltip: {
    trigger: 'axis',
    axisPointer: { type: 'none' },
    backgroundColor: 'rgba(255,255,255,0.96)',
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
    data: ['对照圆', '习惯走廊'],
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: '#4A5D75', fontSize: 11, fontWeight: 600 }
  },
  series: [
    {
      type: 'bar',
      barWidth: 12,
      showBackground: true,
      backgroundStyle: { color: '#EDF2F8', borderRadius: 6 },
      label: {
        show: true,
        position: 'right',
        fontSize: 10,
        fontFamily: 'SF Mono, JetBrains Mono, monospace',
        color: '#0F1D2F',
        formatter: (p: { value: number }) => formatAreaWan(p.value)
      },
      data: [
        { value: Math.round(circleAreaM2.value), itemStyle: { color: '#94A3B8', borderRadius: 6 } },
        { value: Math.round(corridorAreaM2.value), itemStyle: { color: '#003F88', borderRadius: 6 } }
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
</script>

<template>
  <section
    class="apple-glass-strong w-[min(92vw,340px)] rounded-2xl p-4"
    role="dialog"
    aria-label="习惯走廊与圆形围栏实时对比"
  >
    <div class="flex items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-zju-50 text-zju-800">
          <BarChart3 class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-slate-900">习惯走廊与圆形围栏对比</h3>
      </div>
      <div class="flex items-center gap-1.5">
        <span class="tabular rounded-full bg-zju-50 px-2 py-0.5 font-mono text-[11px] font-bold text-zju-800">
          {{ areaRatio ? areaRatio.toFixed(1) + 'x' : '--' }}
        </span>
        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
          aria-label="关闭走廊对比卡片"
          @click="store.closeMapPopover()"
        >
          <X class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>

    <!-- ECharts Horizontal Area Comparison -->
    <div class="mt-2 h-[78px] w-full">
      <VChart :option="chartOption" autoresize class="h-full w-full" />
    </div>

    <div v-if="radius" class="flex items-center justify-between px-1 text-[10px] text-pg-ink-subtle">
      <span>对照圆半径</span>
      <span class="tabular font-mono font-semibold text-pg-ink">{{ formatMeters(radius) }}</span>
    </div>

    <!-- Live Distance Telemetry -->
    <div v-if="showComparisonValues" class="mt-3 space-y-2 border-t border-pg-border/80 pt-3">
      <div class="grid grid-cols-3 gap-1.5">
        <div class="rounded-xl border border-pg-border/70 bg-pg-canvas px-2.5 py-2">
          <div class="text-[10px] text-pg-ink-subtle">距走廊</div>
          <div
            class="tabular mt-0.5 font-mono text-xs font-bold"
            :class="distanceToCorridor != null && distanceToCorridor > 0 ? 'text-orange-600' : 'text-zju-800'"
          >
            {{ formatMeters(distanceToCorridor) }}
          </div>
        </div>
        <div class="rounded-xl border border-pg-border/70 bg-pg-canvas px-2.5 py-2">
          <div class="text-[10px] text-pg-ink-subtle">距风险</div>
          <div
            class="tabular mt-0.5 font-mono text-xs font-bold"
            :class="distanceToDanger != null && distanceToDanger <= 15 ? 'text-red-600' : 'text-pg-ink'"
          >
            {{ formatMeters(distanceToDanger) }}
          </div>
        </div>
        <div class="rounded-xl border border-pg-border/70 bg-pg-canvas px-2.5 py-2">
          <div class="text-[10px] text-pg-ink-subtle">距起点</div>
          <div class="tabular mt-0.5 font-mono text-xs font-bold text-pg-ink">
            {{ formatMeters(distanceToHome) }}
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-1.5 rounded-xl border border-pg-border/70 bg-pg-canvas px-2.5 py-1.5">
        <StatusPill :tone="inCorridor == null ? 'neutral' : inCorridor ? 'zju' : 'warning'" dot>
          {{
            inCorridor == null
              ? store.simState?.last_reported_at
                ? '无适用走廊'
                : '暂无定位'
              : inCorridor
                ? '走廊内'
                : '已偏离走廊'
          }}
        </StatusPill>
        <StatusPill :tone="inCircle === false ? 'danger' : 'neutral'">
          {{ inCircle == null ? '暂无圆形围栏判断' : inCircle ? '在对照圆内' : '已出对照圆' }}
        </StatusPill>
      </div>
    </div>

    <div
      v-else
      class="mt-3 flex items-center gap-2 rounded-lg bg-slate-100/90 px-3 py-2 text-[11px] text-slate-600"
    >
      <Lock class="h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
      <span>当前账号无权查看实时偏离距离</span>
    </div>
  </section>
</template>
