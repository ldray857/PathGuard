<script setup lang="ts">
import { districtViews, references } from './referenceLayers'
import { Layers, X } from 'lucide-vue-next'
import { type LayerVisibility, usePathGuardStore } from '@/stores/pathguard'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import AppleButton from '@/components/ui/AppleButton.vue'

const store = usePathGuardStore()

const LAYER_ITEMS: {
  key: keyof LayerVisibility
  label: string
  swatchClass: string
}[] = [
  { key: 'boundary', label: '行政区界', swatchClass: 'border-2 border-dashed border-violet-700' },
  { key: 'road', label: 'OSM 道路', swatchClass: 'bg-amber-700 h-1' },
  { key: 'water', label: '水域范围', swatchClass: 'bg-sky-500/35 border border-sky-600' },
  { key: 'waterway', label: '河道中心线', swatchClass: 'border-b-2 border-dashed border-sky-700' },
  { key: 'poi', label: '兴趣点 POI', swatchClass: 'bg-emerald-700 rounded-full' },
  { key: 'corridor', label: '习惯走廊', swatchClass: 'bg-zju-500/35 border-2 border-zju-800 rounded-md' },
  { key: 'circularFence', label: '圆形围栏', swatchClass: 'bg-slate-200/40 border border-dashed border-slate-500 rounded-full' },
  { key: 'familiarPlaces', label: '常去地点', swatchClass: 'bg-emerald-600 rounded-full ring-2 ring-emerald-200' },
  { key: 'dangerZones', label: '风险 / 禁入区', swatchClass: 'bg-red-500/35 border-2 border-red-600 rounded-md' },
  { key: 'walkways', label: '参考步道', swatchClass: 'bg-sky-500 h-1.5 rounded-full' },
  { key: 'tracks', label: '轨迹与质量点', swatchClass: 'bg-zju-700 rounded-full' },
  { key: 'workers', label: '网格员', swatchClass: 'bg-slate-800 rounded-md' },
  { key: 'guidance', label: '空间指引', swatchClass: 'bg-orange-500 h-1.5 rounded-full' }
]

function setAll(val: boolean) {
  ;(Object.keys(store.layers) as (keyof LayerVisibility)[]).forEach((k) => {
    store.layers[k] = val && (store.dataMode === 'postgres' || !references.some((r) => r === k))
  })
}

function locate(point: [number, number] | null) {
  store.layers.boundary = true
  if (point) store.layers.water = true
  store.referenceView = { point }
  store.closeMapPopover()
}

function setCorePreset() {
  for (const key of references) store.layers[key] = false
  store.layers.corridor = true
  store.layers.circularFence = false
  store.layers.familiarPlaces = true
  store.layers.dangerZones = true
  store.layers.walkways = true
  store.layers.tracks = true
  store.layers.workers = false
  store.layers.guidance = true
}
</script>

<template>
  <section
    class="apple-glass-strong w-[min(90vw,300px)] rounded-2xl p-3.5"
    role="dialog"
    aria-label="空间图层控制"
  >
    <div class="flex items-center justify-between gap-2 border-b border-pg-border/80 pb-2.5">
      <div class="flex items-center gap-2">
        <div class="flex h-7 w-7 items-center justify-center rounded-xl bg-zju-50 text-zju-800">
          <Layers class="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <h3 class="text-xs font-bold text-pg-ink">图层</h3>
      </div>
      <button
        type="button"
        class="apple-press flex h-7 w-7 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭图层面板"
        @click="store.closeMapPopover()"
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>

    <div class="mt-2.5 flex items-center gap-1.5">
      <AppleButton size="xs" variant="soft" class="flex-1" @click="setAll(true)">全开</AppleButton>
      <AppleButton size="xs" variant="secondary" class="flex-1" @click="setCorePreset">精简</AppleButton>
      <AppleButton size="xs" variant="ghost" @click="setAll(false)">清空</AppleButton>
    </div>

    <div v-if="store.dataMode === 'postgres'" class="mt-2.5 rounded-xl bg-pg-canvas px-2.5 py-2">
      <div class="flex items-center justify-between text-[11px] font-semibold">
        <button type="button" class="text-zju-800 hover:underline" @click="locate(null)">四区</button>
        <button
          v-for="(point, district) in districtViews"
          :key="district"
          type="button"
          class="text-pg-ink-muted hover:text-zju-800"
          @click="locate(point)"
        >
          {{ district }}
        </button>
      </div>
    </div>

    <ul class="pg-scroll mt-2.5 max-h-[min(360px,42vh)] space-y-0.5 overflow-y-auto pr-0.5">
      <li
        v-for="item in LAYER_ITEMS.filter(
          (x) => store.dataMode === 'postgres' || !references.some((k) => k === x.key)
        )"
        :key="item.key"
        class="flex items-center justify-between gap-2 rounded-xl px-2 py-1.5 transition-colors hover:bg-zju-50/50"
      >
        <div class="flex min-w-0 items-center gap-2">
          <span class="inline-block h-3 w-3 shrink-0" :class="item.swatchClass" aria-hidden="true" />
          <span class="truncate text-xs font-medium text-pg-ink">{{ item.label }}</span>
        </div>
        <AppleSwitch
          size="sm"
          :model-value="store.layers[item.key]"
          :label="`切换图层：${item.label}`"
          @update:model-value="(v) => (store.layers[item.key] = v)"
        />
      </li>
    </ul>
  </section>
</template>
