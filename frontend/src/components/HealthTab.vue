<script setup lang="ts">
import { computed, ref } from 'vue'
import { Activity, AlertTriangle, HeartPulse, Lock, Siren } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatDateTimeCompact, formatTimeShort } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

const store = usePathGuardStore()
const hoveredIndex = ref<number | null>(null)

const isDoctor = computed(() => store.currentRole === 'doctor')
const isElder = computed(() => store.currentRole === 'elder')

const heartRateEvents = computed(() => {
  return [...store.healthEvents]
    .filter((e) => e.event_type === 'heart_rate' && Number.isFinite(Number(e.value)))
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

// SVG chart geometry
const SVG_W = 340
const SVG_H = 156
const PAD = { top: 16, right: 12, bottom: 26, left: 32 }

const yMin = 50
const yMax = 130

const chartPoints = computed(() => {
  const list = heartRateEvents.value
  if (list.length === 0) return []
  const plotW = SVG_W - PAD.left - PAD.right
  const plotH = SVG_H - PAD.top - PAD.bottom
  return list.map((ev, i) => {
    const x = PAD.left + (list.length === 1 ? plotW / 2 : (i / (list.length - 1)) * plotW)
    const val = Number(ev.value)
    const clamped = Math.max(yMin, Math.min(yMax, val))
    const y = PAD.top + ((yMax - clamped) / (yMax - yMin)) * plotH
    return { x, y, val, time: formatTimeShort(ev.recorded_at), raw: ev }
  })
})

const polylineStr = computed(() => chartPoints.value.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '))

const areaPath = computed(() => {
  const pts = chartPoints.value
  if (pts.length < 2) return ''
  const baseY = SVG_H - PAD.bottom
  const line = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' L ')
  return `M ${pts[0].x.toFixed(1)},${baseY} L ${line} L ${pts[pts.length - 1].x.toFixed(1)},${baseY} Z`
})

const normalBand = computed(() => {
  const plotH = SVG_H - PAD.top - PAD.bottom
  const topY = PAD.top + ((yMax - 100) / (yMax - yMin)) * plotH
  const botY = PAD.top + ((yMax - 60) / (yMax - yMin)) * plotH
  return { y: topY, height: botY - topY }
})

const hoveredPoint = computed(() => {
  if (hoveredIndex.value === null) return null
  return chartPoints.value[hoveredIndex.value] ?? null
})
</script>

<template>
  <div class="space-y-4">
    <!-- Explicit RLS Notice for Doctor -->
    <section
      v-if="isDoctor"
      class="flex items-start gap-2.5 rounded-2xl border border-emerald-200 bg-emerald-50/80 p-3.5 text-xs text-emerald-950"
    >
      <Lock class="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
      <p class="leading-relaxed">
        列级与行级安全已生效：社区医生仅可读取获授权的心率、跌倒和 SOS 记录，所有地理坐标列均已剥离，无法反推老人行踪。
      </p>
    </section>

    <!-- Elder Quick SOS / Fall Action Buttons -->
    <section v-if="isElder" class="grid grid-cols-2 gap-2.5">
      <AppleButton variant="danger" size="lg" block @click="store.triggerElderDeviceEvent('sos')">
        <Siren class="h-4 w-4" aria-hidden="true" />
        <span>发起 SOS 求救</span>
      </AppleButton>
      <AppleButton variant="warning" size="lg" block @click="store.triggerElderDeviceEvent('fall')">
        <Activity class="h-4 w-4" aria-hidden="true" />
        <span>模拟跌倒上报</span>
      </AppleButton>
    </section>

    <!-- Heart Rate KPI Cards -->
    <section v-if="stats" class="grid grid-cols-3 gap-2.5">
      <div class="apple-card p-3">
        <div class="text-[11px] font-medium text-pg-ink-subtle">最新心率</div>
        <div class="tabular mt-1 font-mono text-xl font-bold text-zju-800">
          {{ stats.latest }}
          <span class="text-[10px] font-normal text-pg-ink-subtle">bpm</span>
        </div>
      </div>
      <div class="apple-card p-3">
        <div class="text-[11px] font-medium text-pg-ink-subtle">区间均值</div>
        <div class="tabular mt-1 font-mono text-xl font-bold text-pg-ink">
          {{ stats.avg }}
          <span class="text-[10px] font-normal text-pg-ink-subtle">bpm</span>
        </div>
      </div>
      <div class="apple-card p-3">
        <div class="text-[11px] font-medium text-pg-ink-subtle">最低 / 最高</div>
        <div class="tabular mt-1.5 font-mono text-sm font-bold text-pg-ink">
          {{ stats.min }} / {{ stats.max }}
        </div>
      </div>
    </section>

    <!-- Accessible SVG Heart Rate Chart -->
    <section class="apple-card p-4">
      <div class="mb-3 flex items-center justify-between gap-2">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <HeartPulse class="h-4 w-4 text-zju-800" aria-hidden="true" />
          <span>心率监测趋势</span>
        </h3>
        <span class="rounded-full bg-zju-50 px-2 py-0.5 text-[10px] font-semibold text-zju-800">
          参考区 60–100 bpm
        </span>
      </div>

      <div
        v-if="chartPoints.length === 0"
        class="rounded-2xl border border-dashed border-pg-border-strong bg-pg-canvas/60 px-3 py-6 text-center text-xs text-pg-ink-subtle"
      >
        {{ store.healthDeniedReason || '暂无心率采样记录' }}
      </div>

      <div v-else>
        <div class="relative">
          <svg
            :viewBox="`0 0 ${SVG_W} ${SVG_H}`"
            class="h-44 w-full overflow-visible"
            role="img"
            aria-label="心率时间趋势折线图"
          >
            <defs>
              <linearGradient id="zjuHrGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#003F88" stop-opacity="0.22" />
                <stop offset="100%" stop-color="#1A73E8" stop-opacity="0.01" />
              </linearGradient>
            </defs>

            <!-- Normal reference band (60-100 bpm) -->
            <rect
              :x="PAD.left"
              :y="normalBand.y"
              :width="SVG_W - PAD.left - PAD.right"
              :height="normalBand.height"
              rx="6"
              fill="#F2F7FE"
            />

            <!-- Grid lines -->
            <g v-for="tick in [60, 80, 100, 120]" :key="tick">
              <line
                :x1="PAD.left"
                :x2="SVG_W - PAD.right"
                :y1="PAD.top + ((yMax - tick) / (yMax - yMin)) * (SVG_H - PAD.top - PAD.bottom)"
                :y2="PAD.top + ((yMax - tick) / (yMax - yMin)) * (SVG_H - PAD.top - PAD.bottom)"
                stroke="#DCE5F1"
                stroke-dasharray="3 3"
              />
              <text
                :x="PAD.left - 7"
                :y="PAD.top + ((yMax - tick) / (yMax - yMin)) * (SVG_H - PAD.top - PAD.bottom) + 3"
                text-anchor="end"
                fill="#72859E"
                font-size="9"
                class="tabular font-mono"
              >
                {{ tick }}
              </text>
            </g>

            <!-- Area & Line -->
            <path v-if="areaPath" :d="areaPath" fill="url(#zjuHrGradient)" />
            <polyline
              :points="polylineStr"
              fill="none"
              stroke="#003F88"
              stroke-width="2.2"
              stroke-linejoin="round"
              stroke-linecap="round"
            />

            <!-- Interactive points (anomalies marked with distinct outer ring + red dot) -->
            <g v-for="(pt, idx) in chartPoints" :key="idx">
              <circle
                v-if="pt.val > 100"
                :cx="pt.x"
                :cy="pt.y"
                r="7"
                fill="#DC2626"
                fill-opacity="0.18"
              />
              <circle
                :cx="pt.x"
                :cy="pt.y"
                :r="hoveredIndex === idx ? 5.5 : pt.val > 100 ? 4 : 3.2"
                :fill="pt.val > 100 ? '#DC2626' : '#003F88'"
                stroke="#FFFFFF"
                stroke-width="2"
                class="cursor-pointer transition-all"
                tabindex="0"
                :aria-label="`${pt.time} 心率 ${pt.val} bpm${pt.val > 100 ? ' 偏高' : ''}`"
                @mouseenter="hoveredIndex = idx"
                @mouseleave="hoveredIndex = null"
                @focus="hoveredIndex = idx"
                @blur="hoveredIndex = null"
              />
            </g>

            <!-- X axis start / end -->
            <text :x="PAD.left" :y="SVG_H - 6" fill="#72859E" font-size="9" class="tabular font-mono">
              {{ chartPoints[0]?.time }}
            </text>
            <text
              :x="SVG_W - PAD.right"
              :y="SVG_H - 6"
              text-anchor="end"
              fill="#72859E"
              font-size="9"
              class="tabular font-mono"
            >
              {{ chartPoints[chartPoints.length - 1]?.time }}
            </text>
          </svg>

          <div
            v-if="hoveredPoint"
            class="mt-2 flex items-center justify-between rounded-xl bg-zju-50 px-3 py-1.5 text-xs"
          >
            <span class="tabular font-mono text-pg-ink-muted">{{ hoveredPoint.time }}</span>
            <span
              class="tabular font-bold"
              :class="hoveredPoint.val > 100 ? 'text-red-600' : 'text-zju-800'"
            >
              {{ hoveredPoint.val }} bpm {{ hoveredPoint.val > 100 ? '· 偏高' : '· 正常' }}
            </span>
          </div>
        </div>
      </div>
    </section>

    <!-- Fall / SOS Events Table -->
    <section class="apple-card p-4">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <AlertTriangle class="h-4 w-4 text-orange-500" aria-hidden="true" />
          <span>跌倒与求救事件</span>
        </h3>
        <span class="tabular text-[11px] font-medium text-pg-ink-subtle">{{ urgentEvents.length }} 条</span>
      </div>

      <div
        v-if="urgentEvents.length === 0"
        class="rounded-2xl border border-dashed border-pg-border-strong bg-pg-canvas/60 px-3 py-5 text-center text-xs text-pg-ink-subtle"
      >
        暂无跌倒或 SOS 事件记录
      </div>

      <div v-else class="overflow-x-auto">
        <table class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-pg-border text-[11px] text-pg-ink-subtle">
              <th class="py-2 font-semibold">时间</th>
              <th class="py-2 font-semibold">类型</th>
              <th class="py-2 font-semibold">坐标列</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="ev in urgentEvents"
              :key="ev.event_id"
              class="border-b border-pg-border/60 last:border-b-0"
            >
              <td class="tabular py-2.5 font-mono text-[11px] text-pg-ink-muted">
                {{ formatDateTimeCompact(ev.recorded_at) }}
              </td>
              <td class="py-2.5">
                <StatusPill :tone="ev.event_type === 'sos' ? 'danger' : 'orange'">
                  {{ ev.event_type === 'sos' ? 'SOS 求救' : '疑似跌倒' }}
                </StatusPill>
              </td>
              <td class="py-2.5 text-[11px] text-pg-ink-subtle">
                {{ isDoctor ? '已剥离 (RLS)' : '仅限告警视图' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
