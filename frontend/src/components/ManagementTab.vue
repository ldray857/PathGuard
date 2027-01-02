<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { Crosshair, Watch } from 'lucide-vue-next'
import { api, type SampleTrip, type DeviceRow } from '@/api/client'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatCoord, formatDateTimeCompact } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
const emit = defineEmits(['review'])

defineProps<{ devicesOnly?: boolean }>()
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
const deviceId = ref<number>()
const status = ref('inactive')
const states: Record<string, string> = {
  online: '在线',
  offline: '离线',
  maintenance: '检修中',
  inactive: '未启用'
}
const onDuty = ref(false)

const self = computed(() => store.mapLayers?.workers.features.find((f) => f.properties.user_id === actor))
const dutyRegistered = computed(() => {
  if (store.workerDuty !== null) return store.workerDuty.registered
  return Boolean(self.value)
})
const coords = computed(() => {
  if (store.pickedCoord) return store.pickedCoord
  if (store.workerDuty?.registered && store.workerDuty.lon != null && store.workerDuty.lat != null) {
    return { lon: store.workerDuty.lon, lat: store.workerDuty.lat }
  }
  const point = self.value?.geometry.coordinates
  return point ? { lon: point[0], lat: point[1] } : null
})
// 使用数据库 ST_Union 去重后的走廊并集面积，避免同一老人多条重叠走廊重复累加
const area = computed(
  () =>
    store.overview?.corridor_area_m2 ??
    store.tracks?.summary?.corridor_area_m2 ??
    (store.simState?.playback_enabled ? store.simState.corridor_area_m2 : 0) ??
    0
)
function showError(e: unknown) {
  error.value = e instanceof Error ? e.message : '操作失败'
}

async function load() {
  if (actor !== store.currentUserId) return
  if (admin.value) {
    const rows = await api.devices()
    if (actor !== store.currentUserId) return
    devices.value = rows
  }
  if (canReview.value) {
    const rows = await api.samples(store.selectedElderId)
    if (actor !== store.currentUserId) return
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
  () => [store.workerDuty?.registered, store.workerDuty?.on_duty, self.value?.properties.on_duty],
  () => {
    if (store.workerDuty !== null) {
      onDuty.value = store.workerDuty.registered ? store.workerDuty.on_duty : false
    } else {
      onDuty.value = Boolean(self.value?.properties.on_duty)
    }
  },
  { immediate: true }
)
function togglePickDuty() {
  store.pickPlaceMode = !store.pickPlaceMode
  store.modalPickingHint = store.pickPlaceMode ? '点击地图更新值班位置' : ''
}

watch(
  () => store.pickedCoord,
  (coord) => {
    if (coord && !family.value && !admin.value) {
      store.pickPlaceMode = false
      store.modalPickingHint = ''
    }
  }
)

onUnmounted(() => {
  store.sampleLine = null
  store.pickPlaceMode = false
  store.modalPickingHint = ''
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
      if (family.value) emit('review')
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
  <div class="space-y-5 text-[14px]">
    <p v-if="error" role="alert" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-red-800">
      {{ error }}
    </p>

    <!-- Family: Daily Route Samples -->
    <section v-if="family" class="space-y-3">
      <div class="flex items-start justify-between gap-2">
        <div>
          <h3 class="text-[15px] font-semibold text-pg-ink">日常路线样本</h3>
          <p class="mt-0.5 text-[13px] text-pg-ink-muted">
            确认常走的历史行程后，系统会据此更新日常活动走廊范围
          </p>
        </div>
        <span
          class="tabular shrink-0 rounded-md border border-zju-200 bg-zju-50 px-2 py-0.5 font-mono text-[13px] font-semibold text-zju-800"
        >
          {{ Math.round(area).toLocaleString() }} m²
        </span>
      </div>

      <p
        v-if="!canReview"
        class="rounded-lg border border-dashed border-pg-border-strong px-3 py-5 text-center text-[13px] text-pg-ink-muted"
      >
        当前未获得定位授权，无法查看历史行程
      </p>

      <template v-else>
        <div v-if="trips.length" class="divide-y divide-pg-border border-y border-pg-border">
          <div
            v-for="t in trips"
            :key="t.binding_id + '-' + t.trip_id"
            class="flex items-center justify-between gap-2 py-2.5"
          >
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <span class="truncate font-semibold text-pg-ink">
                  {{ t.route_name }} #{{ t.trip_id }}
                </span>
                <button
                  type="button"
                  class="shrink-0 text-[13px] font-medium text-zju-800 hover:text-zju-hover hover:underline"
                  @click="togglePreview(t)"
                >
                  {{ preview === t.binding_id + '-' + t.trip_id ? '隐藏轨迹' : '地图预览' }}
                </button>
              </div>
              <div class="tabular mt-0.5 text-[13px] text-pg-ink-muted">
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
          class="rounded-xl border border-dashed border-slate-200 px-3 py-5 text-center text-[13px] text-slate-400"
        >
          暂无历史出行记录
        </p>
      </template>
    </section>

    <!-- Admin / Worker Management -->
    <template v-else>
      <section v-if="!devicesOnly" class="space-y-3">
        <div class="flex items-center justify-between">
          <div>
            <h3 class="text-[15px] font-semibold text-pg-ink">值班状态与位置</h3>
            <p class="mt-0.5 text-[13px] text-pg-ink-muted">更新当前位置后，派单将按新位置就近计算</p>
          </div>
          <AppleButton
            size="xs"
            :pill="false"
            :variant="store.pickPlaceMode ? 'primary' : 'secondary'"
            @click="togglePickDuty"
          >
            <Crosshair class="h-3 w-3" aria-hidden="true" />
            <span>{{ store.pickPlaceMode ? '取消选点' : '地图选点' }}</span>
          </AppleButton>
        </div>

        <p
          v-if="!dutyRegistered"
          class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[13px] text-amber-800"
        >
          当前账号尚未在数据库登记值班位置，请先点击“地图选点”并保存后方可参与在岗派单。
        </p>

        <div
          class="tabular rounded-lg border border-pg-border bg-pg-subtle px-3 py-2 font-mono text-[13px] text-pg-ink-secondary"
        >
          坐标：{{ coords ? formatCoord(coords.lon, coords.lat) : '请先在地图上点击位置' }}
        </div>

        <div class="flex items-center justify-between border-t border-pg-border pt-2.5">
          <div class="inline-flex items-center gap-2 text-[14px] font-medium text-pg-ink">
            <AppleSwitch v-model="onDuty" size="sm" label="在岗接单" />
            <span>{{ onDuty ? '在岗可接单' : '暂离岗' }}</span>
          </div>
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

      <section v-if="admin" class="space-y-2.5 border-t border-pg-border pt-4">
        <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-pg-ink">
          <Watch class="h-3.5 w-3.5 text-pg-ink-muted" aria-hidden="true" />
          <span>手表设备台账</span>
        </h3>
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="d in devices"
            :key="d.device_id"
            type="button"
            class="apple-press rounded-lg border border-pg-border bg-pg-subtle px-2 py-1 font-mono text-[13px] font-medium text-pg-ink hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
            @click="
              () => {
                deviceId = d.device_id
                status = d.status
              }
            "
          >
            #{{ d.device_id }} {{ states[d.status] }}
          </button>
        </div>
        <form
          class="flex gap-1.5"
          @submit.prevent="deviceId ? save('devices/' + deviceId, 'PUT', { status }) : undefined"
        >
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
