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
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { type BasemapId, type MapPopoverKey, usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import SegmentedControl, { type SegmentOption } from '@/components/ui/SegmentedControl.vue'
import LiquidCapsule from '@/components/ui/LiquidCapsule.vue'
import MapLayersPopover from './MapLayersPopover.vue'
import SpatialComparisonCard from './SpatialComparisonCard.vue'
import AnomalySimulatorPopover from './AnomalySimulatorPopover.vue'
import MapLegendPopover from './MapLegendPopover.vue'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const hasMultiElderSceneBar = computed(
  () =>
    !prefs.zenMode &&
    store.currentRole === 'family' &&
    store.users.filter((u) => u.role === 'elder' && u.elder_id).length > 1 &&
    Boolean(store.simState?.playback_enabled)
)

const popoverSideOffset = computed(() => {
  if (!hasMultiElderSceneBar.value) return 10
  return prefs.sceneCollapsed ? 52 : 94
})

const basemapOptions: SegmentOption<BasemapId>[] = [
  { value: 'carto_light', label: '浅白' },
  { value: 'osm', label: '标准' },
  { value: 'esri_imagery', label: '影像' }
]

const enabledLayerCount = computed(() => Object.values(store.layers).filter(Boolean).length)

const areaRatioText = computed(() => {
  const cArea =
    (store.simState?.playback_enabled ? store.simState.corridor_area_m2 : null) ??
    store.overview?.habit_corridors?.features?.reduce(
      (sum, f) => sum + (Number(f.properties?.area_m2) || 0),
      0
    ) ??
    0
  const circleArea = store.overview?.circular_fence?.area_m2
  if (cArea <= 0 || !circleArea) return '—'
  return `${Math.round(circleArea / cArea)}x`
})

const canSimulate = computed(
  () =>
    store.simState?.playback_enabled &&
    (store.currentRole === 'elder' ||
      (store.currentRole === 'family' && store.permissions.can_view_location))
)

function setPopoverOpen(key: Exclude<MapPopoverKey, null>, isOpen: boolean) {
  if (isOpen) store.activeMapPopover = key
  else if (store.activeMapPopover === key) store.activeMapPopover = null
}
</script>

<template>
  <div
    class="pg-drawer-shift pointer-events-none absolute left-4 right-4 top-3.5 z-[430] flex flex-wrap items-center justify-between gap-2"
  >
    <!-- Left Compact Liquid Glass Cluster -->
    <div class="pointer-events-auto flex flex-wrap items-center gap-1.5">
      <LiquidCapsule :corner-radius="999" padding="3px">
        <div class="flex flex-wrap items-center gap-1">
          <SegmentedControl
            :model-value="store.basemap"
            :options="basemapOptions"
            size="sm"
            aria-label="切换底图样式"
            @update:model-value="(v) => (store.basemap = v)"
          />

          <div class="mx-0.5 h-5 w-px bg-pg-border/70" aria-hidden="true" />

          <!-- Layers Popover -->
          <PopoverRoot
            :open="store.activeMapPopover === 'layers'"
            @update:open="(v) => setPopoverOpen('layers', v)"
          >
            <PopoverTrigger as-child>
              <button
                type="button"
                class="apple-press inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-xs font-semibold transition-all"
                :class="
                  store.activeMapPopover === 'layers'
                    ? 'bg-zju-800 text-white shadow-sm'
                    : 'text-pg-ink hover:bg-white/70 hover:text-zju-800'
                "
                aria-label="空间图层管理"
              >
                <Layers class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>图层</span>
                <span
                  class="tabular inline-flex h-4 min-w-[18px] items-center justify-center rounded-full px-1 text-[10px] font-bold"
                  :class="
                    store.activeMapPopover === 'layers'
                      ? 'bg-white/20 text-white'
                      : 'bg-zju-50 text-zju-800'
                  "
                >
                  {{ enabledLayerCount }}
                </span>
              </button>
            </PopoverTrigger>
            <PopoverPortal>
              <PopoverContent
                side="bottom"
                align="start"
                :side-offset="popoverSideOffset"
                :collision-padding="12"
                class="pg-popover-anim z-[560] outline-none"
              >
                <MapLayersPopover />
              </PopoverContent>
            </PopoverPortal>
          </PopoverRoot>

          <!-- Corridor Compare Popover -->
          <PopoverRoot
            :open="store.activeMapPopover === 'compare'"
            @update:open="(v) => setPopoverOpen('compare', v)"
          >
            <PopoverTrigger as-child>
              <button
                type="button"
                class="apple-press inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-xs font-semibold transition-all"
                :class="
                  store.activeMapPopover === 'compare'
                    ? 'bg-zju-800 text-white shadow-sm'
                    : 'text-pg-ink hover:bg-white/70 hover:text-zju-800'
                "
                aria-label="展开习惯走廊与圆形围栏对比"
              >
                <BarChart3 class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>对比</span>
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
            </PopoverTrigger>
            <PopoverPortal>
              <PopoverContent
                side="bottom"
                align="start"
                :side-offset="popoverSideOffset"
                :collision-padding="12"
                class="pg-popover-anim z-[560] outline-none"
              >
                <SpatialComparisonCard />
              </PopoverContent>
            </PopoverPortal>
          </PopoverRoot>

          <!-- Anomaly Simulator Popover -->
          <PopoverRoot
            v-if="canSimulate"
            :open="store.activeMapPopover === 'simulate'"
            @update:open="(v) => setPopoverOpen('simulate', v)"
          >
            <PopoverTrigger as-child>
              <button
                type="button"
                class="apple-press inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-xs font-semibold transition-all"
                :class="
                  store.activeMapPopover === 'simulate'
                    ? 'bg-zju-800 text-white shadow-sm'
                    : 'text-pg-ink hover:bg-white/70 hover:text-zju-800'
                "
                aria-label="打开异常事件模拟面板"
              >
                <Zap class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>模拟</span>
              </button>
            </PopoverTrigger>
            <PopoverPortal>
              <PopoverContent
                side="bottom"
                align="start"
                :side-offset="popoverSideOffset"
                :collision-padding="12"
                class="pg-popover-anim z-[560] outline-none"
              >
                <AnomalySimulatorPopover />
              </PopoverContent>
            </PopoverPortal>
          </PopoverRoot>

          <!-- Legend Popover -->
          <PopoverRoot
            :open="store.activeMapPopover === 'legend'"
            @update:open="(v) => setPopoverOpen('legend', v)"
          >
            <PopoverTrigger as-child>
              <button
                type="button"
                class="apple-press inline-flex h-8 items-center gap-1 rounded-full px-2.5 text-xs font-semibold transition-all"
                :class="
                  store.activeMapPopover === 'legend'
                    ? 'bg-zju-800 text-white shadow-sm'
                    : 'text-pg-ink hover:bg-white/70 hover:text-zju-800'
                "
                aria-label="查看地图图例"
              >
                <BookOpen class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span class="hidden sm:inline">图例</span>
              </button>
            </PopoverTrigger>
            <PopoverPortal>
              <PopoverContent
                side="bottom"
                align="start"
                :side-offset="popoverSideOffset"
                :collision-padding="12"
                class="pg-popover-anim z-[560] outline-none"
              >
                <MapLegendPopover />
              </PopoverContent>
            </PopoverPortal>
          </PopoverRoot>
        </div>
      </LiquidCapsule>
    </div>

    <!-- Right Quick Focus Buttons -->
    <div class="pointer-events-auto flex items-center gap-1.5">
      <LiquidCapsule :corner-radius="999" padding="3px">
        <div class="flex items-center gap-1">
          <button
            type="button"
            class="apple-press inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-xs font-semibold text-pg-ink hover:bg-white/75 hover:text-zju-800"
            title="核心区"
            aria-label="缩放到当前守护核心区"
            @click="store.requestFitCore()"
          >
            <Maximize2 class="h-3.5 w-3.5 text-zju-700" aria-hidden="true" />
            <span class="hidden md:inline">核心区</span>
          </button>

          <button
            v-if="store.canSeeElderLocation"
            type="button"
            class="apple-press inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-xs font-semibold text-zju-800 hover:bg-zju-50/90"
            title="定位老人"
            aria-label="定位至老人当前位置"
            @click="store.requestFocusElder()"
          >
            <LocateFixed class="h-3.5 w-3.5 text-zju-800" aria-hidden="true" />
            <span class="hidden md:inline">定位</span>
          </button>
        </div>
      </LiquidCapsule>
    </div>
  </div>
</template>
