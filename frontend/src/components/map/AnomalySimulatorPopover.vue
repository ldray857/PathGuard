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
    class="w-[min(90vw,336px)] rounded-xl border border-[#D8E1EC] bg-white p-3.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)]"
    role="dialog"
    aria-label="事件模拟"
  >
    <div class="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FB] text-[#003F88]">
          <Zap class="h-4 w-4" aria-hidden="true" />
        </div>
        <h3 class="text-[15px] font-semibold text-[#0F172A]">事件模拟</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
        aria-label="关闭事件模拟面板"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <div class="mt-2.5 grid grid-cols-2 gap-2">
      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-left hover:bg-amber-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('assist')"
      >
        <HandHelping class="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
        <div class="min-w-0">
          <div class="text-[14px] font-semibold text-amber-950">普通求助</div>
          <div class="text-[13px] text-amber-700">护送回家</div>
        </div>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-left hover:bg-red-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('sos')"
      >
        <Siren class="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
        <div class="min-w-0">
          <div class="text-[14px] font-semibold text-red-950">SOS 求助</div>
          <div class="text-[13px] text-red-700">打车送医</div>
        </div>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-left hover:bg-orange-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('fall')"
      >
        <Activity class="h-4 w-4 shrink-0 text-orange-600" aria-hidden="true" />
        <span class="text-[14px] font-semibold text-orange-950">疑似跌倒</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-left hover:bg-violet-100/80 disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('drift')"
      >
        <Zap class="h-4 w-4 shrink-0 text-violet-600" aria-hidden="true" />
        <span class="text-[14px] font-semibold text-violet-950">GPS 漂移</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-lg border px-3 py-2 text-left"
        :class="
          isOffline
            ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#002F6C] hover:bg-[#E3EDF9]'
            : 'border-[#E2E8F0] bg-[#F7F9FC] text-[#0F172A] hover:bg-[#F1F5F9]'
        "
        @click="trigger(isOffline ? 'reconnect' : 'disconnect')"
      >
        <Wifi v-if="isOffline" class="h-4 w-4 shrink-0 text-[#003F88]" aria-hidden="true" />
        <WifiOff v-else class="h-4 w-4 shrink-0 text-[#475569]" aria-hidden="true" />
        <span class="text-[14px] font-semibold">{{ isOffline ? '恢复重连' : '手表断联' }}</span>
      </button>

      <button
        type="button"
        class="apple-press flex items-center gap-2 rounded-lg border border-[#C5D7EE] bg-[#EEF4FB] px-3 py-2 text-left hover:bg-[#E3EDF9] disabled:opacity-50"
        :disabled="isOffline"
        @click="trigger('return_corridor')"
      >
        <CornerUpLeft class="h-4 w-4 shrink-0 text-[#003F88]" aria-hidden="true" />
        <span class="text-[14px] font-semibold text-[#002F6C]">回归走廊</span>
      </button>
    </div>
  </section>

  <TooltipProvider v-else :delay-duration="200">
    <PopoverRoot v-model:open="isOpen">
      <TooltipRoot>
        <TooltipTrigger as-child>
          <PopoverTrigger
            data-testid="map-control-simulate"
            class="apple-press flex h-10 w-10 items-center justify-center rounded-[10px] border border-[#D8E1EC] bg-white text-[#334155] shadow-[0_2px_8px_rgba(15,23,42,0.08)] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:border-[#003F88] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#003F88]/25 data-[state=open]:border-[#003F88] data-[state=open]:bg-[#EEF4FB] data-[state=open]:text-[#003F88] data-[state=open]:ring-2 data-[state=open]:ring-[#003F88]/15"
            aria-label="事件模拟"
          >
            <Zap class="h-[18px] w-[18px]" aria-hidden="true" />
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent
            side="left"
            :side-offset="8"
            class="z-[1150] rounded-md bg-[#0F172A] px-2.5 py-1 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
          >
            事件模拟
          </TooltipContent>
        </TooltipPortal>
      </TooltipRoot>

      <PopoverPortal>
        <PopoverContent
          side="left"
          align="end"
          :side-offset="12"
          :collision-padding="16"
          class="pg-popover-anim z-[1100] w-[min(90vw,336px)] rounded-xl border border-[#D8E1EC] bg-white p-3.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)] outline-none"
        >
          <div class="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
            <div class="flex items-center gap-2">
              <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FB] text-[#003F88]">
                <Zap class="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 class="text-[15px] font-semibold text-[#0F172A]">事件模拟</h3>
            </div>
            <PopoverClose
              class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
              aria-label="关闭事件模拟面板"
            >
              <X class="h-3.5 w-3.5" aria-hidden="true" />
            </PopoverClose>
          </div>

          <div class="mt-2.5 grid grid-cols-2 gap-2">
            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-left hover:bg-amber-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('assist')"
            >
              <HandHelping class="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
              <div class="min-w-0">
                <div class="text-[14px] font-semibold text-amber-950">普通求助</div>
                <div class="text-[13px] text-amber-700">护送回家</div>
              </div>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-left hover:bg-red-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('sos')"
            >
              <Siren class="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
              <div class="min-w-0">
                <div class="text-[14px] font-semibold text-red-950">SOS 求助</div>
                <div class="text-[13px] text-red-700">打车送医</div>
              </div>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-left hover:bg-orange-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('fall')"
            >
              <Activity class="h-4 w-4 shrink-0 text-orange-600" aria-hidden="true" />
              <span class="text-[14px] font-semibold text-orange-950">疑似跌倒</span>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-left hover:bg-violet-100/80 disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('drift')"
            >
              <Zap class="h-4 w-4 shrink-0 text-violet-600" aria-hidden="true" />
              <span class="text-[14px] font-semibold text-violet-950">GPS 漂移</span>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-lg border px-3 py-2 text-left"
              :class="
                isOffline
                  ? 'border-[#C5D7EE] bg-[#EEF4FB] text-[#002F6C] hover:bg-[#E3EDF9]'
                  : 'border-[#E2E8F0] bg-[#F7F9FC] text-[#0F172A] hover:bg-[#F1F5F9]'
              "
              @click="trigger(isOffline ? 'reconnect' : 'disconnect')"
            >
              <Wifi v-if="isOffline" class="h-4 w-4 shrink-0 text-[#003F88]" aria-hidden="true" />
              <WifiOff v-else class="h-4 w-4 shrink-0 text-[#475569]" aria-hidden="true" />
              <span class="text-[14px] font-semibold">{{ isOffline ? '恢复重连' : '手表断联' }}</span>
            </button>

            <button
              type="button"
              class="apple-press flex items-center gap-2 rounded-lg border border-[#C5D7EE] bg-[#EEF4FB] px-3 py-2 text-left hover:bg-[#E3EDF9] disabled:opacity-50"
              :disabled="isOffline"
              @click="trigger('return_corridor')"
            >
              <CornerUpLeft class="h-4 w-4 shrink-0 text-[#003F88]" aria-hidden="true" />
              <span class="text-[14px] font-semibold text-[#002F6C]">回归走廊</span>
            </button>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </TooltipProvider>
</template>
