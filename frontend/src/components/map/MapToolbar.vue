<script setup lang="ts">
import { computed } from 'vue'
import {
  BarChart3,
  BookOpen,
  Layers,
  LocateFixed,
  Maximize2,
  Zap
} from 'lucide-vue-next'
import { type BasemapId, usePathGuardStore } from '@/stores/pathguard'
import SegmentedControl, { type SegmentOption } from '@/components/ui/SegmentedControl.vue'

const store = usePathGuardStore()

const basemapOptions: SegmentOption<BasemapId>[] = [
  { value: 'carto_light', label: '浅白' },
  { value: 'osm', label: '标准' },
  { value: 'esri_imagery', label: '影像' }
]

const enabledLayerCount = computed(() => {
  return Object.values(store.layers).filter(Boolean).length
})

const areaRatioText = computed(() => {
  const cArea =
    store.simState?.corridor_area_m2 ??
    store.overview?.habit_corridors?.features?.reduce(
      (sum, f) => sum + (Number(f.properties?.area_m2) || 0),
      0
    ) ??
    0
  const circleArea =
    store.simState?.circular_fence_area_m2 ??
    store.overview?.circular_fence?.area_m2 ??
    Math.PI * 615 * 615
  if (cArea <= 0) return '—'
  return `${Math.round(circleArea / cArea)}x`
})

function onBasemapChange(next: BasemapId) {
  store.basemap = next
}
</script>

<template>
  <div
    class="pointer-events-none absolute left-4 top-4 right-4 z-[420] flex flex-wrap items-center justify-between gap-2.5"
  >
    <!-- Left Cluster: Basemap Segmented Control + Tool Popover Buttons -->
    <div class="pointer-events-auto flex flex-wrap items-center gap-2">
      <!-- Basemap capsule -->
      <div class="apple-glass rounded-full p-1">
        <SegmentedControl
          :model-value="store.basemap"
          :options="basemapOptions"
          size="sm"
          aria-label="切换底图样式"
          @update:model-value="onBasemapChange"
        />
      </div>

      <!-- Layers toggle button -->
      <button
        type="button"
        class="apple-press inline-flex h-10 items-center gap-2 rounded-full px-3.5 text-xs font-semibold transition-all"
        :class="
          store.activeMapPopover === 'layers'
            ? 'bg-zju-800 text-white shadow-apple-pill'
            : 'apple-glass text-pg-ink hover:border-zju-200 hover:text-zju-800'
        "
        :aria-expanded="store.activeMapPopover === 'layers'"
        aria-label="空间图层管理"
        @click="store.toggleMapPopover('layers')"
      >
        <Layers class="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>图层</span>
        <span
          class="tabular inline-flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 text-[10px] font-bold"
          :class="
            store.activeMapPopover === 'layers'
              ? 'bg-white/20 text-white'
              : 'bg-zju-50 text-zju-800'
          "
        >
          {{ enabledLayerCount }}
        </span>
      </button>

      <!-- Corridor vs Circular Fence toggle button -->
      <button
        type="button"
        class="apple-press inline-flex h-10 items-center gap-2 rounded-full px-3.5 text-xs font-semibold transition-all"
        :class="
          store.activeMapPopover === 'compare'
            ? 'bg-zju-800 text-white shadow-apple-pill'
            : 'apple-glass text-pg-ink hover:border-zju-200 hover:text-zju-800'
        "
        :aria-expanded="store.activeMapPopover === 'compare'"
        aria-label="展开习惯走廊与圆形围栏对比"
        @click="store.toggleMapPopover('compare')"
      >
        <BarChart3 class="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>走廊对比</span>
        <span
          class="tabular rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold"
          :class="
            store.activeMapPopover === 'compare'
              ? 'bg-white/20 text-white'
              : 'bg-zju-50 text-zju-800'
          "
        >
          {{ areaRatioText }}
        </span>
      </button>

      <!-- Anomaly Simulator toggle button -->
      <button
        v-if="store.simState?.playback_enabled && (store.currentRole === 'elder' || (store.currentRole === 'family' && store.permissions.can_view_location))"
        type="button"
        class="apple-press inline-flex h-10 items-center gap-2 rounded-full px-3.5 text-xs font-semibold transition-all"
        :class="
          store.activeMapPopover === 'simulate'
            ? 'bg-zju-800 text-white shadow-apple-pill'
            : 'apple-glass text-pg-ink hover:border-zju-200 hover:text-zju-800'
        "
        :aria-expanded="store.activeMapPopover === 'simulate'"
        aria-label="打开异常事件模拟面板"
        @click="store.toggleMapPopover('simulate')"
      >
        <Zap class="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>异常模拟</span>
      </button>

      <!-- Map Legend toggle button -->
      <button
        type="button"
        class="apple-press inline-flex h-10 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold transition-all"
        :class="
          store.activeMapPopover === 'legend'
            ? 'bg-zju-800 text-white shadow-apple-pill'
            : 'apple-glass text-pg-ink hover:border-zju-200 hover:text-zju-800'
        "
        :aria-expanded="store.activeMapPopover === 'legend'"
        aria-label="查看地图图例"
        @click="store.toggleMapPopover('legend')"
      >
        <BookOpen class="h-4 w-4 shrink-0" aria-hidden="true" />
        <span class="hidden sm:inline">图例</span>
      </button>
    </div>

    <!-- Right Quick Navigation Buttons -->
    <div class="pointer-events-auto flex items-center gap-2">
      <button
        type="button"
        class="apple-glass apple-press inline-flex h-10 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold text-pg-ink hover:border-zju-200 hover:text-zju-800"
        title="缩放到小河直街守护核心区"
        aria-label="缩放到小河直街守护核心区"
        @click="store.requestFitCore()"
      >
        <Maximize2 class="h-4 w-4 text-zju-700" aria-hidden="true" />
        <span class="hidden md:inline">核心区</span>
      </button>

      <button
        v-if="store.canSeeElderLocation"
        type="button"
        class="apple-glass apple-press inline-flex h-10 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold text-zju-800 hover:bg-zju-50"
        title="定位至王奶奶当前有效位置"
        aria-label="定位至老人当前位置"
        @click="store.requestFocusElder()"
      >
        <LocateFixed class="h-4 w-4 text-zju-800" aria-hidden="true" />
        <span class="hidden md:inline">定位老人</span>
      </button>
    </div>
  </div>
</template>
