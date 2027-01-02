<script setup lang="ts">
import { usePathGuardStore, type BasemapId } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

function selectPlaybackSpeed(spd: number) {
  prefs.playbackSpeed = spd
  if (store.simState?.status === 'running' || store.simState?.status === 'playing') {
    void store.controlSim('resume', { speed: spd })
  }
}

const basemaps: Array<{ id: BasemapId; name: string; desc: string }> = [
  { id: 'local_light', name: '本地路网', desc: '离线多尺度杭州矢量底图，加载快无依赖。' },
  { id: 'osm', name: '标准地图', desc: 'OpenStreetMap 在线标准瓦片。' },
  { id: 'osm_hot', name: '人文底图', desc: '突出道路与公共设施的在线底图。' },
  { id: 'esri_imagery', name: '卫星影像', desc: 'Esri 在线高清航拍影像底图。' }
]
</script>

<template>
  <div class="space-y-6 text-[14px]">
    <!-- Basemap Choice Cards -->
    <section class="space-y-2.5">
      <h3 class="text-[15px] font-semibold text-pg-ink">默认底图</h3>
      <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        <button
          v-for="bm in basemaps"
          :key="bm.id"
          type="button"
          class="rounded-lg border p-3.5 text-left transition-colors"
          :class="
            store.basemap === bm.id
              ? 'border-zju-800 bg-zju-50 text-pg-ink ring-1 ring-zju-200'
              : 'border-pg-border bg-white text-pg-ink hover:border-pg-border-strong hover:bg-pg-subtle'
          "
          :aria-pressed="store.basemap === bm.id"
          @click="store.basemap = bm.id"
        >
          <div class="flex items-center justify-between gap-2">
            <span
              class="text-[14px] font-semibold"
              :class="store.basemap === bm.id ? 'text-zju-800' : 'text-pg-ink'"
            >
              {{ bm.name }}
            </span>
            <span
              v-if="store.basemap === bm.id"
              class="h-2 w-2 shrink-0 rounded-full bg-zju-800"
              aria-hidden="true"
            />
          </div>
          <p class="mt-1 text-[13px] text-pg-ink-muted">{{ bm.desc }}</p>
        </button>
      </div>
    </section>

    <!-- Map Display Options -->
    <section class="space-y-2.5">
      <h3 class="text-[15px] font-semibold text-pg-ink">图层显示</h3>
      <div class="pg-group-list overflow-hidden">
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-pg-ink">医院点位</div>
            <p class="text-[13px] text-pg-ink-muted">地图放大至 13 级及以上自动显示杭州医院。</p>
          </div>
          <AppleSwitch v-model="store.layers.hospitals" label="医院点位" />
        </div>
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-pg-ink">周边网格员</div>
            <p class="text-[13px] text-pg-ink-muted">显示 5km 内沿路网巡逻的动态网格员。</p>
          </div>
          <AppleSwitch v-model="store.layers.nearbyWorkers" label="周边网格员" />
        </div>
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-pg-ink">5km 范围圈</div>
            <p class="text-[13px] text-pg-ink-muted">围绕当前老人绘制 5km 守护半径虚线圆。</p>
          </div>
          <AppleSwitch v-model="store.layers.nearbyRadius" label="5km 范围圈" />
        </div>
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-pg-ink">轨迹方向箭头</div>
            <p class="text-[13px] text-pg-ink-muted">在行驶轨迹与救援路线上绘制前进箭头。</p>
          </div>
          <AppleSwitch v-model="prefs.trackArrows" label="轨迹方向箭头" />
        </div>
      </div>
    </section>

    <!-- Playback Preference -->
    <section class="space-y-2.5">
      <h3 class="text-[15px] font-semibold text-pg-ink">演示回放</h3>
      <div class="pg-group-list overflow-hidden">
        <div class="flex items-center justify-between gap-4 px-4 py-3.5">
          <div>
            <div class="font-medium text-pg-ink">默认倍速</div>
            <p class="text-[13px] text-pg-ink-muted">左侧「演示」面板启动时的默认播放速率。</p>
          </div>
          <div class="inline-flex rounded-lg border border-pg-border bg-pg-muted p-0.5">
            <button
              v-for="spd in [5, 15, 30, 60]"
              :key="spd"
              type="button"
              class="rounded-md px-2.5 py-1 text-[13px] font-medium transition-colors"
              :class="
                prefs.playbackSpeed === spd
                  ? 'bg-white font-semibold text-zju-800 shadow-apple-sm ring-1 ring-zju-200'
                  : 'text-pg-ink-secondary hover:text-pg-ink'
              "
              :aria-pressed="prefs.playbackSpeed === spd"
              @click="selectPlaybackSpeed(spd)"
            >
              {{ spd }}×
            </button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>
