<script setup lang="ts">
import { computed, ref } from 'vue'
import { Activity, ChevronDown, Siren } from 'lucide-vue-next'
import { CollapsibleContent, CollapsibleRoot, CollapsibleTrigger } from 'reka-ui'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart } from 'echarts/charts'
import {
  GridComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent
} from 'echarts/components'
import VChart from 'vue-echarts'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatDateTimeCompact, formatTimeShort } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

use([
  CanvasRenderer,
  LineChart,
  GridComponent,
  TooltipComponent,
  MarkAreaComponent,
  MarkPointComponent,
  MarkLineComponent
])

const store = usePathGuardStore()
const filter = ref('')
const eventsOpen = ref(true)
const types: Record<string, string> = { sos: 'SOS 求助', fall: '疑似跌倒', heart_rate: '心率' }
const isElder = computed(() => store.currentRole === 'elder')

const details = computed(() =>
  store.healthEvents.filter((e) => !filter.value || e.event_type === filter.value)
)

function report(kind: 'sos' | 'fall') {
  void store.triggerElderDeviceEvent(kind)
}

const heartRateEvents = computed(() =>
  [...store.healthEvents]
    .filter((e) => e.event_type === 'heart_rate' && e.value != null && Number.isFinite(Number(e.value)))
    .sort((a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime())
)

const urgentEvents = computed(() =>
  [...store.healthEvents]
    .filter((e) => e.event_type === 'sos' || e.event_type === 'fall')
    .sort((a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime())
)

const stats = computed(() => {
  const vals = heartRateEvents.value.map((e) => Number(e.value))
  if (!vals.length) return null
  const sum = vals.reduce((a, b) => a + b, 0)
  return {
    latest: vals[vals.length - 1],
    min: Math.min(...vals),
    max: Math.max(...vals),
    avg: Math.round(sum / vals.length)
  }
})

const chartOption = computed(() => {
  const list = heartRateEvents.value
  const labels = list.map((e) => formatTimeShort(e.recorded_at))
  const seriesData = list.map((e) => {
    const val = Number(e.value)
    return {
      value: val,
      itemStyle: {
        color: val > 100 ? '#DC2626' : '#003F88',
        borderColor: '#FFFFFF',
        borderWidth: 2
      },
      symbolSize: val > 100 ? 7 : 4.5
    }
  })

  const markLines = urgentEvents.value
    .map((ev) => {
      const targetMs = new Date(ev.recorded_at).getTime()
      let bestIdx = 0
      let bestDiff = Infinity
      list.forEach((hr, idx) => {
        const diff = Math.abs(new Date(hr.recorded_at).getTime() - targetMs)
        if (diff < bestDiff) {
          bestDiff = diff
          bestIdx = idx
        }
      })
      return {
        xAxis: labels[bestIdx],
        name: ev.event_type === 'sos' ? 'SOS' : '跌倒',
        lineStyle: { color: ev.event_type === 'sos' ? '#DC2626' : '#EA580C', type: 'dashed' as const }
      }
    })
    .filter((m) => Boolean(m.xAxis))

  return {
    animationDuration: 300,
    grid: { top: 22, right: 14, bottom: 26, left: 34 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#FFFFFF',
      borderColor: '#D8E1EC',
      textStyle: { color: '#0F172A', fontSize: 12 },
      formatter: (params: Array<{ name: string; value: number }>) => {
        const p = params[0]
        if (!p) return ''
        const tag = p.value > 100 ? '（偏高）' : ''
        return `<div style="font-family:monospace;font-weight:600">${p.name}</div><div>${p.value} bpm${tag}</div>`
      }
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: '#E2E8F0' } },
      axisTick: { show: false },
      axisLabel: { color: '#64748B', fontSize: 10, fontFamily: 'SF Mono, monospace' }
    },
    yAxis: {
      type: 'value',
      min: 50,
      max: (val: { max: number }) => Math.max(130, Math.ceil(val.max / 10) * 10),
      splitLine: { lineStyle: { color: '#E2E8F0', type: 'dashed' } },
      axisLabel: { color: '#64748B', fontSize: 10, fontFamily: 'SF Mono, monospace' }
    },
    series: [
      {
        name: '心率',
        type: 'line',
        smooth: 0.22,
        showSymbol: true,
        lineStyle: { color: '#003F88', width: 2 },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(0, 63, 136, 0.10)' },
              { offset: 1, color: 'rgba(0, 63, 136, 0.01)' }
            ]
          }
        },
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(238, 244, 251, 0.85)' },
          data: [[{ yAxis: 60 }, { yAxis: 100 }]]
        },
        markLine:
          markLines.length > 0
            ? {
                symbol: ['none', 'none'],
                label: { formatter: '{b}', fontSize: 10, fontWeight: 600 },
                data: markLines
              }
            : undefined,
        data: seriesData
      }
    ]
  }
})
</script>

<template>
  <div class="space-y-5 text-[13px]">
    <!-- Elder Watch SOS / Fall Controls -->
    <section v-if="isElder" class="grid grid-cols-2 gap-3">
      <AppleButton variant="danger" size="lg" :pill="false" block @click="report('sos')">
        <Siren class="h-4 w-4" aria-hidden="true" />
        <span>SOS 求助</span>
      </AppleButton>
      <AppleButton variant="warning" size="lg" :pill="false" block @click="report('fall')">
        <Activity class="h-4 w-4" aria-hidden="true" />
        <span>疑似跌倒</span>
      </AppleButton>
    </section>

    <!-- Summary Metrics -->
    <section
      v-if="stats"
      class="pg-group-list grid grid-cols-2 divide-y sm:grid-cols-4 sm:divide-y-0 sm:divide-x divide-pg-border"
    >
      <div class="px-4 py-3">
        <div class="text-[11px] text-pg-ink-muted">最近心率</div>
        <div class="tabular mt-0.5 font-mono text-[18px] font-semibold text-zju-800">
          {{ stats.latest }} <span class="text-[11px] font-normal text-pg-ink-muted">bpm</span>
        </div>
      </div>
      <div class="px-4 py-3">
        <div class="text-[11px] text-pg-ink-muted">平均值</div>
        <div class="tabular mt-0.5 font-mono text-[18px] font-semibold text-pg-ink">
          {{ stats.avg }} <span class="text-[11px] font-normal text-pg-ink-muted">bpm</span>
        </div>
      </div>
      <div class="px-4 py-3">
        <div class="text-[11px] text-pg-ink-muted">范围</div>
        <div class="tabular mt-1.5 font-mono text-[13px] font-semibold text-pg-ink">
          {{ stats.min }}–{{ stats.max }} bpm
        </div>
      </div>
      <div class="px-4 py-3">
        <div class="text-[11px] text-pg-ink-muted">异常事件</div>
        <div class="tabular mt-0.5 text-[18px] font-semibold text-pg-ink">{{ urgentEvents.length }} 次</div>
      </div>
    </section>

    <!-- Heart Rate Trend Chart -->
    <section class="space-y-2">
      <div class="flex items-center justify-between">
        <h3 class="text-[13px] font-semibold text-pg-ink">心率趋势</h3>
        <span class="text-[12px] text-pg-ink-muted">常规区间 60–100 bpm</span>
      </div>
      <div
        v-if="!heartRateEvents.length"
        class="pg-group-list px-4 py-8 text-center text-[12px] text-pg-ink-muted"
      >
        {{ store.healthDeniedReason || '暂无心率记录' }}
      </div>
      <div v-else class="h-[260px] w-full rounded-xl border border-pg-border bg-white p-2">
        <VChart :option="chartOption" autoresize class="h-full w-full" />
      </div>
    </section>

    <!-- Events List -->
    <CollapsibleRoot v-model:open="eventsOpen" class="space-y-2">
      <CollapsibleTrigger class="flex w-full items-center justify-between text-[13px] font-semibold text-pg-ink">
        <span>记录明细 <span class="ml-1 tabular font-normal text-pg-ink-muted">{{ details.length }}</span></span>
        <ChevronDown class="h-4 w-4 text-pg-ink-muted transition-transform" :class="eventsOpen ? 'rotate-180' : ''" aria-hidden="true" />
      </CollapsibleTrigger>
      <CollapsibleContent class="rounded-xl border border-pg-border bg-white p-3">
        <div class="mb-2.5 flex justify-end">
          <select v-model="filter" class="apple-input h-8" aria-label="筛选记录类型">
            <option value="">全部类型</option>
            <option v-for="(label, id) in types" :key="id" :value="id">{{ label }}</option>
          </select>
        </div>
        <p v-if="!details.length" class="py-4 text-center text-[12px] text-pg-ink-muted">暂无匹配记录</p>
        <table v-else class="w-full border-collapse text-left text-[12px]">
          <thead>
            <tr class="border-b border-pg-border text-[11px] text-pg-ink-muted">
              <th class="py-1.5 font-medium">时间</th>
              <th class="py-1.5 font-medium">类型</th>
              <th class="py-1.5 font-medium">数值 / 说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="ev in details" :key="ev.event_id" class="border-b border-pg-border/70 last:border-b-0">
              <td class="tabular py-2 font-mono text-[11px] text-pg-ink-secondary">
                {{ formatDateTimeCompact(ev.recorded_at) }}
              </td>
              <td class="py-2">
                <span v-if="ev.event_type === 'heart_rate'" class="text-pg-ink-secondary">心率</span>
                <StatusPill v-else :tone="ev.event_type === 'sos' ? 'danger' : 'orange'">
                  {{ ev.event_type === 'sos' ? 'SOS 求助' : '疑似跌倒' }}
                </StatusPill>
              </td>
              <td class="py-2 text-[11px] text-pg-ink-muted">
                {{ ev.event_type === 'heart_rate' && ev.value != null ? ev.value + ' bpm' : ev.note || '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </CollapsibleContent>
    </CollapsibleRoot>
  </div>
</template>
