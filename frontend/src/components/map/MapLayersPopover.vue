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
import { buildHospitalSvg } from './hospitalIcon'
import { type BasemapId, type LayerVisibility, usePathGuardStore } from '@/stores/pathguard'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import AppleButton from '@/components/ui/AppleButton.vue'

const HOSPITAL_SWATCH_SVG = buildHospitalSvg({ size: 16, target: false, shadow: false })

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
    hint: '13级起',
    swatchClass: 'bg-rose-700 rounded-sm ring-1 ring-rose-200'
  },
  {
    key: 'nearbyWorkers',
    label: '周边网格员',
    swatchClass: 'bg-[#2B5B9E] rounded-full ring-1 ring-[#C5D7EE]'
  },
  {
    key: 'nearbyRadius',
    label: '5km 守护范围',
    swatchClass: 'border border-dashed border-[#4A6FA5] bg-[#4A6FA5]/10 rounded-full'
  },
  {
    key: 'corridor',
    label: '习惯走廊',
    swatchClass: 'bg-[#003F88]/15 border-2 border-[#003F88] rounded-sm'
  },
  {
    key: 'circularFence',
    label: '圆形围栏',
    swatchClass: 'bg-slate-200/40 border border-dashed border-slate-500 rounded-full'
  },
  {
    key: 'familiarPlaces',
    label: '常去地点',
    swatchClass: 'bg-[#2563A8] rounded-full ring-2 ring-[#C5D7EE]'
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
  { key: 'poi', label: '综合 POI', swatchClass: 'bg-[#2563A8] rounded-full' }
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
    class="w-[min(90vw,336px)] rounded-xl border border-[#D8E1EC] bg-white p-3.5 shadow-[0_12px_32px_rgba(15,23,42,0.12)]"
    role="dialog"
    aria-label="图层与底图"
  >
    <div class="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FB] text-[#003F88]">
          <Layers class="h-4 w-4" aria-hidden="true" />
        </div>
        <h3 class="text-[15px] font-semibold text-[#0F172A]">底图与图层</h3>
      </div>
      <div class="flex items-center gap-1">
        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#EEF4FB] hover:text-[#003F88]"
          aria-label="恢复默认图层"
          @click="emit('reset')"
        >
          <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
        <button
          type="button"
          class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
          aria-label="关闭图层面板"
          @click="store.closeMapPopover()"
        >
          <X class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>

    <!-- 底图选择 -->
    <div class="mt-2.5 grid grid-cols-4 gap-1 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-1">
      <button
        v-for="bm in basemapOptions"
        :key="bm.id"
        type="button"
        class="apple-press rounded-md py-1 text-[13px] font-semibold transition-colors"
        :class="
          store.basemap === bm.id
            ? 'border border-[#C5D7EE] bg-white text-[#003F88] shadow-[0_1px_2px_rgba(0,63,136,0.08)]'
            : 'border border-transparent text-[#475569] hover:text-[#0F172A]'
        "
        @click="store.basemap = bm.id"
      >
        {{ bm.label }}
      </button>
    </div>

    <div class="mt-2.5 flex items-center gap-1.5">
      <AppleButton size="xs" variant="soft" class="flex-1" @click="setAll(true)">全开</AppleButton>
      <AppleButton size="xs" variant="secondary" class="flex-1" @click="setCorePreset">常用</AppleButton>
      <AppleButton size="xs" variant="ghost" @click="setAll(false)">清空</AppleButton>
    </div>

    <div v-if="store.dataMode === 'postgres'" class="mt-2.5 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-2">
      <div class="flex items-center justify-between text-[13px] font-medium">
        <button type="button" class="font-semibold text-[#003F88] hover:underline" @click="locate(null)">四区</button>
        <button
          v-for="(point, district) in districtViews"
          :key="district"
          type="button"
          class="text-[#475569] hover:text-[#003F88]"
          @click="locate(point)"
        >
          {{ district.replace('区', '') }}
        </button>
      </div>
    </div>

    <ul class="pg-scroll mt-2.5 max-h-[min(340px,42vh)] space-y-0.5 overflow-y-auto pr-0.5">
      <li
        v-for="item in visibleLayers"
        :key="item.key"
        class="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 transition-colors hover:bg-[#EEF4FB]/70"
      >
        <div class="flex min-w-0 items-center gap-2">
          <span
            v-if="item.key === 'hospitals'"
            class="inline-flex h-4 w-4 shrink-0 items-center justify-center"
            aria-hidden="true"
            v-html="HOSPITAL_SWATCH_SVG"
          />
          <span v-else class="inline-block h-3 w-3 shrink-0" :class="item.swatchClass" aria-hidden="true" />
          <span class="truncate text-[14px] font-medium text-[#1E293B]">{{ item.label }}</span>
          <span
            v-if="'hint' in item && item.hint"
            class="shrink-0 rounded bg-[#F1F5F9] px-1.5 py-0.5 text-[13px] font-medium text-[#64748B]"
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

  <TooltipProvider v-else :delay-duration="200">
    <PopoverRoot v-model:open="isOpen">
      <TooltipRoot>
        <TooltipTrigger as-child>
          <PopoverTrigger
            data-testid="map-control-layers"
            class="apple-press flex h-10 w-10 items-center justify-center rounded-[10px] border border-[#D8E1EC] bg-white text-[#334155] shadow-[0_2px_8px_rgba(15,23,42,0.08)] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:border-[#003F88] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#003F88]/25 data-[state=open]:border-[#003F88] data-[state=open]:bg-[#EEF4FB] data-[state=open]:text-[#003F88] data-[state=open]:ring-2 data-[state=open]:ring-[#003F88]/15"
            aria-label="底图与图层"
          >
            <Layers class="h-[18px] w-[18px]" aria-hidden="true" />
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent
            side="left"
            :side-offset="8"
            class="z-[1150] rounded-md bg-[#0F172A] px-2.5 py-1 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
          >
            图层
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
                <Layers class="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 class="text-[15px] font-semibold text-[#0F172A]">底图与图层</h3>
            </div>
            <div class="flex items-center gap-1">
              <button
                type="button"
                class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#EEF4FB] hover:text-[#003F88]"
                title="恢复默认"
                aria-label="恢复默认图层"
                @click="emit('reset')"
              >
                <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <PopoverClose
                class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                aria-label="关闭图层面板"
              >
                <X class="h-3.5 w-3.5" aria-hidden="true" />
              </PopoverClose>
            </div>
          </div>

          <div class="mt-2.5 grid grid-cols-4 gap-1 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] p-1">
            <button
              v-for="bm in basemapOptions"
              :key="bm.id"
              type="button"
              class="apple-press rounded-md py-1 text-[13px] font-semibold transition-colors"
              :class="
                store.basemap === bm.id
                  ? 'border border-[#C5D7EE] bg-white text-[#003F88] shadow-[0_1px_2px_rgba(0,63,136,0.08)]'
                  : 'border border-transparent text-[#475569] hover:text-[#0F172A]'
              "
              @click="store.basemap = bm.id"
            >
              {{ bm.label }}
            </button>
          </div>

          <div class="mt-2.5 flex items-center gap-1.5">
            <AppleButton size="xs" variant="soft" class="flex-1" @click="setAll(true)">全开</AppleButton>
            <AppleButton size="xs" variant="secondary" class="flex-1" @click="setCorePreset">常用</AppleButton>
            <AppleButton size="xs" variant="ghost" @click="setAll(false)">清空</AppleButton>
          </div>

          <div v-if="store.dataMode === 'postgres'" class="mt-2.5 rounded-lg border border-[#E2E8F0] bg-[#F7F9FC] px-2.5 py-2">
            <div class="flex items-center justify-between text-[13px] font-medium">
              <button type="button" class="font-semibold text-[#003F88] hover:underline" @click="locate(null)">四区</button>
              <button
                v-for="(point, district) in districtViews"
                :key="district"
                type="button"
                class="text-[#475569] hover:text-[#003F88]"
                @click="locate(point)"
              >
                {{ district.replace('区', '') }}
              </button>
            </div>
          </div>

          <ul class="pg-scroll mt-2.5 max-h-[min(340px,42vh)] space-y-0.5 overflow-y-auto pr-0.5">
            <li
              v-for="item in visibleLayers"
              :key="item.key"
              class="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 transition-colors hover:bg-[#EEF4FB]/70"
            >
              <div class="flex min-w-0 items-center gap-2">
                <span
                  v-if="item.key === 'hospitals'"
                  class="inline-flex h-4 w-4 shrink-0 items-center justify-center"
                  aria-hidden="true"
                  v-html="HOSPITAL_SWATCH_SVG"
                />
                <span v-else class="inline-block h-3 w-3 shrink-0" :class="item.swatchClass" aria-hidden="true" />
                <span class="truncate text-[14px] font-medium text-[#1E293B]">{{ item.label }}</span>
                <span
                  v-if="'hint' in item && item.hint"
                  class="shrink-0 rounded bg-[#F1F5F9] px-1.5 py-0.5 text-[13px] font-medium text-[#64748B]"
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
