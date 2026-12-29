<script setup lang="ts">
import { computed } from 'vue'
import {
  Activity,
  CornerUpLeft,
  Siren,
  Wifi,
  WifiOff,
  X,
  Zap
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import type { InjectionType } from '@/types/api'

const store = usePathGuardStore()
const isOffline = computed(() => Boolean(store.simState?.offline))

function trigger(type: InjectionType) {
  void store.injectEvent(type)
}
</script>

<template>
  <section
    class="apple-glass-strong w-[min(90vw,300px)] rounded-2xl p-3.5"
    role="dialog"
    aria-label="异常事件模拟注入面板"
  >
    <div class="flex items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-zju-50 text-zju-800">
          <Zap class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-slate-900">异常事件模拟</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭异常模拟面板"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <div class="mt-2.5 grid grid-cols-2 gap-2">
      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-2xl border border-violet-200/80 bg-violet-50/75 px-3 py-2.5 text-left hover:bg-violet-100/75"
        :disabled="isOffline"
        :class="{ 'opacity-50': isOffline }"
        @click="trigger('drift')"
      >
        <Zap class="h-4 w-4 shrink-0 text-violet-600" aria-hidden="true" />
        <span class="text-xs font-bold text-violet-950">GPS 漂移</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-2xl border px-3 py-2.5 text-left"
        :class="
          isOffline
            ? 'border-emerald-200 bg-emerald-50/80 text-emerald-950 hover:bg-emerald-100/80'
            : 'border-slate-200 bg-slate-50/80 text-slate-900 hover:bg-slate-100/80'
        "
        @click="trigger(isOffline ? 'reconnect' : 'disconnect')"
      >
        <Wifi v-if="isOffline" class="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
        <WifiOff v-else class="h-4 w-4 shrink-0 text-slate-700" aria-hidden="true" />
        <span class="text-xs font-bold">{{ isOffline ? '恢复重连' : '手表断联' }}</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-2xl border border-red-200 bg-red-50/80 px-3 py-2.5 text-left hover:bg-red-100/80"
        :disabled="isOffline"
        :class="{ 'opacity-50': isOffline }"
        @click="trigger('sos')"
      >
        <Siren class="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
        <span class="text-xs font-bold text-red-950">SOS 求救</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-2xl border border-orange-200 bg-orange-50/80 px-3 py-2.5 text-left hover:bg-orange-100/80"
        :disabled="isOffline"
        :class="{ 'opacity-50': isOffline }"
        @click="trigger('fall')"
      >
        <Activity class="h-4 w-4 shrink-0 text-orange-600" aria-hidden="true" />
        <span class="text-xs font-bold text-orange-950">疑似跌倒</span>
      </button>

      <button
        type="button"
        class="apple-press col-span-2 flex items-center justify-center gap-2 rounded-2xl border border-zju-200 bg-zju-50/80 px-3 py-2.5 hover:bg-zju-100/70"
        :disabled="isOffline"
        :class="{ 'opacity-50': isOffline }"
        @click="trigger('return_corridor')"
      >
        <CornerUpLeft class="h-4 w-4 shrink-0 text-zju-800" aria-hidden="true" />
        <span class="text-xs font-bold text-zju-950">回归习惯走廊</span>
      </button>
    </div>
  </section>
</template>
