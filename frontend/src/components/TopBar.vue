<script setup lang="ts">
import { computed } from 'vue'
import {
  BatteryCharging,
  Clock,
  Database,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ShieldCheck,
  Wifi,
  WifiOff
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { ALERT_LEVEL_META, formatTimeShort } from '@/utils/format'
import StatusPill from '@/components/ui/StatusPill.vue'
import AccountSwitcher from '@/components/AccountSwitcher.vue'

defineEmits<{walks: []}>()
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

const alertTone = computed(() => {
  if (activeLevel.value === 3) return 'danger'
  if (activeLevel.value === 2) return 'orange'
  if (activeLevel.value === 1) return 'warning'
  return 'zju'
})
</script>

<template>
  <header
    class="relative z-30 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-pg-border/80 bg-white/90 px-4 backdrop-blur-xl sm:px-5"
  >
    <!-- Brand Crest -->
    <div class="flex min-w-0 items-center gap-3">
      <div
        class="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-zju-700 to-zju-900 text-white shadow-apple-pill"
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M5 18c2-6 5-9 7-9s3 2 7-4" stroke-linecap="round" stroke-linejoin="round" />
          <circle cx="5" cy="18" r="2" fill="currentColor" stroke="none" />
          <path d="M16 5h3v3" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M4 13c3-4 6-6 9-6 2 0 4 1 7-2" stroke-opacity="0.35" stroke-width="5" stroke-linecap="round" />
        </svg>
      </div>
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h1 class="truncate text-base font-bold tracking-tight text-pg-ink">
            知归 <span class="font-semibold text-zju-800">PathGuard</span>
          </h1>
          <StatusPill
            :tone="store.dataMode === 'postgres' ? 'zju' : 'warning'"
            :title="store.dataMode === 'postgres' ? '已连接 PostgreSQL + PostGIS' : '当前运行于内置模拟模式'"
          >
            <Database class="h-3 w-3" aria-hidden="true" />
            <span class="font-mono text-[10px]">{{ store.dataMode === 'postgres' ? 'PostGIS' : 'MOCK' }}</span>
          </StatusPill>
        </div>
        <p class="hidden truncate text-[11px] text-pg-ink-subtle sm:block">
          杭州 · {{ store.overview?.elder.name || "守护工作台" }} · 模拟数据 · 北京时间
        </p>
      </div>
    </div>

    <button class="shrink-0 rounded-full bg-zju-800 px-3 py-2 text-xs font-semibold text-white hover:bg-zju-700" @click="$emit('walks')">
      离线轨迹预览
    </button>

    <!-- Center Telemetry Capsules -->
    <div class="hidden items-center gap-2 xl:flex">
      <div
        class="flex h-9 items-center gap-2 rounded-full border border-pg-border bg-pg-canvas/85 px-3.5 text-xs"
        title="模拟时钟（所有时空判定均按模拟时间推进）"
      >
        <Clock class="h-3.5 w-3.5 text-zju-800" aria-hidden="true" />
        <span class="tabular font-mono font-bold text-pg-ink">{{ simClock }}</span>
        <span class="tabular text-[11px] text-pg-ink-subtle">
          #{{ (store.simState?.current_index ?? 0) + 1 }}/{{ store.simState?.total_points ?? 181 }}
        </span>
      </div>

      <StatusPill :tone="isOffline ? 'danger' : 'safe'" dot :dot-pulse="!isOffline">
        <WifiOff v-if="isOffline" class="h-3.5 w-3.5" aria-hidden="true" />
        <Wifi v-else class="h-3.5 w-3.5" aria-hidden="true" />
        <span>{{ isOffline ? '手表离线' : '手表在线' }}</span>
        <span
          v-if="store.canSeeElderLocation"
          class="ml-0.5 inline-flex items-center gap-0.5 opacity-85"
        >
          <BatteryCharging class="h-3 w-3" aria-hidden="true" />
          <span class="tabular">{{ batteryText }}</span>
        </span>
      </StatusPill>

      <StatusPill :tone="alertTone" :dot="Boolean(activeLevelMeta)" :dot-pulse="activeLevel === 3">
        <ShieldCheck v-if="!activeLevelMeta" class="h-3.5 w-3.5" aria-hidden="true" />
        <span v-if="activeLevelMeta" class="font-mono">{{ activeLevelMeta.code }}</span>
        <span>{{ activeLevelMeta ? activeLevelMeta.shortLabel : '状态正常' }}</span>
      </StatusPill>
    </div>

    <!-- Right Action Buttons + Account Switcher -->
    <div class="flex shrink-0 items-center gap-2">
      <!-- Live SSE Status -->
      <div
        class="hidden h-9 items-center gap-1.5 rounded-full border border-pg-border bg-pg-canvas/70 px-3 text-[11px] font-medium text-pg-ink-muted 2xl:flex"
        :title="`实时推送状态：${store.sseState}`"
      >
        <span
          class="h-2 w-2 rounded-full"
          :class="
            store.sseState === 'open'
              ? 'bg-emerald-500'
              : store.sseState === 'reconnecting' || store.sseState === 'connecting'
                ? 'bg-amber-500 animate-pulse'
                : 'bg-slate-400'
          "
        />
        <span>{{
          store.sseState === 'open'
            ? '实时连接'
            : store.sseState === 'reconnecting'
              ? '重连中'
              : store.sseState === 'connecting'
                ? '连接中'
                : '未连接'
        }}</span>
      </div>

      <!-- Refresh Button -->
      <button
        type="button"
        class="apple-press flex h-10 w-10 items-center justify-center rounded-full border border-pg-border bg-white text-pg-ink-muted shadow-apple-sm hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
        title="立即刷新空间与告警数据"
        aria-label="刷新数据"
        @click="store.refreshDynamicData(true)"
      >
        <RefreshCw class="h-4 w-4" :class="store.loading ? 'animate-spin text-zju-800' : ''" aria-hidden="true" />
      </button>

      <!-- Inspector Panel Toggle Button -->
      <button
        type="button"
        class="apple-press inline-flex h-10 items-center gap-1.5 rounded-full border px-3.5 text-xs font-semibold shadow-apple-sm transition-all"
        :class="
          store.inspectorOpen
            ? 'border-zju-200 bg-zju-50 text-zju-800 hover:bg-zju-100'
            : 'border-pg-border bg-white text-pg-ink hover:border-zju-200 hover:text-zju-800'
        "
        :aria-expanded="store.inspectorOpen"
        aria-label="展开或收起右侧守护面板"
        @click="store.inspectorOpen = !store.inspectorOpen"
      >
        <PanelRightClose v-if="store.inspectorOpen" class="h-4 w-4" aria-hidden="true" />
        <PanelRightOpen v-else class="h-4 w-4" aria-hidden="true" />
        <span class="hidden sm:inline">{{ store.inspectorOpen ? '收起面板' : '工作台' }}</span>
      </button>

      <!-- 7-User Demo Account Switcher -->
      <AccountSwitcher />
    </div>
  </header>
</template>
