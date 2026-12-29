<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { Crosshair, Watch } from 'lucide-vue-next'
import { api, type SampleTrip, type DeviceRow } from '@/api/client'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatCoord, formatDateTimeCompact } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

const store = usePathGuardStore()
const actor = store.currentUserId
const family = computed(() => store.currentRole === 'family')
const admin = computed(() => store.currentRole === 'admin')
const canReview = computed(() => family.value && store.permissions.can_view_location)
const trips = ref<SampleTrip[]>([])
const preview = ref('')

function togglePreview(t: SampleTrip) {
  const key = t.binding_id + '-' + t.trip_id
  preview.value = preview.value === key ? '' : key
  store.sampleLine = preview.value ? t.line : null
}

const devices = ref<DeviceRow[]>([])
const busy = ref(false)
const error = ref('')
const name = ref('')
const radius = ref(15)
const forbidden = ref(false)
const deviceId = ref<number>()
const status = ref('inactive')
const states: Record<string, string> = {
  online: '在线',
  offline: '离线',
  maintenance: '检修中',
  inactive: '未启用'
}
const onDuty = ref(true)

const self = computed(() =>
  store.mapLayers?.workers.features.find((f) => f.properties.user_id === actor)
)
const coords = computed(() => {
  const point = self.value?.geometry.coordinates
  return store.pickedCoord ?? (point ? { lon: point[0], lat: point[1] } : null)
})
const area = computed(
  () =>
    store.overview?.habit_corridors.features.reduce(
      (n, f) => n + Number(f.properties.area_m2 || 0),
      0
    ) ?? 0
)
const zones = computed(() =>
  store.mapLayers?.danger_zones.features.filter((z) => z.properties.zone_type === 'community')
)

function showError(e: unknown) {
  error.value = e instanceof Error ? e.message : '操作失败'
}

async function load() {
  if (actor !== store.currentUserId) return
  if (admin.value) devices.value = await api.devices()
  if (canReview.value) {
    const rows = await api.samples(store.selectedElderId)
    if (canReview.value) trips.value = rows
  } else trips.value = []
}

watch(
  canReview,
  () => {
    void load().catch(showError)
  },
  { immediate: true }
)
watch(
  () => self.value?.properties.on_duty,
  (duty) => {
    onDuty.value = duty ?? true
  },
  { immediate: true }
)
onUnmounted(() => {
  store.sampleLine = null
  store.pickPlaceMode = false
  store.pickedCoord = null
})

async function save(path: string, method: 'PUT' | 'DELETE' | 'POST' = 'PUT', data?: object) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await api.manage(path, method, data)
    if (actor !== store.currentUserId) return
    store.pickedCoord = null
    store.pickPlaceMode = false
    await Promise.all([load(), store.refreshDynamicData(true)])
    if (actor === store.currentUserId) {
      store.notify(family.value ? '习惯走廊已重新计算' : '修改已保存', 'success')
    }
  } catch (e) {
    showError(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <p v-if="error" role="alert" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-red-800">
      {{ error }}
    </p>

    <!-- Family: Daily Route Samples -->
    <section v-if="family" class="space-y-3">
      <div class="flex items-start justify-between gap-2">
        <div>
          <h3 class="font-semibold text-slate-900">日常路线样本</h3>
          <p class="mt-0.5 text-[11px] text-slate-500">
            确认常走的历史行程后，系统会据此更新日常活动走廊范围
          </p>
        </div>
        <span class="tabular shrink-0 rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-zju-800">
          {{ Math.round(area).toLocaleString() }} m²
        </span>
      </div>

      <p
        v-if="!canReview"
        class="rounded-xl border border-dashed border-slate-200 px-3 py-5 text-center text-[11px] text-slate-400"
      >
        当前未获得定位授权，无法查看历史行程
      </p>

      <template v-else>
        <div v-if="trips.length" class="divide-y divide-slate-100 border-y border-slate-200/80">
          <div
            v-for="t in trips"
            :key="t.binding_id + '-' + t.trip_id"
            class="flex items-center justify-between gap-2 py-2.5"
          >
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <span class="truncate font-semibold text-slate-900">
                  {{ t.route_name }} #{{ t.trip_id }}
                </span>
                <button
                  type="button"
                  class="shrink-0 text-[11px] font-medium text-violet-700 hover:underline"
                  @click="togglePreview(t)"
                >
                  {{ preview === t.binding_id + '-' + t.trip_id ? '隐藏轨迹' : '地图预览' }}
                </button>
              </div>
              <div class="tabular mt-0.5 text-[11px] text-slate-500">
                {{ formatDateTimeCompact(t.started_at) }}，{{ t.points }} 个点，{{ t.meters }} m
              </div>
            </div>
            <AppleButton
              size="xs"
              :pill="false"
              :variant="t.is_habit_sample ? 'secondary' : 'primary'"
              :disabled="busy"
              @click="save('trips/' + t.binding_id + '/' + t.trip_id + '?confirmed=' + !t.is_habit_sample)"
            >
              {{ t.is_habit_sample ? '移出样本' : '纳入样本' }}
            </AppleButton>
          </div>
        </div>
        <p
          v-else
          class="rounded-xl border border-dashed border-slate-200 px-3 py-5 text-center text-[11px] text-slate-400"
        >
          暂无历史出行记录
        </p>
      </template>
    </section>

    <!-- Admin / Worker Management -->
    <template v-else>
      <section class="space-y-3">
        <div class="flex items-center justify-between">
          <div>
            <h3 class="font-semibold text-slate-900">
              {{ admin ? '新增社区风险区' : '值班状态与位置' }}
            </h3>
            <p class="mt-0.5 text-[11px] text-slate-500">
              {{ admin ? '在地图选点划定警示区或禁入区' : '更新当前位置后，派单将按新位置就近计算' }}
            </p>
          </div>
          <AppleButton
            size="xs"
            :pill="false"
            :variant="store.pickPlaceMode ? 'primary' : 'secondary'"
            @click="store.pickPlaceMode = !store.pickPlaceMode"
          >
            <Crosshair class="h-3 w-3" aria-hidden="true" />
            <span>{{ store.pickPlaceMode ? '取消选点' : '地图选点' }}</span>
          </AppleButton>
        </div>

        <div class="tabular rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-[11px] text-slate-600">
          坐标：{{ coords ? formatCoord(coords.lon, coords.lat) : '请先在地图上点击位置' }}
        </div>

        <form
          v-if="admin"
          class="space-y-2.5"
          @submit.prevent="save('zones', 'POST', { ...coords, name, radius, forbidden })"
        >
          <input
            v-model.trim="name"
            class="apple-input h-8 w-full"
            maxlength="48"
            required
            placeholder="区域名称，例如：河岸施工围挡"
          />
          <div class="flex items-center justify-between gap-2">
            <label class="inline-flex items-center gap-1.5 text-[11px] text-slate-600">
              <span>影响半径</span>
              <input
                v-model.number="radius"
                class="apple-input h-7 w-16 font-mono"
                type="number"
                min="3"
                max="100"
                required
              />
              <span>米</span>
            </label>
            <label class="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-800">
              <AppleSwitch v-model="forbidden" size="sm" label="设为禁入区" />
              <span>设为禁入区</span>
            </label>
          </div>
          <AppleButton
            type="submit"
            variant="primary"
            size="sm"
            :pill="false"
            block
            :disabled="!coords || !name || busy"
          >
            添加风险区域
          </AppleButton>

          <div v-if="zones?.length" class="space-y-1.5 border-t border-slate-200 pt-3">
            <div class="text-[11px] font-medium text-slate-500">已添加的社区风险区</div>
            <div
              v-for="z in zones"
              :key="z.properties.zone_id"
              class="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50/70 px-2.5 py-2"
            >
              <span class="truncate font-medium text-slate-900">{{ z.properties.name }}</span>
              <ConfirmDialog
                title="移除风险区域？"
                :description="`确认移除「${z.properties.name}」，系统将重新计算受影响的日常路线走廊。`"
                confirm-text="移除"
                tone="danger"
                @confirm="save('zones/' + z.properties.zone_id, 'DELETE')"
              >
                <template #trigger>
                  <AppleButton
                    size="xs"
                    variant="ghost"
                    :pill="false"
                    :disabled="busy"
                    class="!text-red-600 hover:!bg-red-50"
                  >
                    移除
                  </AppleButton>
                </template>
              </ConfirmDialog>
            </div>
          </div>
        </form>

        <div v-else class="flex items-center justify-between border-t border-slate-100 pt-2.5">
          <label class="inline-flex items-center gap-2 text-xs font-medium text-slate-900">
            <AppleSwitch v-model="onDuty" size="sm" label="在岗接单" />
            <span>{{ onDuty ? '在岗可接单' : '暂离岗' }}</span>
          </label>
          <AppleButton
            variant="primary"
            size="sm"
            :pill="false"
            :disabled="!coords || busy"
            @click="save('duty', 'PUT', { ...coords, on_duty: onDuty })"
          >
            保存值班状态
          </AppleButton>
        </div>
      </section>

      <section v-if="admin" class="space-y-2.5 border-t border-slate-200 pt-4">
        <h3 class="flex items-center gap-1.5 font-semibold text-slate-900">
          <Watch class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
          <span>手表设备台账</span>
        </h3>
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="d in devices"
            :key="d.device_id"
            type="button"
            class="apple-press rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 font-mono text-[11px] font-medium text-slate-800 hover:border-zju-300 hover:bg-zju-50/50"
            @click="deviceId = d.device_id; status = d.status"
          >
            #{{ d.device_id }} {{ states[d.status] }}
          </button>
        </div>
        <form class="flex gap-1.5" @submit.prevent="save('devices/' + deviceId, 'PUT', { status })">
          <input
            v-model.number="deviceId"
            type="number"
            required
            min="1"
            max="9007199254740991"
            class="apple-input h-8 min-w-0 flex-1"
            placeholder="输入设备编号"
          />
          <select v-model="status" aria-label="设备状态" class="apple-input h-8">
            <option v-for="(text, key) in states" :key="key" :value="key">{{ text }}</option>
          </select>
          <AppleButton type="submit" variant="primary" size="sm" :pill="false" :disabled="busy">
            保存
          </AppleButton>
        </form>
      </section>
    </template>
  </div>
</template>
