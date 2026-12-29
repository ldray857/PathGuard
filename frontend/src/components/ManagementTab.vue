<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { Crosshair, Route, Watch } from 'lucide-vue-next'
import { api, type SampleTrip, type DeviceRow } from '@/api/client'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatCoord, formatDateTimeCompact } from '@/utils/format'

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
const states: Record<string,string> = {online:'在线',offline:'离线',maintenance:'检修',inactive:'未启用'}
const onDuty = ref(true)
const self = computed(() => store.mapLayers?.workers.features.find(f => f.properties.user_id === actor))
const coords = computed(() => {
  const point = self.value?.geometry.coordinates
  return store.pickedCoord ?? (point ? {lon:point[0],lat:point[1]} : null)
})
const area = computed(() => store.overview?.habit_corridors.features.reduce((n,f)=>n+Number(f.properties.area_m2 || 0),0) ?? 0)
const zones = computed(() => store.mapLayers?.danger_zones.features.filter(z=>z.properties.zone_type === 'community'))
function showError(e: unknown) { error.value = e instanceof Error ? e.message : '操作未完成，请重试' }
async function load() {
  if (actor !== store.currentUserId) return
  if (admin.value) devices.value = await api.devices()
  if (canReview.value) {
    const rows = await api.samples(store.selectedElderId)
    if (canReview.value) trips.value = rows
  } else trips.value = []
}
watch(canReview, () => { void load().catch(showError) }, {immediate:true})
watch(() => self.value?.properties.on_duty, duty => { onDuty.value = duty ?? true }, {immediate:true})
onUnmounted(() => { store.sampleLine=null; store.pickPlaceMode=false; store.pickedCoord=null })
async function save(path:string, method:'PUT'|'DELETE'|'POST'='PUT', data?:object) {
  if (busy.value) return
  busy.value=true
  error.value=''
  try {
    await api.manage(path,method,data)
    if (actor !== store.currentUserId) return
    store.pickedCoord=null
    store.pickPlaceMode=false
    await Promise.all([load(),store.refreshDynamicData(true)])
    if (actor === store.currentUserId) store.notify(family.value
      ? '走廊已重算，可在地图查看更新后的范围'
      : '更新已保存', 'success')
  } catch(e) { showError(e) } finally { busy.value=false }
}
</script>

<template>
  <div class="space-y-3 text-xs">
    <p v-if="error" role="alert" class="rounded-xl bg-red-50 p-3 text-red-800">{{ error }}</p>
    <section v-if="family" class="apple-card p-4">
      <h3><Route :size="16"/>典型行程审核 · {{ trips.length }} 趟</h3>
      <p v-if="!canReview">需要老人授予定位权限才能查看历史行程。</p>
      <template v-else>
        <div class="my-3 rounded-xl bg-zju-50 px-3 py-3 text-zju-900">
          走廊总面积 <strong class="ml-2 font-mono text-lg">{{ Math.round(area).toLocaleString() }}</strong> m²
          <p>每条路线采用最近 5 趟符合时段和连续性要求的已确认行程。修改后立即重算，旧告警保持不变。</p>
        </div>
        <div v-for="t in trips" :key="t.binding_id+'-'+t.trip_id" class="flex items-center justify-between gap-1 border-b border-slate-100 py-3">
          <div><b>{{ t.route_name }} · #{{ t.trip_id }}</b>
            <button class="ml-2 !bg-transparent !p-0 !text-violet-700" @click="togglePreview(t)">{{ preview === t.binding_id+'-'+t.trip_id ? '隐藏预览' : '地图预览' }}</button>
            <p>{{ formatDateTimeCompact(t.started_at) }} · {{ t.points }} 点 · {{ t.meters }} m</p>
          </div>
          <button :disabled="busy" :class="{secondary:t.is_habit_sample}" @click="save('trips/'+t.binding_id+'/'+t.trip_id+'?confirmed='+!t.is_habit_sample)">
            {{ t.is_habit_sample ? '撤销确认' : '确认样本' }}
          </button>
        </div>
        <p v-if="!trips.length">暂无可审核的历史行程</p>
      </template>
    </section>
    <template v-else>
      <section class="apple-card space-y-3 p-4">
        <h3><Crosshair :size="16"/>{{ admin ? '新建社区风险区' : '我的值班位置' }}</h3>
        <p v-if="!admin">当前{{ self?.properties.on_duty ? '在岗' : '未值班' }} · {{ formatDateTimeCompact(self?.properties.recorded_at) }}<br>更改只影响后续派单，已发送的邀请不变。</p>
        <button class="secondary" @click="store.pickPlaceMode=!store.pickPlaceMode">{{ store.pickPlaceMode?'取消选点':'地图选点' }}</button>
        <span class="ml-2 font-mono text-slate-600">{{ coords ? formatCoord(coords.lon,coords.lat) : '请在地图上选择中心点' }}</span>
        <form v-if="admin" class="space-y-3" @submit.prevent="save('zones','POST',{...coords,name,radius,forbidden})">
          <input v-model.trim="name" class="apple-input w-full" maxlength="48" required placeholder="风险区名称" />
          <label>半径（米）<input v-model.number="radius" class="apple-input ml-2 w-20" type="number" min="3" max="100" required /></label>
          <label class="ml-3"><input v-model="forbidden" type="checkbox"/> 禁入区</label>
          <p>警示区用于临近提醒。禁入区还会从走廊中扣除，进入即触发三级告警。</p>
          <button :disabled="!coords || !name || busy">添加风险区</button>
          <div v-for="z in zones" :key="z.properties.zone_id" class="flex items-center justify-between">
            {{ z.properties.name }}<button type="button" class="secondary" :disabled="busy" @click="save('zones/'+z.properties.zone_id,'DELETE')">移除</button>
          </div>
        </form>
        <div v-else class="flex items-center justify-between">
          <label><input v-model="onDuty" type="checkbox"/> 在岗接收邀请</label>
          <button :disabled="!coords || busy" @click="save('duty','PUT',{...coords,on_duty:onDuty})">保存值班信息</button>
        </div>
      </section>
      <section v-if="admin" class="apple-card p-4">
        <h3><Watch :size="16"/>设备台账</h3>
        <p>选择已有设备修改状态，或输入新编号登记。设备台账与手表实时上报状态分别维护。</p>
        <button v-for="d in devices" :key="d.device_id" class="secondary mr-2 mt-2" @click="deviceId=d.device_id;status=d.status">#{{ d.device_id }} · {{ states[d.status] }}</button>
        <form class="mt-3 flex gap-2" @submit.prevent="save('devices/'+deviceId,'PUT',{status})">
          <input v-model.number="deviceId" type="number" required min="1" max="9007199254740991" class="apple-input min-w-0 flex-1" placeholder="设备编号"/>
          <select v-model="status" aria-label="设备状态" class="apple-input"><option v-for="(text,key) in states" :key="key" :value="key">{{ text }}</option></select>
          <button :disabled="busy">保存设备</button>
        </form>
      </section>
    </template>
  </div>
</template>

<style scoped>
h3 { @apply flex items-center gap-2 text-sm font-bold text-pg-ink; }
p { @apply mt-1 text-[11px] leading-relaxed text-slate-600; }
button { @apply shrink-0 rounded-xl bg-zju-800 px-3 py-2 font-semibold text-white disabled:opacity-50; }
button.secondary { @apply bg-slate-100 text-zju-900 hover:bg-zju-100; }
</style>
