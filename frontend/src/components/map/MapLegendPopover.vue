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
    class="apple-glass-strong w-[min(88vw,272px)] rounded-2xl p-3.5"
    role="dialog"
    aria-label="地图图例"
  >
    <div class="flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-zju-800">
          <BookOpen class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-slate-900">图例</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
        aria-label="关闭图例"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <div class="pg-scroll mt-2.5 max-h-[56vh] space-y-3 overflow-y-auto pr-0.5 text-xs text-slate-700">
      <div>
        <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">空间范围</div>
        <ul class="space-y-1.5">
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-[#0F5C78] bg-[#0F5C78]/20" />
            <span>习惯走廊</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-full border border-dashed border-slate-500 bg-slate-200/40" />
            <span>圆形围栏对照</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded-full border-[1.5px] border-dashed border-teal-600/80 bg-teal-500/5" />
            <span>5km 守护范围</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-red-600 bg-red-500/25" />
            <span>禁入区（L3）</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-4 shrink-0 rounded border-[1.5px] border-dashed border-orange-500 bg-orange-400/20" />
            <span>警示区</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-1.5 w-4 shrink-0 rounded-full bg-sky-600" />
            <span>参考步道</span>
          </li>
        </ul>
      </div>

      <div class="border-t border-slate-200/70 pt-2.5">
        <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">人员与设施</div>
        <ul class="space-y-1.5">
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-3 shrink-0 rounded-full bg-emerald-600 ring-2 ring-emerald-200" />
            <span>常去地点</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-md border border-rose-200 bg-white text-rose-600 shadow-sm">
              <Hospital class="h-2.5 w-2.5" aria-hidden="true" />
            </span>
            <span>医院（放大至 13 级显示）</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-[#0f5c78] shadow-sm" />
            <span>在岗网格员</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-amber-500 ring-2 ring-amber-200" />
            <span>响应中网格员</span>
          </li>
        </ul>
      </div>

      <div class="border-t border-slate-200/70 pt-2.5">
        <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">救援路线</div>
        <ul class="space-y-1.5">
          <li class="flex items-center gap-2.5">
            <span class="inline-block h-0.5 w-4 shrink-0 border-t-2 border-dashed border-amber-500" />
            <span>网格员赶往老人</span>
          </li>
          <li class="flex items-center gap-2.5">
            <span class="inline-flex h-3 w-4 shrink-0 items-center justify-center">
              <span class="h-[3px] w-full rounded-full bg-emerald-600" />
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

      <div class="border-t border-slate-200/70 pt-2.5">
        <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">轨迹点状态</div>
        <div class="flex items-center justify-between text-[11px]">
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

  <TooltipProvider v-else :delay-duration="220">
    <PopoverRoot v-model:open="isOpen">
      <TooltipRoot>
        <TooltipTrigger as-child>
          <PopoverTrigger
            class="apple-press flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200/80 bg-white/95 text-slate-700 shadow-sm backdrop-blur-md hover:border-slate-300 hover:bg-sky-50/70 hover:text-zju-800 data-[state=open]:border-zju-700 data-[state=open]:bg-zju-50 data-[state=open]:text-zju-800"
            aria-label="地图图例"
          >
            <BookOpen class="h-4 w-4" aria-hidden="true" />
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent
            side="left"
            :side-offset="6"
            class="z-[1150] rounded-lg bg-slate-900/90 px-2 py-1 text-[11px] font-medium text-white shadow-md backdrop-blur-sm"
          >
            图例
          </TooltipContent>
        </TooltipPortal>
      </TooltipRoot>

      <PopoverPortal>
        <PopoverContent
          side="left"
          align="end"
          :side-offset="10"
          :collision-padding="12"
          class="pg-popover-anim apple-glass-strong z-[1100] w-[min(88vw,272px)] rounded-2xl p-3.5 outline-none"
        >
          <div class="flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
            <div class="flex items-center gap-2">
              <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-zju-800">
                <BookOpen class="h-3.5 w-3.5" aria-hidden="true" />
              </div>
              <h3 class="text-xs font-bold text-slate-900">图例</h3>
            </div>
            <PopoverClose
              class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              aria-label="关闭图例"
            >
              <X class="h-3.5 w-3.5" aria-hidden="true" />
            </PopoverClose>
          </div>

          <div class="pg-scroll mt-2.5 max-h-[56vh] space-y-3 overflow-y-auto pr-0.5 text-xs text-slate-700">
            <div>
              <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">空间范围</div>
              <ul class="space-y-1.5">
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-[#0F5C78] bg-[#0F5C78]/20" />
                  <span>习惯走廊</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-full border border-dashed border-slate-500 bg-slate-200/40" />
                  <span>圆形围栏对照</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded-full border-[1.5px] border-dashed border-teal-600/80 bg-teal-500/5" />
                  <span>5km 守护范围</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded border-2 border-red-600 bg-red-500/25" />
                  <span>禁入区（L3）</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-4 shrink-0 rounded border-[1.5px] border-dashed border-orange-500 bg-orange-400/20" />
                  <span>警示区</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-1.5 w-4 shrink-0 rounded-full bg-sky-600" />
                  <span>参考步道</span>
                </li>
              </ul>
            </div>

            <div class="border-t border-slate-200/70 pt-2.5">
              <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">人员与设施</div>
              <ul class="space-y-1.5">
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-3 shrink-0 rounded-full bg-emerald-600 ring-2 ring-emerald-200" />
                  <span>常去地点</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-md border border-rose-200 bg-white text-rose-600 shadow-sm">
                    <Hospital class="h-2.5 w-2.5" aria-hidden="true" />
                  </span>
                  <span>医院（13 级及以上显示）</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-[#0f5c78] shadow-sm" />
                  <span>在岗网格员</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-3 w-3 shrink-0 rounded-full border-2 border-white bg-amber-500 ring-2 ring-amber-200" />
                  <span>响应中网格员</span>
                </li>
              </ul>
            </div>

            <div class="border-t border-slate-200/70 pt-2.5">
              <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">救援路线</div>
              <ul class="space-y-1.5">
                <li class="flex items-center gap-2.5">
                  <span class="inline-block h-0.5 w-4 shrink-0 border-t-2 border-dashed border-amber-500" />
                  <span>网格员赶往老人</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="h-[3px] w-4 shrink-0 rounded-full bg-emerald-600" />
                  <span>护送回家</span>
                </li>
                <li class="flex items-center gap-2.5">
                  <span class="h-[3px] w-4 shrink-0 rounded-full bg-rose-600" />
                  <span>打车送医</span>
                </li>
              </ul>
            </div>

            <div class="border-t border-slate-200/70 pt-2.5">
              <div class="mb-1.5 text-[10px] font-semibold tracking-wide text-slate-400">轨迹点状态</div>
              <div class="flex items-center justify-between text-[11px]">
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
