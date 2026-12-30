<script setup lang="ts">
import { computed } from 'vue'
import { Layers, RotateCcw, X } from 'lucide-vue-next'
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
import { districtViews, references } from './referenceLayers'
import { type BasemapId, type LayerVisibility, usePathGuardStore } from '@/stores/pathguard'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import AppleButton from '@/components/ui/AppleButton.vue'

const props = withDefaults(
  defineProps<{
    inline?: boolean
    localAvailable?: boolean
  }>(),
  {
    inline: false,
    localAvailable: true
  }
)

const emit = defineEmits<{
  reset: []
}>()

const store = usePathGuardStore()

const isOpen = computed({
  get: () => store.activeMapPopover === 'layers',
  set: (v: boolean) => {
    if (v) store.activeMapPopover = 'layers'
    else if (store.activeMapPopover === 'layers') store.closeMapPopover()
  }
})

const basemapOptions = computed<{ id: BasemapId; label: string }[]>(() => [
  { id: 'local_light', label: props.localAvailable ? '本地' : '浅色' },
  { id: 'osm', label: '标准' },
  { id: 'osm_hot', label: '人文' },
  { id: 'esri_imagery', label: '影像' }
])

const CORE_LAYERS: {
  key: keyof LayerVisibility
  label: string
  hint?: string
  swatchClass: string
}[] = [
  {
    key: 'hospitals',
    label: '医院点位',
    hint: '13级起显示',
    swatchClass: 'bg-rose-500 rounded-sm ring-1 ring-rose-200'
  },
  {
    key: 'nearbyWorkers',
    label: '周边网格员',
    swatchClass: 'bg-[#0f5c78] rounded-full ring-1 ring-sky-200'
  },
  {
    key: 'nearbyRadius',
    label: '5km 守护范围',
    swatchClass: 'border border-dashed border-teal-600 bg-teal-500/10 rounded-full'
  },
  {
    key: 'corridor',
    label: '习惯走廊',
    swatchClass: 'bg-[#0F5C78]/25 border-2 border-[#0F5C78] rounded-md'
  },
  {
    key: 'circularFence',
    label: '圆形围栏',
    swatchClass: 'bg-slate-200/40 border border-dashed border-slate-500 rounded-full'
  },
  {
    key: 'familiarPlaces',
    label: '常去地点',
    swatchClass: 'bg-emerald-600 rounded-full ring-2 ring-emerald-200'
  },
  {
    key: 'dangerZones',
    label: '风险与禁入区',
    swatchClass: 'bg-red-500/30 border-2 border-red-600 rounded-md'
  },
  {
    key: 'walkways',
    label: '参考步道',
    swatchClass: 'bg-sky-500 h-1.5 rounded-full'
  },
  {
    key: 'tracks',
    label: '轨迹与质量点',
    swatchClass: 'bg-[#003F88] rounded-full'
  },
  {
    key: 'workers',
    label: '全部网格员',
    swatchClass: 'bg-slate-700 rounded-md'
  },
  {
    key: 'guidance',
    label: '空间指引',
    swatchClass: 'bg-orange-500 h-1.5 rounded-full'
  }
]

const REF_LAYERS: {
  key: keyof LayerVisibility
  label: string
  swatchClass: string
}[] = [
  { key: 'boundary', label: '行政区界', swatchClass: 'border-2 border-dashed border-violet-700' },
  { key: 'road', label: '路网叠加', swatchClass: 'bg-amber-700 h-1' },
  { key: 'water', label: '水域范围', swatchClass: 'bg-sky-500/35 border border-sky-600' },
  { key: 'waterway', label: '河道中心线', swatchClass: 'border-b-2 border-dashed border-sky-700' },
  { key: 'poi', label: '综合 POI', swatchClass: 'bg-emerald-700 rounded-full' }
]

const visibleLayers = computed(() =>
  store.dataMode === 'postgres' ? [...CORE_LAYERS, ...REF_LAYERS] : CORE_LAYERS
)

function setAll(val: boolean) {
  ;(Object.keys(store.layers) as (keyof LayerVisibility)[]).forEach((k) => {
    store.layers[k] = val && (store.dataMode === 'postgres' || !references.some((r) => r === k))
  })
}

function locate(point: [number, number] | null) {
  if (store.dataMode === 'postgres') {
    store.layers.boundary = true
    if (point) store.layers.water = true
  }
  store.referenceView = { point }
  store.closeMapPopover()
}

function setCorePreset() {
  for (const key of references) store.layers[key] = false
  store.layers.hospitals = true
  store.layers.nearbyWorkers = true
  store.layers.nearbyRadius = true
  store.layers.corridor = true
  store.layers.circularFence = false
  store.layers.familiarPlaces = true
  store.layers.dangerZones = true
  store.layers.walkways = false
  store.layers.tracks = true
  store.layers.workers = false
  store.layers.guidance = true
}
</script>

<template>
  <section
    v-if="props.inline"
    class="apple-glass-strong w-[min(90vw,308px)] rounded-2xl p-3.5"
    role="dialog"
    aria-label="图层与底图"
  >
    <div class="flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-[#0F5C78]">
          <Layers class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-slate-900">底图与图层</h3>
      </div>
      <div class="flex items-center gap-1">
        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          aria-label="恢复默认图层"
          @click="emit('reset')"
        >
          <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          aria-label="关闭图层面板"
          @click="store.closeMapPopover()"
        >
          <X class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>

    <!-- 底图选择 -->
    <div class="mt-2.5 grid grid-cols-4 gap-1 rounded-xl bg-slate-100 p-1">
      <button
        v-for="bm in basemapOptions"
        :key="bm.id"
        type="button"
        class="apple-press rounded-lg py-1 text-[11px] font-semibold transition-colors"
        :class="
          store.basemap === bm.id
            ? 'bg-white text-[#0F5C78] shadow-sm'
            : 'text-slate-600 hover:text-slate-900'
        "
        @click="store.basemap = bm.id"
      >
        {{ bm.label }}
      </button>
    </div>

    <div class="mt-2 flex items-center gap-1.5">
      <AppleButton size="xs" variant="soft" class="flex-1" @click="setAll(true)">全开</AppleButton>
      <AppleButton size="xs" variant="secondary" class="flex-1" @click="setCorePreset">常用</AppleButton>
      <AppleButton size="xs" variant="ghost" @click="setAll(false)">清空</AppleButton>
    </div>

    <div v-if="store.dataMode === 'postgres'" class="mt-2 rounded-xl bg-slate-50 px-2.5 py-2">
      <div class="flex items-center justify-between text-[11px] font-semibold">
        <button type="button" class="text-[#0F5C78] hover:underline" @click="locate(null)">四区</button>
        <button
          v-for="(point, district) in districtViews"
          :key="district"
          type="button"
          class="text-slate-600 hover:text-[#0F5C78]"
          @click="locate(point)"
        >
          {{ district.replace('区', '') }}
        </button>
      </div>
    </div>

    <ul class="pg-scroll mt-2 max-h-[min(340px,42vh)] space-y-0.5 overflow-y-auto pr-0.5">
      <li
        v-for="item in visibleLayers"
        :key="item.key"
        class="flex items-center justify-between gap-2 rounded-xl px-2 py-1.5 transition-colors hover:bg-sky-50/60"
      >
        <div class="flex min-w-0 items-center gap-2">
          <span class="inline-block h-3 w-3 shrink-0" :class="item.swatchClass" aria-hidden="true" />
          <span class="truncate text-xs font-medium text-slate-800">{{ item.label }}</span>
          <span
            v-if="'hint' in item && item.hint"
            class="shrink-0 rounded bg-slate-100 px-1 py-0.5 text-[9px] font-medium text-slate-500"
          >
            {{ item.hint }}
          </span>
        </div>
        <AppleSwitch
          size="sm"
          :model-value="Boolean(store.layers[item.key])"
          :label="`切换图层：${item.label}`"
          @update:model-value="(v) => (store.layers[item.key] = v)"
        />
      </li>
    </ul>
  </section>

  <TooltipProvider v-else :delay-duration="220">
    <PopoverRoot v-model:open="isOpen">
      <TooltipRoot>
        <TooltipTrigger as-child>
          <PopoverTrigger
            class="apple-press flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200/80 bg-white/95 text-slate-700 shadow-sm backdrop-blur-md hover:border-slate-300 hover:bg-sky-50/70 hover:text-[#0F5C78] data-[state=open]:border-[#0F5C78] data-[state=open]:bg-sky-50 data-[state=open]:text-[#0F5C78]"
            aria-label="底图与图层"
          >
            <Layers class="h-4 w-4" aria-hidden="true" />
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent
            side="left"
            :side-offset="6"
            class="z-[1150] rounded-lg bg-slate-900/90 px-2 py-1 text-[11px] font-medium text-white shadow-md backdrop-blur-sm"
          >
            图层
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
                <Layers class="h-3.5 w-3.5" aria-hidden="true" />
              </div>
              <h3 class="text-xs font-bold text-slate-900">底图与图层</h3>
            </div>
            <div class="flex items-center gap-1">
              <button
                type="button"
                class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                title="恢复默认"
                aria-label="恢复默认图层"
                @click="emit('reset')"
              >
                <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <PopoverClose
                class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                aria-label="关闭图层面板"
              >
                <X class="h-3.5 w-3.5" aria-hidden="true" />
              </PopoverClose>
            </div>
          </div>

          <div class="mt-2.5 grid grid-cols-4 gap-1 rounded-xl bg-slate-100 p-1">
            <button
              v-for="bm in basemapOptions"
              :key="bm.id"
              type="button"
              class="apple-press rounded-lg py-1 text-[11px] font-semibold transition-colors"
              :class="
                store.basemap === bm.id
                  ? 'bg-white text-[#0F5C78] shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              "
              @click="store.basemap = bm.id"
            >
              {{ bm.label }}
            </button>
          </div>

          <div class="mt-2 flex items-center gap-1.5">
            <AppleButton size="xs" variant="soft" class="flex-1" @click="setAll(true)">全开</AppleButton>
            <AppleButton size="xs" variant="secondary" class="flex-1" @click="setCorePreset">常用</AppleButton>
            <AppleButton size="xs" variant="ghost" @click="setAll(false)">清空</AppleButton>
          </div>

          <div v-if="store.dataMode === 'postgres'" class="mt-2 rounded-xl bg-slate-50 px-2.5 py-2">
            <div class="flex items-center justify-between text-[11px] font-semibold">
              <button type="button" class="text-[#0F5C78] hover:underline" @click="locate(null)">四区</button>
              <button
                v-for="(point, district) in districtViews"
                :key="district"
                type="button"
                class="text-slate-600 hover:text-[#0F5C78]"
                @click="locate(point)"
              >
                {{ district.replace('区', '') }}
              </button>
            </div>
          </div>

          <ul class="pg-scroll mt-2 max-h-[min(340px,42vh)] space-y-0.5 overflow-y-auto pr-0.5">
            <li
              v-for="item in visibleLayers"
              :key="item.key"
              class="flex items-center justify-between gap-2 rounded-xl px-2 py-1.5 transition-colors hover:bg-sky-50/60"
            >
              <div class="flex min-w-0 items-center gap-2">
                <span class="inline-block h-3 w-3 shrink-0" :class="item.swatchClass" aria-hidden="true" />
                <span class="truncate text-xs font-medium text-slate-800">{{ item.label }}</span>
                <span
                  v-if="'hint' in item && item.hint"
                  class="shrink-0 rounded bg-slate-100 px-1 py-0.5 text-[9px] font-medium text-slate-500"
                >
                  {{ item.hint }}
                </span>
              </div>
              <AppleSwitch
                size="sm"
                :model-value="Boolean(store.layers[item.key])"
                :label="`切换图层：${item.label}`"
                @update:model-value="(v) => (store.layers[item.key] = v)"
              />
            </li>
          </ul>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </TooltipProvider>
</template>
