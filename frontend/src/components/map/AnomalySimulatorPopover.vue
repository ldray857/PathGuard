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
    class="apple-glass-strong w-[min(92vw,340px)] rounded-3xl p-4"
    role="dialog"
    aria-label="异常事件模拟注入面板"
  >
    <div class="flex items-center justify-between gap-2 pb-3 border-b border-pg-border/80">
      <div class="flex items-center gap-2">
        <div class="flex h-8 w-8 items-center justify-center rounded-xl bg-zju-50 text-zju-800">
          <Zap class="h-4 w-4" aria-hidden="true" />
        </div>
        <div>
          <h3 class="text-sm font-bold text-pg-ink">异常事件模拟</h3>
          <p class="text-[11px] text-pg-ink-subtle">{{ isOffline ? '已断联，请先恢复手表连接' : '跳转时间轴将清除临时注入的事件' }}</p>
        </div>
      </div>
      <button
        type="button"
        class="apple-press flex h-8 w-8 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭异常模拟面板"
        @click="store.closeMapPopover()"
      >
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>

    <div class="mt-3 grid grid-cols-1 gap-2">
      <!-- GPS Drift -->
      <button
        type="button"
        class="apple-press flex items-center gap-3 rounded-2xl border border-violet-200/80 bg-violet-50/70 p-3 text-left transition-colors hover:bg-violet-100/70"
        :disabled="isOffline" :class="{ 'opacity-50': isOffline }"
        @click="trigger('drift')"
      >
        <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-violet-600 text-white shadow-sm">
          <Zap class="h-4 w-4" aria-hidden="true" />
        </div>
        <div class="min-w-0">
          <div class="text-xs font-bold text-violet-950">注入 GPS 漂移跳点</div>
          <div class="mt-0.5 text-[11px] text-violet-800/80">标记为 drift 并过滤，不误触发位置偏移</div>
        </div>
      </button>

      <!-- Disconnect / Reconnect -->
      <button
        type="button"
        class="apple-press flex items-center gap-3 rounded-2xl border p-3 text-left transition-colors"
        :class="
          isOffline
            ? 'border-emerald-200 bg-emerald-50/80 hover:bg-emerald-100/80'
            : 'border-slate-200 bg-slate-50/80 hover:bg-slate-100/80'
        "
        @click="trigger(isOffline ? 'reconnect' : 'disconnect')"
      >
        <div
          class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-white shadow-sm"
          :class="isOffline ? 'bg-emerald-600' : 'bg-slate-700'"
        >
          <Wifi v-if="isOffline" class="h-4 w-4" aria-hidden="true" />
          <WifiOff v-else class="h-4 w-4" aria-hidden="true" />
        </div>
        <div class="min-w-0">
          <div class="text-xs font-bold" :class="isOffline ? 'text-emerald-950' : 'text-slate-900'">
            {{ isOffline ? '恢复手表在线连接' : '模拟手表断联离线' }}
          </div>
          <div class="mt-0.5 text-[11px]" :class="isOffline ? 'text-emerald-800/80' : 'text-slate-600'">
            {{ isOffline ? '重新恢复定时定位与心跳上报' : '停止位置上报并检测超时离线提醒' }}
          </div>
        </div>
      </button>

      <!-- Urgent row: SOS + Fall -->
      <div class="grid grid-cols-2 gap-2">
        <button
          type="button"
          class="apple-press flex flex-col items-start gap-2 rounded-2xl border border-red-200 bg-red-50/80 p-3 text-left transition-colors hover:bg-red-100/80"
          :disabled="isOffline" :class="{ 'opacity-50': isOffline }"
        @click="trigger('sos')"
        >
          <div class="flex h-8 w-8 items-center justify-center rounded-xl bg-red-600 text-white shadow-sm">
            <Siren class="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <div class="text-xs font-bold text-red-950">SOS 求救</div>
            <div class="mt-0.5 text-[10px] text-red-800/80">直触三级紧急告警</div>
          </div>
        </button>

        <button
          type="button"
          class="apple-press flex flex-col items-start gap-2 rounded-2xl border border-orange-200 bg-orange-50/80 p-3 text-left transition-colors hover:bg-orange-100/80"
          :disabled="isOffline" :class="{ 'opacity-50': isOffline }"
        @click="trigger('fall')"
        >
          <div class="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-500 text-white shadow-sm">
            <Activity class="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <div class="text-xs font-bold text-orange-950">疑似跌倒</div>
            <div class="mt-0.5 text-[10px] text-orange-800/80">记录健康事件并升级</div>
          </div>
        </button>
      </div>

      <!-- Return to Corridor -->
      <button
        type="button"
        class="apple-press flex items-center gap-3 rounded-2xl border border-zju-200 bg-zju-50/80 p-3 text-left transition-colors hover:bg-zju-100/70"
        :disabled="isOffline" :class="{ 'opacity-50': isOffline }"
        @click="trigger('return_corridor')"
      >
        <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-zju-800 text-white shadow-sm">
          <CornerUpLeft class="h-4 w-4" aria-hidden="true" />
        </div>
        <div class="min-w-0">
          <div class="text-xs font-bold text-zju-950">模拟回归习惯走廊</div>
          <div class="mt-0.5 text-[11px] text-zju-800/80">连续 3 点回归，仅一级偏离自动解除</div>
        </div>
      </button>
    </div>
  </section>
</template>
