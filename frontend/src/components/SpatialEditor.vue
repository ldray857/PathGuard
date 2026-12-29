<script setup lang="ts">
import { ref, watch, onUnmounted, computed } from 'vue'
import { api } from '@/api/client'
import { usePathGuardStore } from '@/stores/pathguard'
const s = usePathGuardStore()
const actor = s.currentUserId
const mode = ref('风险区'),
  shape = ref('圆形'),
  name = ref(''),
  id = ref<number>(),
  radius = ref(15),
  forbidden = ref(false),
  error = ref(''),
  busy = ref(false)
const line = computed(() => mode.value === '参考步道')
const circle = computed(() => !line.value && shape.value === '圆形')
function reset() {
  id.value = undefined
  name.value = error.value = ''
  forbidden.value = false
  s.drawing = []
  s.pickPlaceMode = false
  s.pickedCoord = null
}
watch(mode, reset)
watch(
  [mode, shape],
  () => {
    s.drawPolygon = mode.value === '风险区' && shape.value === '多边形'
  },
  { immediate: true }
)
onUnmounted(() => {
  reset()
  s.drawPolygon = false
})
watch(
  () => s.pickedCoord,
  (p) => {
    if (!p || !s.pickPlaceMode) return
    if (circle.value) {
      s.drawing = []
      s.pickPlaceMode = false
    }
    s.drawing.push([p.lon, p.lat])
  }
)
function edit(key: number, title: string, points: number[][], restricted = false) {
  reset()
  id.value = key
  name.value = title
  forbidden.value = restricted
  shape.value = '多边形'
  s.drawing = points.map((p) => [p[0], p[1]])
  document.querySelector('.panel')?.scrollTo({ top: 0 })
  if (points.length) s.referenceView = { point: [points[0][1], points[0][0]] }
}
async function save(remove?: number) {
  if (busy.value || actor !== s.currentUserId) return
  if (remove && !confirm('确认删除此风险区？')) return
  const pts = s.drawing
  const key = remove || id.value
  const url = (line.value ? 'walkways' : 'zones') + (key ? '/' + key : '')
  if (!remove && pts.length < (line.value ? 2 : circle.value ? 1 : 3)) {
    error.value = '请先在地图上选取足够的点'
    return
  }
  const geometry = line.value
    ? { type: 'LineString', coordinates: pts }
    : { type: 'Polygon', coordinates: [[...pts, pts[0]]] }
  const payload = remove
    ? undefined
    : {
        name: name.value,
        ...(line.value ? {} : { forbidden: forbidden.value }),
        ...(circle.value ? { lon: pts[0][0], lat: pts[0][1], radius: radius.value } : { geometry })
      }
  busy.value = true
  error.value = ''
  try {
    await api.manage(url, remove ? 'DELETE' : key ? 'PUT' : 'POST', payload)
    if (s.currentUserId !== actor) return
    reset()
    await s.refreshDynamicData(true)
    s.notify('空间设施已更新', 'success')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <h1>空间设施</h1>
  <div class="flex gap-1">
    <button
      class="tool"
      v-for="v in ['风险区', '参考步道', '值班人员']"
      :key="v"
      :aria-pressed="v === mode"
      @click="mode = v"
    >
      {{ v }}
    </button>
  </div>
  <template v-if="mode !== '值班人员'">
    <form class="sheet" @submit.prevent="save()">
      <label>名称<input v-model.trim="name" required maxlength="48" /></label>
      <template v-if="!line">
        <label
          >范围<select
            v-model="shape"
            @change="
              () => {
                s.drawing = []
                s.pickedCoord = null
              }
            "
          >
            <option>圆形</option>
            <option>多边形</option>
          </select></label
        >
        <label v-if="circle"
          >半径（米）<input type="number" required v-model.number="radius" min="3" max="100"
        /></label>
        <label><input type="checkbox" v-model="forbidden" /> 禁入区</label>
      </template>
      <div>
        <button
          class="tool"
          type="button"
          :aria-pressed="s.pickPlaceMode"
          @click="s.pickPlaceMode = !s.pickPlaceMode"
        >
          {{ s.pickPlaceMode ? '结束选点' : '地图选点' }} · {{ s.drawing.length }}
        </button>
        <button
          type="button"
          class="tool"
          @click="
            () => {
              s.drawing.pop()
              s.pickedCoord = null
            }
          "
        >
          撤销一点
        </button>
      </div>
      <div>
        <button class="primary" :disabled="busy">{{ id ? '保存修改' : '新增' + mode }}</button
        ><button type="button" class="tool" @click="reset">取消</button>
      </div>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="line"
      ><div class="entry" v-for="w in s.mapLayers?.walkways.features" :key="w.properties.path_id">
        {{ w.properties.name }}
        <button class="tool" @click="edit(w.properties.path_id, w.properties.name, w.geometry.coordinates)">
          编辑
        </button>
      </div></template
    >
    <template v-else
      ><div class="entry" v-for="z in s.mapLayers?.danger_zones.features" :key="z.properties.zone_id">
        <span>{{ z.properties.name }} · {{ z.properties.is_forbidden ? '禁入' : '警示' }}</span>
        <button
          class="tool"
          v-if="z.geometry.type === 'Polygon' && z.geometry.coordinates.length === 1"
          @click="
            edit(
              z.properties.zone_id,
              z.properties.name || '',
              z.geometry.coordinates[0].slice(0, -1),
              z.properties.is_forbidden
            )
          "
        >
          编辑
        </button>
        <button class="tool" @click="save(z.properties.zone_id)">删除</button>
      </div></template
    >
  </template>
  <template v-else
    ><div class="entry" v-for="w in s.mapLayers?.workers.features" :key="w.properties.user_id">
      {{ w.properties.name }} · {{ w.properties.community }}
      <b>{{ w.properties.on_duty ? '在岗' : '离岗' }}</b>
    </div></template
  >
</template>
