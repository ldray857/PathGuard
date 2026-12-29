<script setup lang="ts">
import { computed, ref } from 'vue'
import { Activity, ChevronDown, Lock, Siren } from 'lucide-vue-next'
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
const details = computed(() =>
  store.healthEvents.filter((e) => !filter.value || e.event_type === filter.value)
)
const types: Record<string, string> = { sos: 'SOS 求助', fall: '疑似跌倒', heart_rate: '心率' }
function report(kind: 'sos' | 'fall') {
  if (
    store.simState?.playback_enabled ||
    confirm(kind === 'sos' ? '立即发送紧急求助？' : '确认上报疑似跌倒？')
  )
    void store.triggerElderDeviceEvent(kind)
}
const eventsOpen = ref(true)

const isDoctor = computed(() => store.currentRole === 'doctor')
const isElder = computed(() => store.currentRole === 'elder')

const heartRateEvents = computed(() => {
  return [...store.healthEvents]
    .filter((e) => e.event_type === 'heart_rate' && e.value != null && Number.isFinite(Number(e.value)))
    .sort((a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime())
})

const urgentEvents = computed(() => {
  return [...store.healthEvents]
    .filter((e) => e.event_type === 'sos' || e.event_type === 'fall')
    .sort((a, b) => new Date(b.recorded_at).getTime() - new Date(a.recorded_at).getTime())
})

const stats = computed(() => {
  const vals = heartRateEvents.value.map((e) => Number(e.value))
  if (vals.length === 0) return null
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
    animationDuration: 320,
    grid: { top: 20, right: 12, bottom: 24, left: 32 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(255,255,255,0.98)',
      borderColor: '#E2E8F0',
      textStyle: { color: '#111827', fontSize: 11 },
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
      splitLine: { lineStyle: { color: '#F1F5F9', type: 'dashed' } },
      axisLabel: { color: '#64748B', fontSize: 10, fontFamily: 'SF Mono, monospace' }
    },
    series: [
      {
        name: '心率',
        type: 'line',
        smooth: 0.2,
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
              { offset: 0, color: 'rgba(0, 63, 136, 0.14)' },
              { offset: 1, color: 'rgba(0, 63, 136, 0.01)' }
            ]
          }
        },
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(235, 243, 253, 0.65)' },
          data: [[{ yAxis: 60 }, { yAxis: 100 }]]
        },
        markLine:
          markLines.length > 0
            ? {
                symbol: ['none', 'none'],
                label: { formatter: '{b}', fontSize: 10, fontWeight: 700 },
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
  <div class="space-y-4">
    <div
      v-if="isDoctor"
      class="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-2.5 text-[11px] leading-relaxed text-emerald-950"
    >
      <Lock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-700" aria-hidden="true" />
      <span>隐私保护：医生端仅查阅健康体征与异常上报，不展示行程和具体位置。</span>
    </div>

    <!-- Elder Watch SOS / Fall Controls -->
    <section v-if="isElder" class="grid grid-cols-2 gap-2">
      <AppleButton variant="danger" size="md" :pill="false" block @click="report('sos')">
        <Siren class="h-4 w-4" aria-hidden="true" />
        <span>SOS 紧急求助</span>
      </AppleButton>
      <AppleButton variant="warning" size="md" :pill="false" block @click="report('fall')">
        <Activity class="h-4 w-4" aria-hidden="true" />
        <span>上报疑似跌倒</span>
      </AppleButton>
    </section>

    <!-- Heart Rate Summary Strip -->
    <section
      v-if="stats"
      class="grid grid-cols-2 sm:grid-cols-4 gap-y-4 divide-x divide-slate-200 rounded-xl border border-slate-200 bg-slate-50/60 py-2.5"
    >
      <div class="px-3">
        <div class="text-[11px] text-slate-500">最近一次</div>
        <div class="tabular mt-0.5 font-mono text-base font-bold text-zju-800">
          {{ stats.latest }} <span class="text-[10px] font-normal text-slate-400">bpm</span>
        </div>
      </div>
      <div class="px-3">
        <div class="text-[11px] text-slate-500">平均心率</div>
        <div class="tabular mt-0.5 font-mono text-base font-bold text-slate-900">
          {{ stats.avg }} <span class="text-[10px] font-normal text-slate-400">bpm</span>
        </div>
      </div>
      <div class="px-3">
        <div class="text-[11px] text-slate-500">波动范围</div>
        <div class="tabular mt-1 font-mono text-xs font-bold text-slate-900">
          {{ stats.min }}–{{ stats.max }} bpm
        </div>
      </div>
      <div class="px-3">
        <div class="text-xs text-slate-500">异常事件</div>
        <b class="text-base">{{ urgentEvents.length }} 次</b>
      </div>
    </section>

    <!-- Heart Rate Chart -->
    <section class="space-y-2">
      <div class="flex items-center justify-between">
        <h3 class="text-xs font-semibold text-slate-900">心率变化</h3>
        <span class="tabular text-[11px] text-slate-500">参考区间 60–100 bpm</span>
      </div>

      <div
        v-if="heartRateEvents.length === 0"
        class="rounded-xl border border-dashed border-slate-200 px-3 py-6 text-center text-xs text-slate-400"
      >
        {{ store.healthDeniedReason || '暂无心率采集记录' }}
      </div>

      <div v-else class="h-[280px] w-full rounded-xl border border-slate-200/80 bg-white p-1.5">
        <VChart :option="chartOption" autoresize class="h-full w-full" />
      </div>
    </section>

    <!-- SOS / Fall Events Table -->
    <CollapsibleRoot v-model:open="eventsOpen" class="border-t border-slate-200 pt-3">
      <CollapsibleTrigger
        class="flex w-full items-center justify-between py-1 text-xs font-semibold text-slate-900"
      >
        <span>
          健康事件明细
          <span class="ml-1 tabular font-normal text-slate-400">{{ details.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="eventsOpen ? 'rotate-180' : ''"
          aria-hidden="true"
        />
      </CollapsibleTrigger>

      <CollapsibleContent class="mt-2">
        <select v-model="filter" class="apple-input mb-3" aria-label="筛选健康事件">
          <option value="">全部事件</option>
          <option v-for="(label, id) in types" :key="id" :value="id">{{ label }}</option>
        </select>
        <div
          v-if="!details.length"
          class="rounded-xl border border-dashed border-slate-200 px-3 py-4 text-center text-[11px] text-slate-400"
        >
          暂无符合条件的记录
        </div>

        <table v-else class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-slate-200 text-[11px] text-slate-500">
              <th class="py-1.5 font-medium">时间</th>
              <th class="py-1.5 font-medium">类型</th>
              <th class="py-1.5 font-medium">数值 / 备注</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="ev in details" :key="ev.event_id" class="border-b border-slate-100 last:border-b-0">
              <td class="tabular py-2 font-mono text-[11px] text-slate-600">
                {{ formatDateTimeCompact(ev.recorded_at) }}
              </td>
              <td class="py-2">
                <span v-if="ev.event_type === 'heart_rate'">心率</span
                ><StatusPill v-else :tone="ev.event_type === 'sos' ? 'danger' : 'orange'">
                  {{ ev.event_type === 'sos' ? 'SOS 求助' : '疑似跌倒' }}
                </StatusPill>
              </td>
              <td class="py-2 text-[11px] text-slate-500">
                {{ ev.event_type === 'heart_rate' && ev.value != null ? ev.value + ' bpm' : ev.note || '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </CollapsibleContent>
    </CollapsibleRoot>
  </div>
</template>
