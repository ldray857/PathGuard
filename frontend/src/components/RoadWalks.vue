<script setup lang="ts">
import L from 'leaflet'
import { usePathGuardStore } from '@/stores/pathguard'
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { ArrowLeft, Pause, Play, RotateCcw } from 'lucide-vue-next'

const emit = defineEmits<{ close: [] }>()
const store = usePathGuardStore()
const canLoad = computed(() => store.currentRole === 'family' && store.users.some(u=>u.role==='elder' && u.user_id===102))
async function loadInDesk() {
  running.value = false
  if (await store.chooseScene(selected.value + 2, current.value.mode)) emit('close')
}
type Fix = { point: L.LatLngTuple; count: number; gap: number; metres: number; level: number }
type Route = { line: L.LatLngTuple[]; fixes: Fix[] }
type Walker = {
  district: string; name: string; places: string[]; speed: number
  normal: Route; detour: Route
}
const scenarios = ['日常出行', '走错路', '偏离后停留']
const modes = ref([0, 1, 2, 0])
const walkers = shallowRef<Walker[]>([])
const selected = ref(0)
const overview = ref(false)
const tick = ref(0)
const running = ref(false)
const speed = ref(30)
const error = ref(false)
const container = ref<HTMLElement>()
const mapLayers = { road:'道路', water:'水域', waterway:'河道', poi:'兴趣点' }
type Layer = keyof typeof mapLayers
const enabled = ref({road:true, water:true, waterway:true, poi:true})
const groups = { road:L.layerGroup(), water:L.layerGroup(), waterway:L.layerGroup(), poi:L.layerGroup() }
const trails = L.layerGroup()
const positions = L.layerGroup()
let map: L.Map
let timer: number | undefined
const controller = new AbortController()

// A shared clock drives four independent walks. The third scenario adds 36 stationary fixes.
const journeys = computed(() => walkers.value.map((w, i) => {
  const mode = modes.value[i]
  const route = mode ? w.detour : w.normal
  const arrival = route.fixes.length - 1
  const end = arrival + (mode === 2 ? 36 : 0)
  const first = route.fixes.findIndex(p => p.level)
  return { ...w, route, mode, end, arrival, first }
}))
const maximum = computed(() => Math.max(0, ...journeys.value.map(w => w.end)))
const states = computed(() => journeys.value.map(w => {
  const fix = w.route.fixes[Math.min(tick.value, w.arrival)]
  const stopped = w.mode === 2 ? Math.max(0, Math.min(tick.value, w.end) - w.arrival) : 0
  const status = stopped >= 31 ? '滞留提醒' : stopped ? '偏离后停留' :
    fix.level ? '偏离路线' : tick.value >= w.end ? '已到达' : tick.value ? '行走中' : '待出发'
  return { ...w, fix, stopped, status, color: stopped >= 31 ? '#be123c' : fix.level ? '#c2410c' : '#0369a1' }
}))
const current = computed(() => states.value[selected.value])
const clock = computed(() => new Date((8*3600 + tick.value*10)*1000).toISOString().slice(11,19))

function seek(t: number) {
  running.value = false
  tick.value = Math.min(t, maximum.value)
}
function toggle() {
  if (tick.value === maximum.value) tick.value = 0
  running.value = !running.value
}
watch([running, speed], () => {
  window.clearInterval(timer)
  if (running.value) timer = window.setInterval(() => {
    if (++tick.value >= maximum.value) running.value = false
  }, 10000 / speed.value)
})
function focus(index: number) {
  selected.value = index
  overview.value = false
  frame()
}
function change(mode: number) {
  modes.value[selected.value] = mode
  seek(0)
  focus(selected.value)
}
function frame() {
  if (!current.value) return
  const bounds = L.latLngBounds([])
  trails.clearLayers()
  for (const [i,w] of states.value.entries()) {
    if (!overview.value && i !== selected.value) continue
    const path = (line:L.LatLngTuple[], color:string, dashArray:string) =>
      L.polyline(line, {color, dashArray, weight:3, interactive:false, smoothFactor:0}).addTo(trails)
    path(w.normal.line, '#047857', '7 6')
    if (w.mode) path(w.detour.line, '#b45309', '3 6')
    bounds.extend(w.normal.line).extend(w.route.line)
    if (!overview.value) {
      for (const [j,point] of [w.normal.line[0],w.normal.line.at(-1)!,w.detour.line.at(-1)!].entries()) {
        if (j === 2 && !w.mode) continue
        const label = document.createElement('span')
        label.textContent = w.places[j]
        L.circleMarker(point,{radius:5,color:'#fff',fillColor:j===2?'#b45309':'#047857',fillOpacity:1})
          .bindTooltip(label,{permanent:true,direction:'bottom'}).addTo(trails)
      }
    }
  }
  map.fitBounds(bounds,{paddingTopLeft:[54,100],paddingBottomRight:[54,48],maxZoom:17,animate:false})
  draw()
}
function draw() {
  positions.clearLayers()
  states.value.forEach((w,i) => {
    if (!overview.value && i !== selected.value) return
    const line = w.route.line.slice(0,w.fix.count)
    line.push(w.fix.point)
    L.polyline(line,{color:w.color,weight:5,smoothFactor:0,interactive:false}).addTo(positions)
    L.circleMarker(w.fix.point,{radius:8,color:'#fff',weight:3,fillColor:w.color,fillOpacity:1})
      .bindTooltip(w.name,{permanent:true,direction:'top',offset:[0,-8]})
      .on('click',()=>focus(i)).addTo(positions)
  })
}
watch(tick, draw)

function syncLayers() {
  for (const key of Object.keys(groups) as Layer[]) {
    if (enabled.value[key] && map.getZoom() >= 14) groups[key].addTo(map)
    else groups[key].remove()
  }
}
watch(enabled, syncLayers, {deep:true})
async function read(file:string) {
  const response = await fetch(`/walks/${file}.json`,{signal:controller.signal})
  if (!response.ok) throw new Error(file)
  return response.json()
}
onMounted(async () => {
  map = L.map(container.value!, {preferCanvas:true}).setView([30.25,120.17],12)
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
    maxZoom:19, opacity:0.48,
    attribution:'<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors · ODbL</a>'
  }).addTo(map)
  map.createPane('context').style.zIndex='350'
  const renderer = L.canvas({pane:'context'})
  trails.addTo(map)
  positions.addTo(map)
  map.on('zoomend',syncLayers)
  map.on('resize',frame)
  try {
    const data: Walker[] = await read('index')
    const areas = await Promise.all(data.map(w=>read(w.district)))
    if (controller.signal.aborted) return
    for (const area of areas) for (const feature of area.features) {
      const key = feature.properties.layer as Layer
      const label = document.createElement('span')
      label.textContent = feature.properties.name
      L.geoJSON(feature,{
        pane:'context',
        style:()=>key==='poi'?{}:({renderer,color:key==='road'?'#aa7951':'#0284c7',weight:1.5,opacity:0.65,fillOpacity:0.28}),
        pointToLayer:(_,point)=>L.circleMarker(point,{renderer,pane:'context',radius:3,color:'#047857',weight:1,fillOpacity:0.65})
      }).bindTooltip(label,{sticky:true}).addTo(groups[key])
    }
    walkers.value = data
    frame()
    syncLayers()
  } catch {
    if (!controller.signal.aborted) error.value = true
  }
})
onUnmounted(() => {
  controller.abort()
  window.clearInterval(timer)
  map.remove()
})
</script>

<template>
  <header class="flex items-center gap-4 bg-white border-b px-4 py-3">
    <button class="flex items-center gap-1 text-sm text-zju-800" @click="$emit('close')"><ArrowLeft :size="16"/>工作台</button>
    <h1 class="font-bold">杭州四区 · 多人轨迹</h1>
    <span class="hidden sm:block text-xs text-slate-500">真实路网 · 模拟人物与轨迹 · 四人预览</span>
  </header>
  <main class="flex min-h-0 flex-1 flex-col md:flex-row">
    <section class="relative flex-1 min-h-0">
      <div ref="container" class="h-full w-full pg-basemap-light"></div>
      <div class="absolute top-3 right-3 z-[410] rounded-xl bg-white/95 shadow px-3 py-2 text-xs">
        <button class="font-bold text-zju-800" @click="overview=!overview; frame()">{{ overview?'定位所选老人':'四人总览' }}</button>
        <div class="flex gap-2 mt-2">
          <label v-for="(text,key) in mapLayers" :key="key" class="flex gap-1 items-center">
            <input v-model="enabled[key]" type="checkbox">{{ text }}
          </label>
        </div>
        <div class="mt-1 text-slate-500">14 级起显示路线周边矢量</div>
      </div>
    </section>
    <aside class="w-full md:w-80 bg-white p-4 space-y-4 overflow-y-auto max-h-[44vh] md:max-h-full">
      <p v-if="!current">{{ error?'场景数据加载失败，请刷新重试':'正在加载四区路网…' }}</p>
      <template v-else>
        <div class="flex justify-between items-center">
          <strong>同步回放</strong><time class="font-mono text-xl text-zju-800">{{ clock }}</time>
        </div>
        <div>
          <input class="w-full" aria-label="多人回放时间" type="range" min="0" :max="maximum" :value="tick" @input="seek(Number(($event.target as HTMLInputElement).value))">
          <div class="mt-2 flex items-center justify-between text-sm">
            <button class="flex items-center gap-1 rounded-full bg-zju-800 px-4 py-2 text-white" @click="toggle">
              <component :is="running?Pause:Play" :size="14"/>{{ running?'暂停':tick===maximum?'重播':'播放' }}
            </button>
            <select v-model="speed" aria-label="回放倍速"><option v-for="s in [1,10,30,60,120]" :key="s" :value="s">{{ s }}×</option></select>
            <button class="flex items-center gap-1" @click="seek(0)"><RotateCcw :size="14"/>重置</button>
          </div>
        </div>
        <div class="grid grid-cols-2 gap-2">
          <button v-for="(w,i) in states" :key="w.name" class="rounded-xl border p-2 text-left" :class="i===selected?'border-sky-600 bg-sky-50':'border-slate-200'" @click="focus(i)">
            <strong class="text-sm">{{ w.name }}</strong> <span class="text-xs text-slate-500">{{ w.district }}</span>
            <div class="text-xs mt-1" :style="{color:w.color}">{{ w.status }} · {{ w.fix.metres }} m</div>
          </button>
        </div>
        <div class="space-y-2 text-xs">
          <h2 class="font-semibold text-sm">{{ current.name }} · {{ current.speed }} m/s</h2>
          <div class="flex gap-1">
            <button v-for="(title,i) in scenarios" :key="title" :aria-pressed="current.mode===i"
              class="rounded-lg px-2 py-2" :class="current.mode===i?'bg-zju-800 text-white':'bg-slate-100'" @click="change(i)">{{ title }}</button>
          </div>
          <p class="text-slate-500">切换场景后，四人时间轴重置到 08:00。</p>
          <p class="text-emerald-700">绿虚线 · {{ current.places[0] }} → {{ current.places[1] }}</p>
          <p v-if="current.mode" class="text-amber-700">橙虚线 · 改走至{{ current.places[2] }}附近</p>
          <p>实线 · 已走 {{ current.fix.metres }} 米，距日常路线 {{ current.fix.gap }} 米</p>
          <p v-if="current.mode===2">终点停留 {{ current.stopped*10 }} 秒</p>
          <div class="flex flex-wrap gap-2 text-zju-800 font-semibold">
            <button v-if="current.first>=0" @click="seek(current.first)">跳至偏离</button>
            <button v-if="current.mode===2" @click="seek(current.arrival+31)">跳至滞留</button>
            <button @click="seek(current.end)">跳至行程结束</button>
          </div>
        </div>
        <div v-if="canLoad" class="space-y-1">
          <button class="w-full rounded-xl bg-zju-800 text-sm py-2 font-semibold text-white" :disabled="store.switchingScene" @click="loadInDesk">
            载入{{ current.name }}到守护工作台
          </button>
          <p class="text-xs text-slate-500">从起点接入实库，仅重置该老人的轨迹、告警和派单。</p>
        </div>
        <p class="text-xs leading-5 text-slate-500">每 10 秒采样一次。连续 3 点距日常路线超过 15 米提示偏离，偏离后在终点静止 310 秒提示滞留。人物与场景均为模拟，提醒仅在本页显示。</p>
      </template>
    </aside>
  </main>
</template>
