<script setup lang="ts">
import { usePathGuardStore, type BasemapId } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const basemaps: Array<{ id: BasemapId; name: string; desc: string }> = [
  { id: 'local_light', name: '本地路网', desc: '离线多尺度杭州矢量底图，加载快无依赖。' },
  { id: 'osm', name: '标准地图', desc: 'OpenStreetMap 在线标准瓦片。' },
  { id: 'osm_hot', name: '人文底图', desc: '突出道路与公共设施的在线底图。' },
  { id: 'esri_imagery', name: '卫星影像', desc: 'Esri 在线高清航拍影像底图。' }
]
</script>

<template>
  <div class="space-y-6 text-[13px]">
    <!-- Basemap Choice Cards (2x2 matching visual reference) -->
    <section class="space-y-2.5">
      <h3 class="text-[13px] font-semibold text-zinc-900">默认底图</h3>
      <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        <button
          v-for="bm in basemaps"
          :key="bm.id"
          type="button"
          class="rounded-xl border p-3.5 text-left transition-colors"
          :class="
            store.basemap === bm.id
              ? 'border-blue-400 bg-blue-50/75 text-zinc-900'
              : 'border-zinc-200 bg-white text-zinc-800 hover:bg-zinc-50'
          "
          @click="store.basemap = bm.id"
        >
          <div class="text-[13px] font-semibold">{{ bm.name }}</div>
          <p class="mt-1 text-[12px] text-zinc-500">{{ bm.desc }}</p>
        </button>
      </div>
    </section>

    <!-- Map Display Options -->
    <section class="space-y-2.5">
      <h3 class="text-[13px] font-semibold text-zinc-900">图层显示</h3>
      <div class="pg-group-list overflow-hidden">
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-zinc-900">医院点位</div>
            <p class="text-[12px] text-zinc-500">地图放大至 13 级及以上自动显示杭州医院。</p>
          </div>
          <AppleSwitch v-model="store.layers.hospitals" label="医院点位" />
        </div>
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-zinc-900">周边网格员</div>
            <p class="text-[12px] text-zinc-500">显示 5km 内沿路网巡逻的动态网格员。</p>
          </div>
          <AppleSwitch v-model="store.layers.nearbyWorkers" label="周边网格员" />
        </div>
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-zinc-900">5km 范围圈</div>
            <p class="text-[12px] text-zinc-500">围绕当前老人绘制 5km 守护半径虚线圆。</p>
          </div>
          <AppleSwitch v-model="store.layers.nearbyRadius" label="5km 范围圈" />
        </div>
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-zinc-900">轨迹方向箭头</div>
            <p class="text-[12px] text-zinc-500">在行驶轨迹与救援路线上绘制前进箭头。</p>
          </div>
          <AppleSwitch v-model="prefs.trackArrows" label="轨迹方向箭头" />
        </div>
      </div>
    </section>

    <!-- Playback Preference -->
    <section class="space-y-2.5">
      <h3 class="text-[13px] font-semibold text-zinc-900">演示回放</h3>
      <div class="pg-group-list overflow-hidden">
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-zinc-900">默认倍速</div>
            <p class="text-[12px] text-zinc-500">左侧「演示」面板启动时的默认播放速率。</p>
          </div>
          <div class="inline-flex rounded-lg bg-[#f1f3f5] p-0.5">
            <button
              v-for="spd in [5, 15, 30, 60]"
              :key="spd"
              type="button"
              class="rounded-md px-2.5 py-1 text-[12px] font-medium transition-colors"
              :class="
                prefs.playbackSpeed === spd
                  ? 'bg-white text-zinc-900 shadow-sm'
                  : 'text-zinc-500 hover:text-zinc-800'
              "
              @click="prefs.playbackSpeed = spd"
            >
              {{ spd }}×
            </button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>
