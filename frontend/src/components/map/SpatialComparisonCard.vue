<script setup lang="ts">
import { computed } from 'vue'
import { BarChart3, Lock, X } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatAreaWan, formatMeters } from '@/utils/format'
import StatusPill from '@/components/ui/StatusPill.vue'

const store = usePathGuardStore()

const corridorAreaM2 = computed(() => {
  if (store.simState?.corridor_area_m2) return store.simState.corridor_area_m2
  const feats = store.overview?.habit_corridors?.features ?? []
  const total = feats.reduce((sum, f) => sum + (Number(f.properties?.area_m2) || 0), 0)
  return total
})

const circleAreaM2 = computed(() => {
  return (
    store.simState?.circular_fence_area_m2 ??
    store.overview?.circular_fence?.area_m2 ??
    Math.PI * 615 * 615
  )
})

const areaRatio = computed(() => {
  if (corridorAreaM2.value <= 0) return 0
  return circleAreaM2.value / corridorAreaM2.value
})

const corridorBarPct = computed(() => {
  if (circleAreaM2.value <= 0 || !corridorAreaM2.value) return 0
  return Math.max(3, Math.min(100, (corridorAreaM2.value / circleAreaM2.value) * 100))
})

const distanceToCorridor = computed(() => store.simState?.distance_to_corridor_m ?? null)
const distanceToDanger = computed(() => store.simState?.distance_to_danger_m ?? null)
const distanceToHome = computed(() => store.simState?.distance_to_home_m ?? null)
const inCorridor = computed(() => store.simState?.in_corridor ?? null)
const inCircle = computed(() => store.simState?.in_circular_fence ?? null)

const showComparisonValues = computed(() => {
  return (
    store.currentRole === 'elder' ||
    store.currentRole === 'family' ||
    Boolean(store.acceptedTaskWithGuidance)
  )
})
</script>

<template>
  <section
    class="apple-glass-strong w-[min(92vw,340px)] rounded-3xl p-4"
    role="dialog"
    aria-label="习惯走廊与圆形围栏实时对比"
  >
    <div class="flex items-center justify-between gap-2 pb-3 border-b border-pg-border/80">
      <div class="flex items-center gap-2">
        <div class="flex h-8 w-8 items-center justify-center rounded-xl bg-zju-50 text-zju-800">
          <BarChart3 class="h-4 w-4" aria-hidden="true" />
        </div>
        <div>
          <h3 class="text-sm font-bold text-pg-ink">习惯走廊 vs 圆形围栏</h3>
          <p class="text-[11px] text-pg-ink-subtle">EPSG:4549 平面投影面积与距离对比</p>
        </div>
      </div>
      <button
        type="button"
        class="apple-press flex h-8 w-8 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭走廊对比卡片"
        @click="store.closeMapPopover()"
      >
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>

    <!-- Key Reduction Highlight -->
    <div class="mt-3 flex items-center justify-between rounded-2xl bg-zju-50/80 px-3.5 py-2.5 border border-zju-100">
      <span class="text-xs font-medium text-zju-900">圆形围栏面积 / 走廊面积</span>
      <span class="tabular font-mono text-base font-bold text-zju-800">
        {{ areaRatio ? areaRatio.toFixed(1) + ' 倍' : '暂无可用走廊' }}
      </span>
    </div>

    <!-- Area Ratio Bars -->
    <div class="mt-3.5 space-y-3 text-xs">
      <div>
        <div class="flex items-center justify-between">
          <span class="font-semibold text-zju-900">时空习惯走廊 (ST_Area)</span>
          <span class="tabular font-mono font-bold text-zju-800">{{ formatAreaWan(corridorAreaM2) }}</span>
        </div>
        <div class="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-zju-50">
          <div
            class="h-full rounded-full bg-gradient-to-r from-zju-800 to-zju-500 transition-all duration-300"
            :style="{ width: `${corridorBarPct}%` }"
          />
        </div>
      </div>

      <div>
        <div class="flex items-center justify-between">
          <span class="text-pg-ink-muted">传统 615m 圆形围栏</span>
          <span class="tabular font-mono font-medium text-pg-ink-muted">{{ formatAreaWan(circleAreaM2) }}</span>
        </div>
        <div class="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-pg-muted">
          <div class="h-full w-full rounded-full bg-slate-300" />
        </div>
      </div>
    </div>

    <!-- Live Distance Telemetry -->
    <div v-if="showComparisonValues" class="mt-4 space-y-2.5 border-t border-pg-border/80 pt-3.5">
      <div class="grid grid-cols-2 gap-2.5">
        <div class="rounded-2xl bg-pg-canvas px-3 py-2.5 border border-pg-border/70">
          <div class="text-[11px] text-pg-ink-subtle">距走廊 ST_Distance</div>
          <div
            class="tabular mt-0.5 font-mono text-sm font-bold"
            :class="distanceToCorridor != null && distanceToCorridor > 0 ? 'text-orange-600' : 'text-zju-800'"
          >
            {{ formatMeters(distanceToCorridor) }}
          </div>
        </div>
        <div class="rounded-2xl bg-pg-canvas px-3 py-2.5 border border-pg-border/70">
          <div class="text-[11px] text-pg-ink-subtle">距最近风险区</div>
          <div
            class="tabular mt-0.5 font-mono text-sm font-bold"
            :class="distanceToDanger != null && distanceToDanger <= 15 ? 'text-red-600' : 'text-pg-ink'"
          >
            {{ formatMeters(distanceToDanger) }}
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-pg-canvas px-3 py-2 border border-pg-border/70">
        <StatusPill :tone="inCorridor === false ? 'warning' : 'zju'" dot>
          {{ inCorridor === false ? '已偏离走廊' : '走廊范围内' }}
        </StatusPill>
        <StatusPill :tone="inCircle === false ? 'danger' : 'neutral'">
          {{ inCircle === false ? '已出 615m 圆' : '仍在 615m 圆内' }}
        </StatusPill>
      </div>

      <div
        v-if="distanceToHome != null"
        class="flex items-center justify-between px-1 text-[11px] text-pg-ink-subtle"
      >
        <span>{{ store.selectedElderId===1?'距家庭住址直线距离':'距模拟起点直线距离' }}</span>
        <span class="tabular font-mono font-semibold text-pg-ink">{{ formatMeters(distanceToHome) }}</span>
      </div>
    </div>

    <div
      v-else
      class="mt-4 flex items-center gap-2 rounded-2xl bg-pg-muted/80 px-3 py-2.5 text-[11px] text-pg-ink-muted"
    >
      <Lock class="h-3.5 w-3.5 shrink-0 text-zju-700" aria-hidden="true" />
      <span>当前角色受 RLS 保护，实时空间偏离距离已自动隐藏。</span>
    </div>
  </section>
</template>
