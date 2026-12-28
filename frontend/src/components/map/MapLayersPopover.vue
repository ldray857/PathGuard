<script setup lang="ts">
import { Layers, X } from 'lucide-vue-next'
import { type LayerVisibility, usePathGuardStore } from '@/stores/pathguard'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import AppleButton from '@/components/ui/AppleButton.vue'

const store = usePathGuardStore()

const LAYER_ITEMS: {
  key: keyof LayerVisibility
  label: string
  subtitle: string
  swatchClass: string
}[] = [
  {
    key: 'corridor',
    label: '习惯走廊',
    subtitle: 'MultiPolygon · EPSG:4549',
    swatchClass: 'bg-zju-500/35 border-2 border-zju-800 rounded-md'
  },
  {
    key: 'circularFence',
    label: '615m 圆形围栏对比',
    subtitle: '传统围栏面积对照',
    swatchClass: 'bg-slate-200/40 border border-dashed border-slate-500 rounded-full'
  },
  {
    key: 'familiarPlaces',
    label: '常去地点',
    subtitle: '25m 容忍半径圆',
    swatchClass: 'bg-emerald-600 rounded-full ring-2 ring-emerald-200'
  },
  {
    key: 'dangerZones',
    label: '临水禁入区',
    subtitle: 'Polygon · 触发三级告警',
    swatchClass: 'bg-red-500/35 border-2 border-red-600 rounded-md'
  },
  {
    key: 'walkways',
    label: '参考步道',
    subtitle: 'LineString · ST_ClosestPoint',
    swatchClass: 'bg-sky-500 h-1.5 rounded-full'
  },
  {
    key: 'tracks',
    label: '历史轨迹与质量点',
    subtitle: '有效 / 待核 / 漂移分级',
    swatchClass: 'bg-zju-700 rounded-full'
  },
  {
    key: 'workers',
    label: '值班网格员',
    subtitle: '小河社区甲 / 乙 / 丙',
    swatchClass: 'bg-slate-800 rounded-md'
  },
  {
    key: 'guidance',
    label: '接单空间指引',
    subtitle: '方位角与最近步道连接线',
    swatchClass: 'bg-orange-500 h-1.5 rounded-full'
  }
]

function setAll(val: boolean) {
  ;(Object.keys(store.layers) as (keyof LayerVisibility)[]).forEach((k) => {
    store.layers[k] = val
  })
}

function setCorePreset() {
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
    class="apple-glass-strong w-[min(90vw,320px)] rounded-3xl p-4"
    role="dialog"
    aria-label="空间图层控制"
  >
    <div class="flex items-center justify-between gap-2 pb-3 border-b border-pg-border/80">
      <div class="flex items-center gap-2">
        <div class="flex h-8 w-8 items-center justify-center rounded-xl bg-zju-50 text-zju-800">
          <Layers class="h-4 w-4" aria-hidden="true" />
        </div>
        <div>
          <h3 class="text-sm font-bold text-pg-ink">空间图层</h3>
          <p class="text-[11px] text-pg-ink-subtle">按需开关 PostGIS 空间要素</p>
        </div>
      </div>
      <button
        type="button"
        class="apple-press flex h-8 w-8 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-pg-muted hover:text-pg-ink"
        aria-label="关闭图层面板"
        @click="store.closeMapPopover()"
      >
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>

    <div class="mt-3 flex items-center gap-2">
      <AppleButton size="xs" variant="soft" class="flex-1" @click="setAll(true)">
        全部开启
      </AppleButton>
      <AppleButton size="xs" variant="secondary" class="flex-1" @click="setCorePreset">
        核心精简
      </AppleButton>
      <AppleButton size="xs" variant="ghost" @click="setAll(false)">
        清空
      </AppleButton>
    </div>

    <ul class="pg-scroll mt-3 max-h-[460px] space-y-1 overflow-y-auto pr-0.5">
      <li
        v-for="item in LAYER_ITEMS"
        :key="item.key"
        class="flex items-center justify-between gap-3 rounded-2xl px-2.5 py-1.5 transition-colors hover:bg-zju-50/50"
      >
        <div class="flex min-w-0 items-center gap-2.5">
          <span
            class="inline-block h-3.5 w-3.5 shrink-0"
            :class="item.swatchClass"
            aria-hidden="true"
          />
          <div class="min-w-0">
            <div class="truncate text-xs font-semibold text-pg-ink">{{ item.label }}</div>
            <div class="truncate text-[10px] text-pg-ink-subtle">{{ item.subtitle }}</div>
          </div>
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
