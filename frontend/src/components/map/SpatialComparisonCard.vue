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

// 使用 PostGIS v_elder_fence 的 ST_Union 面积，严禁对多条重叠走廊做简单求和
const corridorAreaM2 = computed(() => {
  if ((store.overview?.corridor_area_m2 ?? 0) > 0) {
    return store.overview?.corridor_area_m2 ?? 0
  }
  if ((store.tracks?.summary?.corridor_area_m2 ?? 0) > 0) {
    return store.tracks?.summary?.corridor_area_m2 ?? 0
  }
  if (store.simState?.playback_enabled && (store.simState.corridor_area_m2 ?? 0) > 0) {
    return store.simState.corridor_area_m2 ?? 0
  }
  return 0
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
    backgroundColor: '#FFFFFF',
    borderColor: '#D8E1EC',
    textStyle: { color: '#0F172A', fontSize: 13 },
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
    axisLabel: { color: '#334155', fontSize: 13, fontWeight: 600 }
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
        fontSize: 13,
        fontFamily: 'SF Mono, JetBrains Mono, ui-monospace, monospace',
        color: '#0F172A',
        formatter: (p: { value: number }) => formatAreaWan(p.value)
      },
      data: [
        { value: Math.round(circleAreaM2.value), itemStyle: { color: '#94A3B8', borderRadius: 6 } },
        { value: Math.round(corridorAreaM2.value), itemStyle: { color: '#003F88', borderRadius: 6 } }
      ]
    }
  ]
}))

const distanceToCorridor = computed(
  () => store.overview?.distance_to_corridor_m ?? store.simState?.distance_to_corridor_m ?? null
)
const distanceToDanger = computed(
  () => store.overview?.distance_to_danger_m ?? store.simState?.distance_to_danger_m ?? null
)
const distanceToHome = computed(
  () => store.overview?.distance_to_home_m ?? store.simState?.distance_to_home_m ?? null
)
const inCorridor = computed(() =>
  store.overview?.in_corridor !== undefined ? store.overview.in_corridor : (store.simState?.in_corridor ?? null)
)
const inCircle = computed(() =>
  store.overview?.in_circular_fence !== undefined
    ? store.overview.in_circular_fence
    : (store.simState?.in_circular_fence ?? null)
)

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
    class="w-full rounded-xl border border-[#D8E1EC] bg-white p-4 shadow-[0_2px_8px_rgba(15,23,42,0.05)]"
    role="region"
    aria-label="习惯走廊与圆形围栏面积对比"
  >
    <div class="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FB] text-[#003F88]">
          <BarChart3 class="h-4 w-4" aria-hidden="true" />
        </div>
        <div>
          <h3 class="text-[15px] font-semibold text-[#0F172A]">走廊与圆形围栏对比</h3>
          <p v-if="reducedPct != null" class="text-[13px] text-[#64748B]">
            监控范围缩减 {{ reducedPct }}%，误报更少
          </p>
        </div>
      </div>
      <div class="flex items-center gap-1.5">
        <span
          class="tabular rounded-md border border-[#C5D7EE] bg-[#EEF4FB] px-2 py-0.5 font-mono text-[13px] font-semibold text-[#003F88]"
        >
          {{ areaRatio ? areaRatio.toFixed(1) + 'x' : '--' }}
        </span>
        <button
          v-if="!props.hideClose"
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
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
      class="mt-1 flex items-center justify-between rounded-lg bg-[#F7F9FC] px-2.5 py-1.5 text-[13px] text-[#64748B]"
    >
      <span>对照圆半径</span>
      <span class="tabular font-mono font-semibold text-[#0F172A]">{{ formatMeters(radius) }}</span>
    </div>

    <div v-if="showComparisonValues" class="mt-3 space-y-2 border-t border-[#E2E8F0] pt-3">
      <div class="grid grid-cols-3 gap-2">
        <div class="rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-2">
          <div class="text-[13px] text-[#64748B]">距走廊</div>
          <div
            class="tabular mt-0.5 font-mono text-[14px] font-semibold"
            :class="distanceToCorridor != null && distanceToCorridor > 0 ? 'text-orange-600' : 'text-[#003F88]'"
          >
            {{ formatMeters(distanceToCorridor) }}
          </div>
        </div>
        <div class="rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-2">
          <div class="text-[13px] text-[#64748B]">距风险区</div>
          <div
            class="tabular mt-0.5 font-mono text-[14px] font-semibold"
            :class="distanceToDanger != null && distanceToDanger <= 15 ? 'text-red-600' : 'text-[#0F172A]'"
          >
            {{ formatMeters(distanceToDanger) }}
          </div>
        </div>
        <div class="rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-2">
          <div class="text-[13px] text-[#64748B]">距家</div>
          <div class="tabular mt-0.5 font-mono text-[14px] font-semibold text-[#0F172A]">
            {{ formatMeters(distanceToHome) }}
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-1.5">
        <StatusPill :tone="inCorridor == null ? 'neutral' : inCorridor ? 'zju' : 'warning'" dot>
          {{
            inCorridor == null
              ? store.overview?.latest_state?.last_valid_at || store.simState?.last_reported_at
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
      class="mt-3 flex items-center gap-2 rounded-lg bg-[#F7F9FC] px-3 py-2 text-[13px] text-[#475569]"
    >
      <Lock class="h-3.5 w-3.5 shrink-0 text-[#64748B]" aria-hidden="true" />
      <span>当前账号暂无权查看实时偏离距离</span>
    </div>
  </section>
</template>
