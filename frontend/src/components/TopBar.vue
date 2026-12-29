<script setup lang="ts">
import { computed } from 'vue'
import {
  BatteryCharging,
  Clock,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  WifiOff
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { ALERT_LEVEL_META, formatTimeShort } from '@/utils/format'

const store = usePathGuardStore()

const simClock = computed(() => {
  const raw = store.simState?.sim_time ?? store.effectiveLatestState?.last_valid_at
  return raw ? formatTimeShort(raw) : '08:00:00'
})

const isOffline = computed(() => {
  return Boolean(store.simState?.offline || store.effectiveLatestState?.offline)
})

const batteryText = computed(() => {
  const b = store.effectiveLatestState?.battery
  return typeof b === 'number' ? `${b}%` : '--'
})

const activeLevel = computed(() => store.activeAlert?.level ?? null)
const activeLevelMeta = computed(() => (activeLevel.value ? ALERT_LEVEL_META[activeLevel.value] : null))
</script>

<template>
  <header
    class="relative z-30 flex h-12 shrink-0 items-center justify-between gap-3 border-b border-slate-200/90 bg-white px-4"
  >
    <!-- Brand + Data Source + Active Subject -->
    <div class="flex min-w-0 items-center gap-2.5">
      <div
        class="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-zju-800 text-white"
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="2.1">
          <path d="M5 18c2-6 5-9 7-9s3 2 7-4" stroke-linecap="round" stroke-linejoin="round" />
          <circle cx="5" cy="18" r="2" fill="currentColor" stroke="none" />
          <path d="M16 5h3v3" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </div>

      <h1 class="truncate text-sm font-bold tracking-tight text-slate-900">
        知归
        <span class="ml-1 text-xs font-medium text-slate-400">PathGuard</span>
      </h1>

      <span
        class="rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium"
        :class="
          store.dataMode === 'postgres'
            ? 'border-zju-200 bg-zju-50 text-zju-800'
            : 'border-amber-200 bg-amber-50 text-amber-800'
        "
      >
        {{ store.dataMode === 'postgres' ? 'PostGIS' : 'MOCK' }}
      </span>

      <template v-if="store.overview?.elder.name">
        <span class="hidden h-3.5 w-px bg-slate-200 sm:inline-block" aria-hidden="true" />
        <span class="hidden truncate text-xs font-medium text-slate-600 sm:inline-block">
          {{ store.overview.elder.name }}
        </span>
      </template>
    </div>

    <!-- Center Live Telemetry -->
    <div class="hidden items-center gap-4 text-xs md:flex">
      <div class="flex items-center gap-1.5 text-slate-700">
        <Clock class="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
        <span class="tabular font-mono font-semibold text-slate-900">{{ simClock }}</span>
      </div>

      <span class="h-3.5 w-px bg-slate-200" aria-hidden="true" />

      <div class="flex items-center gap-2">
        <span
          v-if="isOffline"
          class="inline-flex items-center gap-1 font-medium text-red-700"
        >
          <WifiOff class="h-3.5 w-3.5" aria-hidden="true" />
          <span>手表离线</span>
        </span>
        <span v-else class="inline-flex items-center gap-1.5 text-slate-700">
          <span class="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
          <span>在线</span>
        </span>

        <span
          v-if="store.canSeeElderLocation && !isOffline"
          class="inline-flex items-center gap-0.5 tabular text-slate-500"
        >
          <BatteryCharging class="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
          <span>{{ batteryText }}</span>
        </span>
      </div>

      <span class="h-3.5 w-px bg-slate-200" aria-hidden="true" />

      <span
        v-if="activeLevelMeta"
        class="inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold"
        :class="activeLevelMeta.chipClass"
      >
        <span
          class="h-1.5 w-1.5 rounded-full"
          :class="
            activeLevel === 3
              ? 'bg-red-600 animate-pulse'
              : activeLevel === 2
                ? 'bg-orange-500'
                : 'bg-amber-500'
          "
          aria-hidden="true"
        />
        <span>{{ activeLevelMeta.shortLabel }}</span>
      </span>
      <span v-else class="text-xs font-medium text-emerald-700">
        状态平稳
      </span>
    </div>

    <!-- Right Actions -->
    <div class="flex shrink-0 items-center gap-1.5">
      <span
        class="mr-1 hidden h-2 w-2 rounded-full sm:inline-block"
        :class="
          store.sseState === 'open'
            ? 'bg-emerald-500'
            : store.sseState === 'reconnecting' || store.sseState === 'connecting'
              ? 'bg-amber-500 animate-pulse'
              : 'bg-slate-300'
        "
        :title="`实时推送：${store.sseState}`"
      />

      <button
        type="button"
        class="apple-press flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900"
        title="刷新数据"
        aria-label="刷新数据"
        @click="store.refreshDynamicData(true)"
      >
        <RefreshCw class="h-3.5 w-3.5" :class="store.loading ? 'animate-spin text-zju-800' : ''" aria-hidden="true" />
      </button>

      <button
        type="button"
        class="apple-press inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors"
        :class="
          store.inspectorOpen
            ? 'border-zju-200 bg-zju-50 text-zju-800 hover:bg-zju-100/80'
            : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50'
        "
        :aria-expanded="store.inspectorOpen"
        aria-label="展开或收起右侧守护面板"
        @click="store.inspectorOpen = !store.inspectorOpen"
      >
        <PanelRightClose v-if="store.inspectorOpen" class="h-3.5 w-3.5" aria-hidden="true" />
        <PanelRightOpen v-else class="h-3.5 w-3.5" aria-hidden="true" />
        <span class="hidden sm:inline">{{ store.inspectorOpen ? '收起侧栏' : '展开侧栏' }}</span>
      </button>
    </div>
  </header>
</template>
