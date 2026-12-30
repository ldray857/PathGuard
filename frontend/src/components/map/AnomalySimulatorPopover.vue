<script setup lang="ts">
import { computed } from 'vue'
import {
  Activity,
  CornerUpLeft,
  HandHelping,
  Siren,
  Wifi,
  WifiOff,
  X,
  Zap
} from 'lucide-vue-next'
import {
  PopoverClose,
  PopoverContent,
  PopoverPortal,
  PopoverRoot,
  PopoverTrigger,
  TooltipContent,
  TooltipPortal,
  TooltipProvider,
  TooltipRoot,
  TooltipTrigger
} from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import type { InjectionType } from '@/types/api'

const props = withDefaults(
  defineProps<{
    inline?: boolean
  }>(),
  {
    inline: false
  }
)

const store = usePathGuardStore()
const isOffline = computed(() => Boolean(store.simState?.offline))

const isOpen = computed({
  get: () => store.activeMapPopover === 'simulate',
  set: (v: boolean) => {
    if (v) store.activeMapPopover = 'simulate'
    else if (store.activeMapPopover === 'simulate') store.closeMapPopover()
  }
})

function trigger(type: string) {
  void store.injectEvent(type as InjectionType)
}
</script>

<template>
  <section
    v-if="props.inline"
    class="apple-glass-strong w-[min(90vw,308px)] rounded-2xl p-3.5"
    role="dialog"
    aria-label="事件模拟"
  >
    <div class="flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-[#0F5C78]">
          <Zap class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-slate-900">事件模拟</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
        aria-label="关闭事件模拟面板"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <div class="mt-2.5 grid grid-cols-2 gap-2">
      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50/85 px-3 py-2 text-left hover:bg-amber-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('assist')"
      >
        <HandHelping class="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
        <div class="min-w-0">
          <div class="text-xs font-bold text-amber-950">普通求助</div>
          <div class="text-[10px] text-amber-700">护送回家</div>
        </div>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-xl border border-red-200 bg-red-50/85 px-3 py-2 text-left hover:bg-red-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('sos')"
      >
        <Siren class="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
        <div class="min-w-0">
          <div class="text-xs font-bold text-red-950">SOS 求助</div>
          <div class="text-[10px] text-red-700">打车送医</div>
        </div>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-xl border border-orange-200 bg-orange-50/85 px-3 py-2 text-left hover:bg-orange-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('fall')"
      >
        <Activity class="h-4 w-4 shrink-0 text-orange-600" aria-hidden="true" />
        <span class="text-xs font-bold text-orange-950">疑似跌倒</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-xl border border-violet-200/80 bg-violet-50/80 px-3 py-2 text-left hover:bg-violet-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('drift')"
      >
        <Zap class="h-4 w-4 shrink-0 text-violet-600" aria-hidden="true" />
        <span class="text-xs font-bold text-violet-950">GPS 漂移</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-xl border px-3 py-2 text-left"
        :class="
          isOffline
            ? 'border-emerald-200 bg-emerald-50/80 text-emerald-950 hover:bg-emerald-100/80'
            : 'border-slate-200 bg-slate-50/85 text-slate-900 hover:bg-slate-100/80'
        "
        @click="trigger(isOffline ? 'reconnect' : 'disconnect')"
      >
        <Wifi v-if="isOffline" class="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
        <WifiOff v-else class="h-4 w-4 shrink-0 text-slate-600" aria-hidden="true" />
        <span class="text-xs font-bold">{{ isOffline ? '恢复重连' : '手表断联' }}</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50/80 px-3 py-2 text-left hover:bg-sky-100/75 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('return_corridor')"
      >
        <CornerUpLeft class="h-4 w-4 shrink-0 text-[#0F5C78]" aria-hidden="true" />
        <span class="text-xs font-bold text-sky-950">回归走廊</span>
      </button>
    </div>
  </section>

  <TooltipProvider v-else :delay-duration="220">
    <PopoverRoot v-model:open="isOpen">
      <TooltipRoot>
        <TooltipTrigger as-child>
          <PopoverTrigger
            class="apple-press flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200/80 bg-white/95 text-slate-700 shadow-sm backdrop-blur-md hover:border-slate-300 hover:bg-sky-50/70 hover:text-[#0F5C78] data-[state=open]:border-[#0F5C78] data-[state=open]:bg-sky-50 data-[state=open]:text-[#0F5C78]"
            aria-label="事件模拟"
          >
            <Zap class="h-4 w-4" aria-hidden="true" />
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent
            side="left"
            :side-offset="6"
            class="z-[1150] rounded-lg bg-slate-900/90 px-2 py-1 text-[11px] font-medium text-white shadow-md backdrop-blur-sm"
          >
            事件模拟
          </TooltipContent>
        </TooltipPortal>
      </TooltipRoot>

      <PopoverPortal>
        <PopoverContent
          side="left"
          align="end"
          :side-offset="10"
          :collision-padding="12"
          class="pg-popover-anim apple-glass-strong z-[1100] w-[min(90vw,308px)] rounded-2xl p-3.5 outline-none"
        >
          <div class="flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
            <div class="flex items-center gap-2">
              <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-[#0F5C78]">
                <Zap class="h-3.5 w-3.5" aria-hidden="true" />
              </div>
              <h3 class="text-xs font-bold text-slate-900">事件模拟</h3>
            </div>
            <PopoverClose
              class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              aria-label="关闭事件模拟面板"
            >
              <X class="h-3.5 w-3.5" aria-hidden="true" />
            </PopoverClose>
          </div>

          <div class="mt-2.5 grid grid-cols-2 gap-2">
            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50/85 px-3 py-2 text-left hover:bg-amber-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('assist')"
            >
              <HandHelping class="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
              <div class="min-w-0">
                <div class="text-xs font-bold text-amber-950">普通求助</div>
                <div class="text-[10px] text-amber-700">护送回家</div>
              </div>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-xl border border-red-200 bg-red-50/85 px-3 py-2 text-left hover:bg-red-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('sos')"
            >
              <Siren class="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
              <div class="min-w-0">
                <div class="text-xs font-bold text-red-950">SOS 求助</div>
                <div class="text-[10px] text-red-700">打车送医</div>
              </div>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-xl border border-orange-200 bg-orange-50/85 px-3 py-2 text-left hover:bg-orange-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('fall')"
            >
              <Activity class="h-4 w-4 shrink-0 text-orange-600" aria-hidden="true" />
              <span class="text-xs font-bold text-orange-950">疑似跌倒</span>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-xl border border-violet-200/80 bg-violet-50/80 px-3 py-2 text-left hover:bg-violet-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('drift')"
            >
              <Zap class="h-4 w-4 shrink-0 text-violet-600" aria-hidden="true" />
              <span class="text-xs font-bold text-violet-950">GPS 漂移</span>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-xl border px-3 py-2 text-left"
              :class="
                isOffline
                  ? 'border-emerald-200 bg-emerald-50/80 text-emerald-950 hover:bg-emerald-100/80'
                  : 'border-slate-200 bg-slate-50/85 text-slate-900 hover:bg-slate-100/80'
              "
              @click="trigger(isOffline ? 'reconnect' : 'disconnect')"
            >
              <Wifi v-if="isOffline" class="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
              <WifiOff v-else class="h-4 w-4 shrink-0 text-slate-600" aria-hidden="true" />
              <span class="text-xs font-bold">{{ isOffline ? '恢复重连' : '手表断联' }}</span>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50/80 px-3 py-2 text-left hover:bg-sky-100/75 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('return_corridor')"
            >
              <CornerUpLeft class="h-4 w-4 shrink-0 text-[#0F5C78]" aria-hidden="true" />
              <span class="text-xs font-bold text-sky-950">回归走廊</span>
            </button>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </TooltipProvider>
</template>
