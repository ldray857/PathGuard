<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useDraggable } from '@vueuse/core'
import { ChevronDown, ChevronUp, GripHorizontal, Pause, Play, Users } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import type { WalkerState } from '@/api/client'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const people = computed(() => store.users.filter((u) => u.role === 'elder' && u.elder_id))
const family = computed(
  () => store.currentRole === 'family' && people.value.length > 1 && !!store.simState?.playback_enabled
)
const mode = ref(0)
const modes = ['日常出行', '走错路', '偏离后停留']
const changed = computed(() => mode.value !== store.simState?.scenario)

const name = (id: number) => people.value.find((p) => p.elder_id === id)?.name

function status(w: WalkerState) {
  if (w.offline) return '断联'
  if (w.status === 'idle') return '待出发'
  const label = w.status === 'finished' ? '结束' : w.status === 'paused' ? '暂停' : '行走'
  return label + ' ' + Math.round((100 * w.current_index) / Math.max(1, w.total_points - 1)) + '%'
}

const maxAlertLevel = computed(() =>
  store.walkers.reduce((m, w) => Math.max(m, w.level ?? 0), 0)
)

watch(
  [() => store.selectedElderId, () => store.simState?.scenario],
  () => {
    mode.value = store.simState?.scenario ?? 0
  },
  { immediate: true }
)

watch(
  family,
  (active, _, cleanup) => {
    if (!active) return
    void store.refreshWalkers()
    const timer = window.setInterval(() => void store.refreshWalkers(), 1000)
    cleanup(() => window.clearInterval(timer))
  },
  { immediate: true }
)

// Draggable floating dock
const dockRef = ref<HTMLElement | null>(null)
const handleRef = ref<HTMLElement | null>(null)
const dragged = ref(false)
const { x, y } = useDraggable(dockRef, {
  handle: handleRef,
  preventDefault: true,
  onStart: () => {
    dragged.value = true
  }
})

watch(
  () => prefs.layoutResetSeq,
  () => {
    dragged.value = false
  }
)

const dockStyle = computed(() => {
  if (!dragged.value) return undefined
  const clampedX = Math.max(12, Math.min(window.innerWidth - 240, x.value))
  const clampedY = Math.max(56, Math.min(window.innerHeight - 80, y.value))
  return {
    position: 'fixed' as const,
    left: `${clampedX}px`,
    top: `${clampedY}px`
  }
})
</script>

<template>
  <section
    v-if="family && !prefs.zenMode"
    ref="dockRef"
    :style="dockStyle"
    :class="dragged ? 'z-[455]' : 'pg-drawer-shift absolute left-4 top-[62px] z-[425] max-w-[calc(100%-2rem)]'"
    class="apple-glass-strong pointer-events-auto rounded-xl px-2.5 py-2 text-xs transition-shadow"
    aria-label="工作台场景"
  >
    <!-- Collapsed Mini Pill -->
    <div v-if="prefs.sceneCollapsed" class="flex items-center gap-2">
      <button
        ref="handleRef"
        type="button"
        class="cursor-grab text-pg-ink-subtle hover:text-pg-ink active:cursor-grabbing"
        aria-label="拖动多老人场景条"
      >
        <GripHorizontal class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <Users class="h-3.5 w-3.5 text-zju-800" aria-hidden="true" />
      <span class="font-bold text-pg-ink">{{ name(store.selectedElderId) }}</span>
      <span class="rounded-full bg-pg-muted px-1.5 py-0.5 text-[10px] font-semibold text-pg-ink-muted">
        {{ store.walkers.length }}人
      </span>
      <span
        v-if="maxAlertLevel"
        class="rounded-full bg-red-50 px-1.5 py-0.5 font-mono text-[10px] font-bold text-red-700"
      >
        L{{ maxAlertLevel }}
      </span>
      <button
        type="button"
        class="apple-press flex h-6 w-6 items-center justify-center rounded-full bg-pg-muted/80 text-pg-ink-muted hover:text-zju-800"
        aria-label="展开多老人控制"
        @click="prefs.sceneCollapsed = false"
      >
        <ChevronDown class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <!-- Expanded Compact Multi-Elder Bar -->
    <div v-else class="space-y-1.5">
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          ref="handleRef"
          type="button"
          class="flex h-7 w-5 cursor-grab items-center justify-center rounded-lg text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink active:cursor-grabbing"
          title="拖动"
          aria-label="拖动多老人场景条"
        >
          <GripHorizontal class="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        <button
          v-for="w in store.walkers"
          :key="w.elder_id"
          type="button"
          :disabled="store.switchingScene"
          :aria-pressed="!store.showAll && w.elder_id === store.selectedElderId"
          class="apple-press inline-flex h-7 items-center gap-1 rounded-xl border px-2.5 text-[11px] font-semibold transition-colors"
          :class="
            w.elder_id === store.selectedElderId
              ? 'border-zju-500 bg-zju-50 text-zju-900'
              : 'border-pg-border bg-white/85 text-pg-ink hover:border-zju-200'
          "
          @click="store.focusPerson(w.elder_id)"
        >
          <span>{{ name(w.elder_id) }}</span>
          <span class="tabular font-normal text-pg-ink-muted">{{ status(w) }}</span>
          <b v-if="w.level" class="font-mono text-[10px] text-red-600">L{{ w.level }}</b>
        </button>

        <div class="ml-auto flex items-center gap-1">
          <button
            type="button"
            class="apple-press inline-flex h-7 items-center gap-1 rounded-xl bg-zju-800 px-2.5 text-[11px] font-semibold text-white hover:bg-zju-900 disabled:opacity-50"
            :disabled="store.switchingScene"
            @click="store.controlGroup('start')"
          >
            <Play class="h-3 w-3 fill-current" aria-hidden="true" />
            <span>全部运行</span>
          </button>
          <button
            type="button"
            class="apple-press inline-flex h-7 items-center gap-1 rounded-xl border border-pg-border bg-white px-2.5 text-[11px] font-semibold text-pg-ink hover:bg-pg-muted disabled:opacity-50"
            :disabled="store.switchingScene"
            @click="store.controlGroup('pause')"
          >
            <Pause class="h-3 w-3" aria-hidden="true" />
            <span>全部暂停</span>
          </button>
          <button
            type="button"
            class="apple-press inline-flex h-7 items-center rounded-xl border border-pg-border bg-white px-2.5 text-[11px] font-semibold text-pg-ink hover:bg-pg-muted"
            @click="store.showAll ? store.requestFitCore() : (store.showAll = true)"
          >
            {{ store.showAll ? '返回单人' : '实库总览' }}
          </button>
          <button
            type="button"
            class="apple-press flex h-7 w-7 items-center justify-center rounded-xl text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
            title="折叠"
            aria-label="折叠多老人控制"
            @click="prefs.sceneCollapsed = true"
          >
            <ChevronUp class="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <!-- Compact Scenario Row -->
      <div class="flex flex-wrap items-center gap-2 pl-6 text-[11px]">
        <span class="font-bold text-pg-ink">
          {{ name(store.selectedElderId) }} · {{ store.overview?.elder.community }}
        </span>
        <template v-if="store.selectedElderId !== 1">
          <select
            v-model="mode"
            aria-label="选择场景"
            class="apple-input h-6 py-0 pl-2 pr-6 text-[11px]"
          >
            <option v-for="(m, i) in modes" :key="m" :value="i">{{ m }}</option>
          </select>
          <button
            v-if="changed"
            type="button"
            :disabled="store.switchingScene"
            class="apple-press rounded-lg bg-zju-800 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-zju-900"
            @click="store.chooseScene(store.selectedElderId, mode)"
          >
            载入场景
          </button>
        </template>
        <span v-else class="rounded-md bg-red-50 px-2 py-0.5 text-[10px] font-medium text-red-700">
          小河直街临水示例
        </span>
      </div>
    </div>
  </section>
</template>
