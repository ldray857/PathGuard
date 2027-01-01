<script setup lang="ts">
import { computed } from 'vue'
import { BookOpen, Hospital, Navigation, X } from 'lucide-vue-next'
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

const props = withDefaults(
  defineProps<{
    /** 作为独立浮层触发器使用（默认），或以纯内容模式嵌入 */
    inline?: boolean
  }>(),
  {
    inline: false
  }
)

const store = usePathGuardStore()

const isOpen = computed({
  get: () => store.activeMapPopover === 'legend',
  set: (v: boolean) => {
    if (v) store.activeMapPopover = 'legend'
    else if (store.activeMapPopover === 'legend') store.closeMapPopover()
  }
})
</script>

<template>
  <section
    v-if="props.inline"
    class="w-[min(88vw,276px)] rounded-xl border border-[#D8E1EC] bg-white p-3.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)]"
    role="dialog"
    aria-label="地图图例"
  >
    <div class="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FB] text-[#003F88]">
          <BookOpen class="h-4 w-4" aria-hidden="true" />
        </div>
        <h3 class="text-pg-base font-semibold text-[#0F172A]">图例</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
        aria-label="关闭图例"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <div class="pg-scroll mt-2.5 max-h-[56vh] space-y-3 overflow-y-auto pr-0.5 text-pg-sm text-[#334155]">
      <div>
        <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">空间范围</div>
        <ul class="space-y-1.5">
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-sm border-2 border-[#003F88] bg-[#003F88]/15" />
            <span>习惯走廊</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-full border border-dashed border-slate-500 bg-slate-200/40" />
            <span>圆形围栏对照</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-full border-[1.5px] border-dashed border-[#4A6FA5]/85 bg-[#4A6FA5]/10" />
            <span>5km 守护范围</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-sm border-2 border-red-600 bg-red-500/25" />
            <span>禁入区（L3）</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-sm border-[1.5px] border-dashed border-orange-500 bg-orange-400/20" />
            <span>警示区</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-1.5 w-4 shrink-0 rounded-full bg-sky-600" />
            <span>参考步道</span>
          </li>
        </ul>
      </div>

      <div class="border-t border-[#E2E8F0] pt-2.5">
        <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">人员与设施</div>
        <ul class="space-y-1.5">
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-3 shrink-0 rounded-full bg-[#2563A8] ring-2 ring-[#C5D7EE]" />
            <span>常去地点</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-md border border-rose-200 bg-white text-rose-600 shadow-sm">
              <Hospital class="h-2.5 w-2.5" aria-hidden="true" />
            </span>
            <span>医院（13 级及以上显示）</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-[#2B5B9E] shadow-sm" />
            <span>在岗网格员</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-amber-500 ring-2 ring-amber-200" />
            <span>响应中网格员</span>
          </li>
        </ul>
      </div>

      <div class="border-t border-[#E2E8F0] pt-2.5">
        <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">救援路线</div>
        <ul class="space-y-1.5">
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-0.5 w-4 shrink-0 border-t-2 border-dashed border-amber-500" />
            <span>网格员赶往老人</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-flex h-3 w-4 shrink-0 items-center justify-center">
              <span class="h-[3px] w-full rounded-full bg-[#2563A8]" />
            </span>
            <span>护送回家</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-flex h-3 w-4 shrink-0 items-center justify-center">
              <span class="h-[3px] w-full rounded-full bg-rose-600" />
            </span>
            <span>打车送医</span>
          </li>
        </ul>
      </div>

      <div class="border-t border-[#E2E8F0] pt-2.5">
        <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">轨迹点状态</div>
        <div class="flex items-center justify-between text-pg-xs">
          <span class="inline-flex items-center gap-1.5">
            <span class="inline-block h-2.5 w-2.5 rounded-full bg-[#003F88]" />
            有效
          </span>
          <span class="inline-flex items-center gap-1.5">
            <span class="inline-block h-2.5 w-2.5 rounded-full border border-dashed border-amber-600 bg-amber-100" />
            待核
          </span>
          <span class="inline-flex items-center gap-1.5">
            <span class="inline-block h-2.5 w-2.5 rotate-45 bg-violet-600" />
            漂移
          </span>
          <span class="inline-flex items-center gap-1">
            <Navigation class="h-2.5 w-2.5 rotate-90 text-orange-600" aria-hidden="true" />
            偏离
          </span>
        </div>
      </div>
    </div>
  </section>

  <TooltipProvider v-else :delay-duration="200">
    <PopoverRoot v-model:open="isOpen">
      <TooltipRoot>
        <TooltipTrigger as-child>
          <PopoverTrigger
            data-testid="map-control-legend"
            class="apple-press flex h-10 w-10 items-center justify-center rounded-[10px] border border-[#D8E1EC] bg-white text-[#334155] shadow-[0_2px_8px_rgba(15,23,42,0.08)] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:border-[#003F88] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#003F88]/25 data-[state=open]:border-[#003F88] data-[state=open]:bg-[#EEF4FB] data-[state=open]:text-[#003F88] data-[state=open]:ring-2 data-[state=open]:ring-[#003F88]/15"
            aria-label="地图图例"
          >
            <BookOpen class="h-[18px] w-[18px]" aria-hidden="true" />
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent
            side="left"
            :side-offset="8"
            class="z-[1150] rounded-md bg-[#0F172A] px-2 py-1 text-pg-xs font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
          >
            图例
          </TooltipContent>
        </TooltipPortal>
      </TooltipRoot>

      <PopoverPortal>
        <PopoverContent
          side="left"
          align="end"
          :side-offset="12"
          :collision-padding="16"
          class="pg-popover-anim z-[1100] w-[min(88vw,276px)] rounded-xl border border-[#D8E1EC] bg-white p-3.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)] outline-none"
        >
          <div class="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
            <div class="flex items-center gap-2">
              <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FB] text-[#003F88]">
                <BookOpen class="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 class="text-pg-base font-semibold text-[#0F172A]">图例</h3>
            </div>
            <PopoverClose
              class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
              aria-label="关闭图例"
            >
              <X class="h-3.5 w-3.5" aria-hidden="true" />
            </PopoverClose>
          </div>

          <div class="pg-scroll mt-2.5 max-h-[56vh] space-y-3 overflow-y-auto pr-0.5 text-pg-sm text-[#334155]">
            <div>
              <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">空间范围</div>
              <ul class="space-y-1.5">
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-sm border-2 border-[#003F88] bg-[#003F88]/15" />
                  <span>习惯走廊</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-full border border-dashed border-slate-500 bg-slate-200/40" />
                  <span>圆形围栏对照</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-full border-[1.5px] border-dashed border-[#4A6FA5]/85 bg-[#4A6FA5]/10" />
                  <span>5km 守护范围</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-sm border-2 border-red-600 bg-red-500/25" />
                  <span>禁入区（L3）</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-sm border-[1.5px] border-dashed border-orange-500 bg-orange-400/20" />
                  <span>警示区</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-1.5 w-4 shrink-0 rounded-full bg-sky-600" />
                  <span>参考步道</span>
                </li>
              </ul>
            </div>

            <div class="border-t border-[#E2E8F0] pt-2.5">
              <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">人员与设施</div>
              <ul class="space-y-1.5">
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-3 shrink-0 rounded-full bg-[#2563A8] ring-2 ring-[#C5D7EE]" />
                  <span>常去地点</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-md border border-rose-200 bg-white text-rose-600 shadow-sm">
                    <Hospital class="h-2.5 w-2.5" aria-hidden="true" />
                  </span>
                  <span>医院（13 级及以上显示）</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-[#2B5B9E] shadow-sm" />
                  <span>在岗网格员</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-amber-500 ring-2 ring-amber-200" />
                  <span>响应中网格员</span>
                </li>
              </ul>
            </div>

            <div class="border-t border-[#E2E8F0] pt-2.5">
              <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">救援路线</div>
              <ul class="space-y-1.5">
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-0.5 w-4 shrink-0 border-t-2 border-dashed border-amber-500" />
                  <span>网格员赶往老人</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="h-[3px] w-4 shrink-0 rounded-full bg-[#2563A8]" />
                  <span>护送回家</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="h-[3px] w-4 shrink-0 rounded-full bg-rose-600" />
                  <span>打车送医</span>
                </li>
              </ul>
            </div>

            <div class="border-t border-[#E2E8F0] pt-2.5">
              <div class="mb-1.5 text-pg-xs font-semibold text-[#64748B]">轨迹点状态</div>
              <div class="flex items-center justify-between text-pg-xs">
                <span class="inline-flex items-center gap-1.5">
                  <span class="inline-block h-2.5 w-2.5 rounded-full bg-[#003F88]" />
                  有效
                </span>
                <span class="inline-flex items-center gap-1.5">
                  <span class="inline-block h-2.5 w-2.5 rounded-full border border-dashed border-amber-600 bg-amber-100" />
                  待核
                </span>
                <span class="inline-flex items-center gap-1.5">
                  <span class="inline-block h-2.5 w-2.5 rotate-45 bg-violet-600" />
                  漂移
                </span>
                <span class="inline-flex items-center gap-1">
                  <Navigation class="h-2.5 w-2.5 rotate-90 text-orange-600" aria-hidden="true" />
                  偏离
                </span>
              </div>
            </div>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </TooltipProvider>
</template>
