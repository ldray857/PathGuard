<script setup lang="ts">
import L from 'leaflet'
import 'leaflet-polylinedecorator'
import { useDebounceFn, useResizeObserver } from '@vueuse/core'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  CarFront,
  CheckCircle2,
  Crosshair,
  Footprints,
  LocateFixed,
  Maximize2,
  Minus,
  Navigation,
  Plus,
  Siren,
  X
} from 'lucide-vue-next'
import {
  TooltipContent,
  TooltipPortal,
  TooltipProvider,
  TooltipRoot,
  TooltipTrigger
} from 'reka-ui'
import { attachReferences } from './map/referenceLayers'
import { buildHospitalSvg } from './map/hospitalIcon'
import MapLayersPopover from './map/MapLayersPopover.vue'
import MapLegendPopover from './map/MapLegendPopover.vue'
import { type BasemapId, usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import type { RescueState } from '@/types/api'
import {
  ALERT_LEVEL_META,
  QUALITY_META,
  formatAreaWan,
  formatMeters,
  formatPlaceType,
  formatTimeShort,
  parseFenceCenter,
  pointToLatLng
} from '@/utils/format'

const props = defineProps<{ demo: boolean }>()
const emit = defineEmits(['reset'])
const store = usePathGuardStore()
const prefs = usePreferencesStore()

const mapEl = ref<HTMLElement | null>(null)
const tileErrorCount = ref(0)
const waitingForTiles = ref(true)
const currentZoom = ref(16)
const minZoom = ref(3)
const maxZoom = ref(19)
const canZoomIn = computed(() => currentZoom.value < maxZoom.value)
const canZoomOut = computed(() => currentZoom.value > minZoom.value)
const localAvailable = computed(() => props.demo && store.dataMode === 'postgres')

// 杭州拱墅小河直街参考坐标
const DEFAULT_CENTER: [number, number] = [30.308495, 120.132773]
const DEFAULT_ZOOM = 15
const HOSPITAL_MIN_ZOOM = 13

const BASEMAPS: Record<
  BasemapId,
  { label: string; url: string; attribution: string; subdomains?: string; maxZoom: number }
> = {
  local_light: {
    label: '本地路网',
    url: '',
    attribution: '',
    maxZoom: 19
  },
  osm: {
    label: '标准',
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap',
    maxZoom: 19
  },
  osm_hot: {
    label: '人文',
    url: 'https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap, HOT',
    subdomains: 'abc',
    maxZoom: 19
  },
  esri_imagery: {
    label: '影像',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Tiles &copy; Esri',
    maxZoom: 19
  }
}

let map: L.Map | null = null
let disposeReferences: (() => void) | undefined
let baseTileLayer: L.TileLayer | null = null

const groups = {
  nearbyRadius: L.layerGroup(),
  circularFence: L.layerGroup(),
  corridor: L.layerGroup(),
  dangerZones: L.layerGroup(),
  walkways: L.layerGroup(),
  familiarPlaces: L.layerGroup(),
  tracks: L.layerGroup(),
  hospitals: L.layerGroup(),
  workers: L.layerGroup(),
  nearbyWorkers: L.layerGroup(),
  guidance: L.layerGroup(),
  rescue: L.layerGroup(),
  rescuePins: L.layerGroup(),
  elder: L.layerGroup(),
  others: L.layerGroup(),
  drawing: L.layerGroup(),
  picked: L.layerGroup()
}

// 持久 Marker 集合与平滑插值动画（避免高频 clearLayers 重建导致 tooltip 从左上角飞入）
type DeferredSyncKey =
  | 'hospitals'
  | 'nearbyWorkers'
  | 'nearbyRadius'
  | 'rescue'
  | 'elder'
  | 'others'
  | 'tracks'
  | 'corridors'
  | 'circularFence'
  | 'dangerZones'
  | 'walkways'
  | 'familiarPlaces'
  | 'workers'
  | 'guidance'

const nearbyWorkerMarkers = new Map<number, L.Marker>()
const hospitalMarkers = new Map<
  string,
  { marker: L.Marker; permanent: boolean; target: boolean; size: number; label: string }
>()
const workerAnimTargets = new Map<number, { from: [number, number]; to: [number, number]; start: number }>()
let workerAnimRaf = 0
let lastSimTimeMs: number | null = null
let workerSnapPending = false
let rescueSnapPending = false
let elderMarker: L.Marker | null = null
let elderMarkerColor = ''
let elderMarkerTooltip = ''
let lastRescueKey = ''
let lastRescueElderId = -1
let rescueCarMarker: L.Marker | null = null
let rescueCarTooltip = ''
let rescueCarTarget: {
  from: [number, number]
  to: [number, number]
  path?: [number, number][]
  cumLen?: number[]
  totalLen?: number
  start: number
} | null = null
let rescueCarRaf = 0
let lastTaxiRoute: [number, number][] = []
let rescueDestMarker: L.Marker | null = null
let rescueDestKey = ''
let resizeRaf = 0
let isZooming = false
let zoomEndRaf = 0
let pendingResize = false
let pendingFitRescue = false
const dirtyAfterZoom = new Set<DeferredSyncKey>()

function isMapAnimating(): boolean {
  return isZooming || Boolean(mapEl.value?.classList.contains('leaflet-zoom-anim'))
}

function clearHospitalMarkers() {
  groups.hospitals.clearLayers()
  hospitalMarkers.clear()
}

function clearElderMarker() {
  groups.elder.clearLayers()
  elderMarker = null
  elderMarkerColor = ''
  elderMarkerTooltip = ''
}

function clearRescuePins() {
  groups.rescuePins.clearLayers()
  rescueCarMarker = null
  rescueCarTooltip = ''
  lastTaxiRoute = []
  rescueDestMarker = null
  rescueDestKey = ''
}

function stopDynamicRafs() {
  if (workerAnimRaf) {
    cancelAnimationFrame(workerAnimRaf)
    workerAnimRaf = 0
  }
  if (rescueCarRaf) {
    cancelAnimationFrame(rescueCarRaf)
    rescueCarRaf = 0
  }
}

useResizeObserver(mapEl, () => {
  if (!map) return
  if (isMapAnimating()) {
    pendingResize = true
    return
  }
  if (resizeRaf) cancelAnimationFrame(resizeRaf)
  resizeRaf = requestAnimationFrame(() => {
    if (!map) return
    if (isMapAnimating()) {
      pendingResize = true
    } else {
      map.invalidateSize({ animate: false, pan: false })
    }
    resizeRaf = 0
  })
})

let viewTileLoads = 0
let viewTileErrors = 0

function attachBasemap(id: BasemapId) {
  if (!map) return
  if (baseTileLayer) {
    baseTileLayer.remove()
    baseTileLayer = null
  }
  tileErrorCount.value = 0
  viewTileLoads = 0
  viewTileErrors = 0
  waitingForTiles.value = true
  if (id === 'local_light' && localAvailable.value) {
    minZoom.value = 10
    map.setMinZoom(10)
    if (map.getZoom() < 10) map.setZoom(10)
    currentZoom.value = map.getZoom()
    return
  }
  minZoom.value = 3
  map.setMinZoom(3)
  currentZoom.value = map.getZoom()
  const cfg = id === 'local_light' ? BASEMAPS.osm : (BASEMAPS[id] ?? BASEMAPS.osm)
  const layer = L.tileLayer(cfg.url, {
    attribution: cfg.attribution,
    subdomains: cfg.subdomains ?? 'abc',
    maxZoom: cfg.maxZoom,
    keepBuffer: 4,
    updateWhenZooming: false,
    updateWhenIdle: true
  })
  layer.on('tileload', () => {
    if (layer !== baseTileLayer) return
    viewTileLoads += 1
    viewTileErrors = 0
    waitingForTiles.value = false
  })
  layer.on('tileerror', () => {
    if (layer !== baseTileLayer) return
    tileErrorCount.value += 1
    viewTileErrors += 1
    if (viewTileErrors >= 4 && viewTileLoads === 0) {
      waitingForTiles.value = true
    }
  })
  layer.addTo(map)
  layer.bringToBack()
  baseTileLayer = layer
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function haversineMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000
  const dLat = ((lat2 - lat1) * Math.PI) / 180
  const dLon = ((lon2 - lon1) * Math.PI) / 180
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos((lat1 * Math.PI) / 180) *
      Math.cos((lat2 * Math.PI) / 180) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2)
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a))
}

function getElderAnchorLatLng(): [number, number] | null {
  const latestLL = pointToLatLng(store.effectiveLatestState?.geom)
  if (latestLL) return latestLL
  if (store.nearbyElderAnchor && store.nearbyElderAnchor.length >= 2) {
    return [store.nearbyElderAnchor[1], store.nearbyElderAnchor[0]]
  }
  return null
}

function formatEta(seconds: number | null | undefined): string {
  if (seconds == null || seconds <= 0) return ''
  if (seconds < 60) return `${Math.round(seconds)}秒`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return s > 0 ? `${m}分${s}秒` : `${m}分钟`
}

const activeRescue = computed<RescueState | null>(() => {
  const r = store.rescue
  if (!r || r.phase === 'none') return null
  return r
})

const rescueBannerMeta = computed(() => {
  const r = activeRescue.value
  if (!r) return null
  const distText = r.remaining_m != null && r.remaining_m > 0 ? `剩余 ${formatMeters(r.remaining_m)}` : ''
  const etaText = r.eta_seconds != null && r.eta_seconds > 0 ? `约 ${formatEta(r.eta_seconds)}` : ''
  const tail = [distText, etaText].filter(Boolean).join(' · ')
  switch (r.phase) {
    case 'waiting_worker':
      return {
        tone: 'amber',
        title: `${r.worker_name ?? '网格员'}正骑电动车赶往老人位置`,
        sub: tail || r.message || '请留意实时路线'
      }
    case 'escorting_home':
      return {
        tone: 'zju',
        title: `${r.worker_name ?? '网格员'}正在护送回家`,
        sub: tail || r.message || '沿路线步行返回'
      }
    case 'taxi_to_hospital':
      return {
        tone: 'rose',
        title: `打车送医 · ${r.destination_name ?? '最近医院'}`,
        sub: tail || r.message || `${r.worker_name ?? '网格员'}同行护送中`
      }
    case 'completed_home':
      return {
        tone: 'zju',
        title: r.message || '已由网格员护送回家',
        sub: r.completed_at ? `抵达时间 ${formatTimeShort(r.completed_at)}` : '行程已结束'
      }
    case 'arrived_hospital':
      return {
        tone: 'rose',
        title: r.message || `已抵达${r.destination_name ?? '医院'}`,
        sub: r.completed_at ? `抵达时间 ${formatTimeShort(r.completed_at)}` : '已交接就医'
      }
    default:
      return null
  }
})

// 医院 POI 按视窗和缩放级别加载（zoom < 13 强制清空）
const refreshViewportHospitals = useDebounceFn(() => {
  if (!map || isMapAnimating()) return
  const z = map.getZoom()
  currentZoom.value = z
  if (!store.layers.hospitals || z < HOSPITAL_MIN_ZOOM) {
    clearHospitalMarkers()
    void store.fetchHospitals('', Math.floor(z))
    return
  }
  const b = map.getBounds().pad(0.08)
  const bbox = `${b.getWest().toFixed(5)},${b.getSouth().toFixed(5)},${b.getEast().toFixed(5)},${b.getNorth().toFixed(5)}`
  void store.fetchHospitals(bbox, Math.round(z))
}, 220)

function isTargetHospital(name: string, lat: number, lon: number): boolean {
  const r = activeRescue.value
  if (!r) return false
  if (r.destination_type !== 'hospital') return false
  if (r.phase !== 'taxi_to_hospital' && r.phase !== 'arrived_hospital' && r.phase !== 'waiting_worker') {
    return false
  }
  if (r.destination_name && name === r.destination_name) return true
  if (r.destination_lat != null && r.destination_lon != null) {
    return haversineMeters(lat, lon, r.destination_lat, r.destination_lon) <= 40
  }
  return false
}

function hospitalLabelPriority(kind: string | null | undefined, target: boolean): number {
  if (target) return 0
  if (kind === '综合医院') return 1
  if (kind === '中医院' || kind === '妇幼保健') return 2
  if (kind === '专科医院') return 3
  if (kind === '医院') return 4
  return 5
}

function buildHospitalIcon(size: number, target: boolean): L.DivIcon {
  const iconHtml = target
    ? `<div style="position:relative;width:${size}px;height:${size}px;display:flex;align-items:center;justify-content:center;">
         <span class="pg-beacon-ring" style="position:absolute;inset:-4px;border-radius:999px;background:#be123c;"></span>
         <span style="position:relative;display:flex;align-items:center;justify-content:center;">${buildHospitalSvg({ size: 32, target: true, shadow: true })}</span>
       </div>`
    : `<div style="width:${size}px;height:${size}px;display:flex;align-items:center;justify-content:center;">${buildHospitalSvg({ size, target: false, shadow: true })}</div>`
  return L.divIcon({
    className: '',
    html: iconHtml,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2]
  })
}

function syncHospitals() {
  if (!map) return
  if (isMapAnimating()) {
    dirtyAfterZoom.add('hospitals')
    return
  }
  if (!store.layers.hospitals || currentZoom.value < HOSPITAL_MIN_ZOOM) {
    clearHospitalMarkers()
    return
  }
  const list = store.hospitals ?? []
  if (!list.length) {
    clearHospitalMarkers()
    return
  }

  const elderLL = getElderAnchorLatLng()
  const placedLabels: L.Point[] = []
  const allowPermanent = currentZoom.value >= 14
  const maxPermanent = currentZoom.value >= 16 ? 24 : currentZoom.value >= 15 ? 16 : 10
  const alive = new Set<string>()

  // 优先给目标医院与综合/中医院分配常驻名称标签，避免社区卫生服务点遮挡三甲医院
  const sorted = [...list].sort((a, b) => {
    const ta = isTargetHospital(a.name, a.lat, a.lon)
    const tb = isTargetHospital(b.name, b.lat, b.lon)
    const pa = hospitalLabelPriority(a.kind, ta)
    const pb = hospitalLabelPriority(b.kind, tb)
    if (pa !== pb) return pa - pb
    if (elderLL) {
      return (
        haversineMeters(elderLL[0], elderLL[1], a.lat, a.lon) -
        haversineMeters(elderLL[0], elderLL[1], b.lat, b.lon)
      )
    }
    return 0
  })

  for (const h of sorted) {
    const ll: [number, number] = [h.lat, h.lon]
    const target = isTargetHospital(h.name, h.lat, h.lon)
    // 抵达阶段由救援层独占绘制终点徽章与「已抵达」标签，避免双层标注叠压
    if (target && activeRescue.value?.phase === 'arrived_hospital') continue
    const key = h.id || `${h.name}|${h.lat}|${h.lon}`
    alive.add(key)

    const size = target ? 36 : currentZoom.value >= 15 ? 28 : 24
    const distM =
      h.distance_m != null
        ? h.distance_m
        : elderLL
          ? haversineMeters(elderLL[0], elderLL[1], h.lat, h.lon)
          : null

    const metaParts = [h.district, h.kind].filter(Boolean).map((s) => escapeHtml(String(s)))
    const popupHtml = `
      <div class="font-bold text-rose-700 text-[14px]">${escapeHtml(h.name)}${target ? '（目标医院）' : ''}</div>
      ${metaParts.length ? `<div class="mt-0.5 text-[13px] text-slate-600">${metaParts.join(' · ')}</div>` : ''}
      ${h.address ? `<div class="mt-0.5 text-[13px] text-slate-500">${escapeHtml(h.address)}</div>` : ''}
      ${distM != null ? `<div class="mt-1 text-[13px] font-medium text-slate-700">距当前老人直线约 ${formatMeters(distM)}</div>` : ''}
    `

    let permanent = target
    if (!permanent && allowPermanent && placedLabels.length < maxPermanent) {
      const pt = map.latLngToContainerPoint(ll)
      const mapSize = map.getSize()
      const inView = pt.x >= 40 && pt.y >= 40 && pt.x <= mapSize.x - 40 && pt.y <= mapSize.y - 40
      const collides = placedLabels.some((p) => Math.abs(p.x - pt.x) < 120 && Math.abs(p.y - pt.y) < 34)
      if (inView && !collides) {
        permanent = true
        placedLabels.push(pt)
      }
    }

    const shortLabel = h.name.length > 10 ? h.name.slice(0, 10) + '…' : h.name
    const labelText = escapeHtml(target ? h.name : shortLabel)
    const offset: L.PointExpression = [0, target ? -24 : -(size / 2 + 4)]
    const tooltipClass = target ? 'pg-map-label pg-hospital-target' : 'pg-map-label pg-hospital-label'

    const existing = hospitalMarkers.get(key)
    if (existing) {
      existing.marker.setLatLng(ll)
      existing.marker.setPopupContent(popupHtml)
      if (existing.target !== target || existing.size !== size) {
        existing.marker.setIcon(buildHospitalIcon(size, target))
        existing.marker.setZIndexOffset(target ? 820 : 320)
      }
      if (existing.permanent !== permanent || existing.target !== target || existing.label !== labelText) {
        existing.marker.unbindTooltip()
        existing.marker.bindTooltip(labelText, {
          permanent,
          direction: 'top',
          offset,
          className: tooltipClass
        })
      }
      existing.permanent = permanent
      existing.target = target
      existing.size = size
      existing.label = labelText
      continue
    }

    const marker = L.marker(ll, {
      icon: buildHospitalIcon(size, target),
      zIndexOffset: target ? 820 : 320
    })
      .bindPopup(popupHtml)
      .bindTooltip(labelText, {
        permanent,
        direction: 'top',
        offset,
        className: tooltipClass
      })
      .addTo(groups.hospitals)

    hospitalMarkers.set(key, { marker, permanent, target, size, label: labelText })
  }

  for (const [key, entry] of hospitalMarkers) {
    if (!alive.has(key)) {
      groups.hospitals.removeLayer(entry.marker)
      hospitalMarkers.delete(key)
    }
  }
}

// 5km 守护范围虚线圈
function syncNearbyRadius() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('nearbyRadius')
    return
  }
  groups.nearbyRadius.clearLayers()
  if (!store.layers.nearbyRadius) return
  if (store.currentRole === 'admin' && store.showAll) return
  const anchor = getElderAnchorLatLng()
  if (!anchor) return
  const radiusM = store.nearbyRadiusM || 5000

  L.circle(anchor, {
    radius: radiusM,
    color: '#4A6FA5',
    weight: 1.6,
    dashArray: '8 7',
    opacity: 0.65,
    fillColor: '#6495CC',
    fillOpacity: 0.04,
    interactive: false
  }).addTo(groups.nearbyRadius)

  // 顶部北侧微标：5km
  const northLat = anchor[0] + radiusM / 111320
  L.marker([northLat, anchor[1]], {
    interactive: false,
    keyboard: false,
    icon: L.divIcon({
      className: '',
      iconSize: [72, 20],
      iconAnchor: [36, 10],
      html: `<span style="display:inline-flex;align-items:center;justify-content:center;padding:1px 8px;border-radius:999px;background:rgba(255,255,255,0.94);border:1px solid rgba(74,111,165,0.42);color:#003F88;font-size:13px;font-weight:600;white-space:nowrap;">${(radiusM / 1000).toFixed(0)}km 范围</span>`
    })
  }).addTo(groups.nearbyRadius)
}

function stepWorkerAnimations(now: number) {
  if (isMapAnimating()) {
    workerAnimRaf = 0
    return
  }
  let active = false
  const duration = 920
  for (const [id, anim] of workerAnimTargets) {
    const marker = nearbyWorkerMarkers.get(id)
    if (!marker) {
      workerAnimTargets.delete(id)
      continue
    }
    const t = Math.min(1, (now - anim.start) / duration)
    // linear interpolation pairs seamlessly with 1 Hz worker updates
    const lat = anim.from[0] + (anim.to[0] - anim.from[0]) * t
    const lon = anim.from[1] + (anim.to[1] - anim.from[1]) * t
    marker.setLatLng([lat, lon])
    if (t < 1) active = true
    else workerAnimTargets.delete(id)
  }
  if (active) {
    workerAnimRaf = requestAnimationFrame(stepWorkerAnimations)
  } else {
    workerAnimRaf = 0
  }
}

function workerBadgeIcon(assigned: boolean, onDuty: boolean, phase?: string): L.DivIcon {
  const color = assigned
    ? phase === 'taxi_to_hospital'
      ? '#dc2626'
      : phase === 'escorting_home'
        ? '#2563A8'
        : '#d97706'
    : onDuty
      ? '#2B5B9E'
      : '#94a3b8'
  const size = assigned ? 34 : 24
  const ring = assigned
    ? `<span class="pg-beacon-ring" style="position:absolute;inset:-4px;border-radius:999px;background:${color};"></span>`
    : ''
  const innerSize = assigned ? 24 : 20
  return L.divIcon({
    className: '',
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    html: `<div style="position:relative;width:${size}px;height:${size}px;display:flex;align-items:center;justify-content:center;">
      ${ring}
      <span style="position:relative;width:${innerSize}px;height:${innerSize}px;border-radius:999px;background:${color};border:2px solid #fff;box-shadow:0 2px 8px rgba(15,23,42,0.28);display:flex;align-items:center;justify-content:center;">
        <svg width="${assigned ? 13 : 11}" height="${assigned ? 13 : 11}" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M5 20a7 7 0 0 1 14 0"/></svg>
      </span>
    </div>`
  })
}

function syncNearbyWorkers() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('nearbyWorkers')
    return
  }
  const show =
    store.layers.nearbyWorkers &&
    !(store.currentRole === 'admin' && store.showAll) &&
    Boolean(getElderAnchorLatLng())
  if (!show) {
    groups.nearbyWorkers.clearLayers()
    nearbyWorkerMarkers.clear()
    workerAnimTargets.clear()
    return
  }

  const r = activeRescue.value
  const list = store.nearbyWorkers ?? []
  const alive = new Set<number>()
  const hideAssignedMarker =
    r?.phase === 'taxi_to_hospital' || r?.phase === 'escorting_home'
  const shouldSnap = workerSnapPending
  workerSnapPending = false
  if (shouldSnap && workerAnimRaf) {
    cancelAnimationFrame(workerAnimRaf)
    workerAnimRaf = 0
    workerAnimTargets.clear()
  }

  const activeSpeed = Math.max(1, store.simState?.speed ?? 1)
  const isPlaying =
    store.simState?.status === 'running' || store.simState?.status === 'playing'
  // 最高巡逻/骑行速度约 7 m/s，留足余量使 1×–60× 正常播放平滑插值，seek 仍瞬移
  const maxSmoothMoveM = isPlaying ? Math.max(60, activeSpeed * 12) : 60

  for (const w of list) {
    const isAssigned = Boolean(w.assigned || (r?.worker_id != null && r.worker_id === w.user_id))
    // 送医（同乘出租车）与护送回家（同行步行）阶段隐藏已汇合网格员的独立图标，避免双图标叠压或错位
    if (isAssigned && hideAssignedMarker) continue
    alive.add(w.user_id)
    const targetLL: [number, number] =
      isAssigned && r?.worker_lat != null && r?.worker_lon != null
        ? [r.worker_lat, r.worker_lon]
        : [w.lat, w.lon]

    const statusText = isAssigned ? '响应中' : w.on_duty ? '在岗' : '离岗'
    const tooltipText = `${escapeHtml(w.name)} · ${formatMeters(w.distance_m)} · ${statusText}`
    const popupHtml = `
      <div class="font-bold text-slate-900 text-[14px]">${escapeHtml(w.name)}${isAssigned ? ' · 正在响应' : ''}</div>
      <div class="mt-0.5 text-[13px] text-slate-600">${escapeHtml(w.community || '社区网格')} · ${statusText}</div>
      <div class="mt-0.5 text-[13px] text-slate-600">距老人 ${formatMeters(w.distance_m)}</div>
      ${w.recorded_at ? `<div class="mt-0.5 text-[13px] text-slate-500">更新于 ${formatTimeShort(w.recorded_at)}</div>` : ''}
    `

    const icon = workerBadgeIcon(isAssigned, w.on_duty, r?.phase)
    const existing = nearbyWorkerMarkers.get(w.user_id)
    if (existing) {
      const cur = existing.getLatLng()
      existing.setIcon(icon)
      existing.setZIndexOffset(isAssigned ? 850 : w.on_duty ? 460 : 300)
      existing.setTooltipContent(tooltipText)
      existing.setPopupContent(popupHtml)
      const moved = haversineMeters(cur.lat, cur.lng, targetLL[0], targetLL[1])
      if (!shouldSnap && moved > 0.3 && moved < maxSmoothMoveM) {
        workerAnimTargets.set(w.user_id, {
          from: [cur.lat, cur.lng],
          to: targetLL,
          start: performance.now()
        })
        if (!workerAnimRaf) workerAnimRaf = requestAnimationFrame(stepWorkerAnimations)
      } else if (shouldSnap || moved >= maxSmoothMoveM) {
        workerAnimTargets.delete(w.user_id)
        existing.setLatLng(targetLL)
      }
      continue
    }

    const marker = L.marker(targetLL, {
      icon,
      zIndexOffset: isAssigned ? 850 : w.on_duty ? 460 : 300
    })
      .bindTooltip(tooltipText, {
        direction: 'top',
        offset: [0, -14],
        className: 'pg-map-label'
      })
      .bindPopup(popupHtml)
      .addTo(groups.nearbyWorkers)
    nearbyWorkerMarkers.set(w.user_id, marker)
  }

  // 若救援已分配网格员且尚未汇合同行、暂不在 nearbyWorkers 列表中，单独补充绘制
  if (
    !hideAssignedMarker &&
    r?.worker_id != null &&
    !alive.has(r.worker_id) &&
    r.worker_lat != null &&
    r.worker_lon != null
  ) {
    const id = r.worker_id
    alive.add(id)
    const targetLL: [number, number] = [r.worker_lat, r.worker_lon]
    const icon = workerBadgeIcon(true, true, r.phase)
    const name = r.worker_name ?? '响应网格员'
    const existing = nearbyWorkerMarkers.get(id)
    if (existing) {
      existing.setLatLng(targetLL).setIcon(icon).setZIndexOffset(850)
    } else {
      nearbyWorkerMarkers.set(
        id,
        L.marker(targetLL, { icon, zIndexOffset: 850 })
          .bindTooltip(`${escapeHtml(name)} · 响应中`, {
            direction: 'top',
            offset: [0, -14],
            className: 'pg-map-label'
          })
          .addTo(groups.nearbyWorkers)
      )
    }
  }

  for (const [id, marker] of nearbyWorkerMarkers) {
    if (!alive.has(id)) {
      groups.nearbyWorkers.removeLayer(marker)
      nearbyWorkerMarkers.delete(id)
      workerAnimTargets.delete(id)
    }
  }
}

function projectOntoRoute(
  route: [number, number][],
  p: [number, number]
): { segIdx: number; t: number; distM: number; arcM: number } | null {
  if (route.length < 2) return null
  const mPerLat = 111320
  const mPerLon = 111320 * Math.cos((p[0] * Math.PI) / 180)
  let bestDist = Infinity
  let bestSeg = 0
  let bestT = 0
  let bestArc = 0
  let accArc = 0
  for (let i = 0; i < route.length - 1; i++) {
    const a = route[i]
    const b = route[i + 1]
    const segLen = haversineMeters(a[0], a[1], b[0], b[1])
    const ax = (a[1] - p[1]) * mPerLon
    const ay = (a[0] - p[0]) * mPerLat
    const bx = (b[1] - p[1]) * mPerLon
    const by = (b[0] - p[0]) * mPerLat
    const dx = bx - ax
    const dy = by - ay
    const lenSq = dx * dx + dy * dy
    const t = lenSq > 1e-6 ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / lenSq)) : 0
    const px = ax + dx * t
    const py = ay + dy * t
    const dist = Math.hypot(px, py)
    if (dist < bestDist) {
      bestDist = dist
      bestSeg = i
      bestT = t
      bestArc = accArc + segLen * t
    }
    accArc += segLen
  }
  return { segIdx: bestSeg, t: bestT, distM: bestDist, arcM: bestArc }
}

function buildPolylineSubpath(
  route: [number, number][],
  fromLL: [number, number],
  toLL: [number, number]
): { path: [number, number][]; cumLen: number[]; totalLen: number } | null {
  if (route.length < 2) return null
  const p0 = projectOntoRoute(route, fromLL)
  const p1 = projectOntoRoute(route, toLL)
  if (!p0 || !p1 || p0.distM > 45 || p1.distM > 45 || p1.arcM <= p0.arcM) return null
  const path: [number, number][] = [fromLL]
  for (let k = p0.segIdx + 1; k <= p1.segIdx; k++) {
    const v = route[k]
    const prev = path[path.length - 1]
    if (haversineMeters(prev[0], prev[1], v[0], v[1]) > 0.2) {
      path.push(v)
    }
  }
  const last = path[path.length - 1]
  if (haversineMeters(last[0], last[1], toLL[0], toLL[1]) > 0.2) {
    path.push(toLL)
  }
  if (path.length < 2) return null
  const cumLen: number[] = [0]
  let totalLen = 0
  for (let i = 1; i < path.length; i++) {
    totalLen += haversineMeters(path[i - 1][0], path[i - 1][1], path[i][0], path[i][1])
    cumLen.push(totalLen)
  }
  return totalLen > 0.3 ? { path, cumLen, totalLen } : null
}

function samplePolylineAt(
  path: [number, number][],
  cumLen: number[],
  dist: number
): [number, number] {
  if (dist <= 0) return path[0]
  const lastIdx = path.length - 1
  if (dist >= cumLen[lastIdx]) return path[lastIdx]
  for (let i = 1; i <= lastIdx; i++) {
    if (dist <= cumLen[i]) {
      const segLen = cumLen[i] - cumLen[i - 1]
      const f = segLen > 1e-6 ? (dist - cumLen[i - 1]) / segLen : 0
      const a = path[i - 1]
      const b = path[i]
      return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]
    }
  }
  return path[lastIdx]
}

function stepRescueCar(now: number) {
  if (isMapAnimating()) {
    rescueCarRaf = 0
    return
  }
  if (!rescueCarMarker || !rescueCarTarget) {
    rescueCarRaf = 0
    return
  }
  const t = Math.min(1, (now - rescueCarTarget.start) / 920)
  // 沿路网折线弧长匀速插值，避免高倍速过弯时斜切穿楼
  if (rescueCarTarget.path && rescueCarTarget.cumLen && rescueCarTarget.totalLen) {
    const pos = samplePolylineAt(
      rescueCarTarget.path,
      rescueCarTarget.cumLen,
      rescueCarTarget.totalLen * t
    )
    rescueCarMarker.setLatLng(pos)
  } else {
    const lat = rescueCarTarget.from[0] + (rescueCarTarget.to[0] - rescueCarTarget.from[0]) * t
    const lon = rescueCarTarget.from[1] + (rescueCarTarget.to[1] - rescueCarTarget.from[1]) * t
    rescueCarMarker.setLatLng([lat, lon])
  }
  if (t < 1) {
    rescueCarRaf = requestAnimationFrame(stepRescueCar)
  } else {
    rescueCarTarget = null
    rescueCarRaf = 0
  }
}

function fitRescueBounds() {
  if (!map) return
  if (isMapAnimating()) {
    pendingFitRescue = true
    return
  }
  const r = activeRescue.value
  if (!r) return
  const bounds = L.latLngBounds([])
  for (const [lon, lat] of r.route_coords ?? []) bounds.extend([lat, lon])
  if (r.worker_lat != null && r.worker_lon != null) bounds.extend([r.worker_lat, r.worker_lon])
  if (r.destination_lat != null && r.destination_lon != null) {
    bounds.extend([r.destination_lat, r.destination_lon])
  }
  const elderLL = getElderAnchorLatLng()
  if (elderLL) bounds.extend(elderLL)
  if (bounds.isValid()) {
    map.fitBounds(bounds, { padding: [64, 64], maxZoom: 16, animate: false })
  }
}

function syncRescueRoute() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('rescue')
    return
  }
  groups.rescue.clearLayers()
  const r = activeRescue.value
  if (!r || !map) {
    clearRescuePins()
    lastRescueKey = ''
    lastRescueElderId = -1
    rescueCarTarget = null
    if (rescueCarRaf) {
      cancelAnimationFrame(rescueCarRaf)
      rescueCarRaf = 0
    }
    return
  }
  if (lastRescueElderId !== store.selectedElderId) {
    clearRescuePins()
    rescueCarTarget = null
    lastRescueElderId = store.selectedElderId
  }

  const elderLL = getElderAnchorLatLng()
  const workerLL: [number, number] | null =
    r.worker_lat != null && r.worker_lon != null ? [r.worker_lat, r.worker_lon] : null
  const destLL: [number, number] | null =
    r.destination_lat != null && r.destination_lon != null
      ? [r.destination_lat, r.destination_lon]
      : null

  let routeLatLngs: [number, number][] = (r.route_coords ?? []).map(([lon, lat]) => [lat, lon])
  if (routeLatLngs.length < 2) {
    if (r.phase === 'waiting_worker' && workerLL && elderLL) routeLatLngs = [workerLL, elderLL]
    else if (
      (r.phase === 'escorting_home' || r.phase === 'taxi_to_hospital') &&
      elderLL &&
      destLL
    ) {
      routeLatLngs = [elderLL, destLL]
    }
  }

  // 根据阶段绘制带方向箭头的救援路径
  if (routeLatLngs.length >= 2) {
    if (r.phase === 'waiting_worker') {
      const poly = L.polyline(routeLatLngs, {
        color: '#d97706',
        weight: 3.6,
        dashArray: '8 6',
        opacity: 0.92
      }).addTo(groups.rescue)
      L.polylineDecorator(poly, {
        patterns: [
          {
            offset: 18,
            repeat: 52,
            symbol: L.Symbol.arrowHead({
              pixelSize: 9,
              headAngle: 48,
              polygon: false,
              pathOptions: { color: '#b45309', weight: 2.3, opacity: 0.95 }
            })
          }
        ]
      }).addTo(groups.rescue)
    } else if (r.phase === 'escorting_home') {
      const poly = L.polyline(routeLatLngs, {
        color: '#2563A8',
        weight: 5,
        opacity: 0.92,
        lineCap: 'round',
        lineJoin: 'round'
      }).addTo(groups.rescue)
      L.polylineDecorator(poly, {
        patterns: [
          {
            offset: 20,
            repeat: 48,
            symbol: L.Symbol.arrowHead({
              pixelSize: 10,
              headAngle: 48,
              polygon: false,
              pathOptions: { color: '#002F6C', weight: 2.5, opacity: 0.98 }
            })
          }
        ]
      }).addTo(groups.rescue)
    } else if (r.phase === 'taxi_to_hospital') {
      const poly = L.polyline(routeLatLngs, {
        color: '#e11d48',
        weight: 5.5,
        opacity: 0.92,
        lineCap: 'round',
        lineJoin: 'round'
      }).addTo(groups.rescue)
      L.polylineDecorator(poly, {
        patterns: [
          {
            offset: 20,
            repeat: 52,
            symbol: L.Symbol.arrowHead({
              pixelSize: 11,
              headAngle: 48,
              polygon: false,
              pathOptions: { color: '#9f1239', weight: 2.6, opacity: 0.98 }
            })
          }
        ]
      }).addTo(groups.rescue)
    }
  }

  // 出租车移动图标（SOS 送医阶段，持久化复用；精简标签避免与顶部浮标/医院名重复）
  if (r.phase === 'taxi_to_hospital') {
    // 优先使用同帧下发的 workerLL / routeLatLngs[0]，避免 overview 滞后导致车标偏离红线起点
    const carPos = workerLL ?? (routeLatLngs.length >= 1 ? routeLatLngs[0] : elderLL)
    if (carPos) {
      const etaLabel = r.eta_seconds != null ? ` · 约 ${formatEta(r.eta_seconds)}` : ''
      const nextTooltip = `送医中${etaLabel}`
      if (!rescueCarMarker) {
        const taxiIcon = L.divIcon({
          className: '',
          iconSize: [38, 38],
          iconAnchor: [19, 19],
          html: `<div style="position:relative;width:38px;height:38px;display:flex;align-items:center;justify-content:center;">
            <span class="pg-beacon-ring" style="position:absolute;inset:-4px;border-radius:999px;background:#e11d48;"></span>
            <span style="position:relative;width:32px;height:32px;border-radius:10px;background:#f59e0b;color:#111827;border:2.5px solid #fff;box-shadow:0 4px 14px rgba(15,23,42,0.34);display:flex;align-items:center;justify-content:center;">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m21 8-2 2-1.5-3.7A2 2 0 0 0 15.646 5H8.4a2 2 0 0 0-1.903 1.257L5 10 3 8"/><path d="M7 14h.01"/><path d="M17 14h.01"/><rect width="18" height="8" x="3" y="10" rx="2"/><path d="M5 18v2"/><path d="M19 18v2"/></svg>
            </span>
          </div>`
        })
        rescueCarMarker = L.marker(carPos, { icon: taxiIcon, zIndexOffset: 980 })
          .bindTooltip(nextTooltip, {
            permanent: true,
            direction: 'top',
            offset: [0, -24],
            className: 'pg-map-label'
          })
          .addTo(groups.rescuePins)
        rescueCarTooltip = nextTooltip
        rescueCarTarget = { from: carPos, to: carPos, start: performance.now() }
      } else {
        if (rescueCarTooltip !== nextTooltip) {
          rescueCarMarker.setTooltipContent(nextTooltip)
          rescueCarTooltip = nextTooltip
        }
        const sameActiveTarget =
          Boolean(rescueCarRaf) &&
          Boolean(rescueCarTarget) &&
          !rescueSnapPending &&
          haversineMeters(
            rescueCarTarget!.to[0],
            rescueCarTarget!.to[1],
            carPos[0],
            carPos[1]
          ) < 0.5
        if (!sameActiveTarget) {
          const cur = rescueCarMarker.getLatLng()
          const fromLL: [number, number] = [cur.lat, cur.lng]
          const moved = haversineMeters(cur.lat, cur.lng, carPos[0], carPos[1])
          const activeSpeed = Math.max(1, store.simState?.speed ?? 1)
          const isPlaying =
            store.simState?.status === 'running' || store.simState?.status === 'playing'
          // 优先从上一帧完整剩余折线截取 [fromLL, carPos] 子路径，使车辆沿路口折线行进不切角穿楼
          const sub =
            !rescueSnapPending && lastTaxiRoute.length >= 2
              ? buildPolylineSubpath(lastTaxiRoute, fromLL, carPos)
              : null
          const moveDist = sub ? sub.totalLen : moved
          const maxSmoothCarM = isPlaying ? Math.max(120, activeSpeed * 15) : 120
          const snapCar = rescueSnapPending
          rescueSnapPending = false
          if (!snapCar && moveDist > 0.3 && moveDist < maxSmoothCarM) {
            rescueCarTarget = sub
              ? {
                  from: fromLL,
                  to: carPos,
                  path: sub.path,
                  cumLen: sub.cumLen,
                  totalLen: sub.totalLen,
                  start: performance.now()
                }
              : { from: fromLL, to: carPos, start: performance.now() }
            if (!rescueCarRaf) rescueCarRaf = requestAnimationFrame(stepRescueCar)
          } else if (snapCar || moveDist >= maxSmoothCarM) {
            if (rescueCarRaf) {
              cancelAnimationFrame(rescueCarRaf)
              rescueCarRaf = 0
            }
            rescueCarMarker.setLatLng(carPos)
            rescueCarTarget = { from: carPos, to: carPos, start: performance.now() }
          }
        }
      }
    }
    lastTaxiRoute = routeLatLngs.length >= 2 ? routeLatLngs : []
  } else if (rescueCarMarker) {
    groups.rescuePins.removeLayer(rescueCarMarker)
    rescueCarMarker = null
    rescueCarTooltip = ''
    rescueCarTarget = null
    lastTaxiRoute = []
    rescueSnapPending = false
    if (rescueCarRaf) {
      cancelAnimationFrame(rescueCarRaf)
      rescueCarRaf = 0
    }
  } else {
    lastTaxiRoute = []
  }

  // 终点标记（家 / 医院，持久化复用）
  const isHospital = r.destination_type === 'hospital'
  const isDone = r.phase === 'completed_home' || r.phase === 'arrived_hospital'
  const needDestPin =
    Boolean(destLL) && (!isHospital || isDone || currentZoom.value < HOSPITAL_MIN_ZOOM || !store.layers.hospitals)

  if (needDestPin && destLL) {
    const label = isDone
      ? isHospital
        ? `已抵达 · ${r.destination_name ?? '医院'}`
        : '已护送回家'
      : isHospital
        ? r.destination_name ?? '目标医院'
        : '回家终点'
    const nextDestKey = `${isHospital ? 'H' : 'M'}|${isDone ? '1' : '0'}|${label}|${destLL[0].toFixed(6)}|${destLL[1].toFixed(6)}`
    const popupHtml = `<div class="font-bold text-slate-900 text-[14px]">${escapeHtml(label)}</div>
      ${r.message ? `<div class="mt-0.5 text-[13px] text-slate-600">${escapeHtml(r.message)}</div>` : ''}
      ${r.completed_at ? `<div class="mt-0.5 text-[13px] text-slate-500">时间 ${formatTimeShort(r.completed_at)}</div>` : ''}`

    if (rescueDestMarker && rescueDestKey === nextDestKey) {
      rescueDestMarker.setPopupContent(popupHtml)
    } else {
      if (rescueDestMarker) {
        groups.rescuePins.removeLayer(rescueDestMarker)
        rescueDestMarker = null
      }
      const bg = isHospital ? '#be123c' : '#003F88'
      const destIcon = L.divIcon({
        className: '',
        iconSize: [36, 36],
        iconAnchor: [18, 18],
        html: `<div style="position:relative;width:36px;height:36px;display:flex;align-items:center;justify-content:center;">
          ${isDone ? '' : `<span class="pg-beacon-ring" style="position:absolute;inset:-4px;border-radius:999px;background:${bg};"></span>`}
          ${
            isHospital
              ? `<span style="position:relative;display:flex;align-items:center;justify-content:center;">${buildHospitalSvg({ size: 32, target: true, shadow: true })}</span>`
              : `<span style="position:relative;width:30px;height:30px;border-radius:9px;background:${bg};color:#fff;border:2px solid #fff;box-shadow:0 4px 12px rgba(15,23,42,0.3);display:flex;align-items:center;justify-content:center;"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg></span>`
          }
        </div>`
      })
      rescueDestMarker = L.marker(destLL, { icon: destIcon, zIndexOffset: 880 })
        .bindTooltip(escapeHtml(label), {
          permanent: true,
          direction: 'top',
          offset: [0, -24],
          className: 'pg-map-label'
        })
        .bindPopup(popupHtml)
        .addTo(groups.rescuePins)
      rescueDestKey = nextDestKey
    }
  } else if (rescueDestMarker) {
    groups.rescuePins.removeLayer(rescueDestMarker)
    rescueDestMarker = null
    rescueDestKey = ''
  }

  // 进入新救援阶段时自动平滑框选一次
  const phaseKey = `${r.phase}|${r.destination_name ?? ''}|${store.selectedElderId}`
  if (phaseKey !== lastRescueKey) {
    lastRescueKey = phaseKey
    if (r.phase === 'escorting_home' || r.phase === 'taxi_to_hospital') {
      fitRescueBounds()
    }
  }
}

function syncCircularFence() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('circularFence')
    return
  }
  groups.circularFence.clearLayers()
  if (!store.layers.circularFence) return
  const fence = store.overview?.circular_fence
  const center = parseFenceCenter(fence ?? null)
  if (!center || !fence?.radius_m) return
  L.circle(center, {
    radius: fence.radius_m,
    color: '#64748B',
    weight: 1.5,
    dashArray: '7 6',
    fillColor: '#94A3B8',
    fillOpacity: 0.05,
    interactive: true
  })
    .bindTooltip(`圆形围栏 · R ${formatMeters(fence.radius_m)} (${formatAreaWan(fence.area_m2)})`, {
      sticky: true
    })
    .addTo(groups.circularFence)
}

function syncCorridors() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('corridors')
    return
  }
  groups.corridor.clearLayers()
  if (!store.layers.corridor) return
  const fc = store.overview?.habit_corridors
  if (!fc?.features?.length) return
  L.geoJSON(fc as unknown as GeoJSON.GeoJsonObject, {
    style: (f) => ({
      color: '#003F88',
      weight: store.highlightedCorridor === f?.properties.corridor_id ? 3 : 1.6,
      fillColor: '#003F88',
      fillOpacity: store.highlightedCorridor === f?.properties.corridor_id ? 0.24 : 0.1
    }),
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      const html = `
        <div class="font-bold text-[#003F88] text-[14px]">${escapeHtml(String(p.route_name ?? '习惯走廊'))}</div>
        <div class="mt-1 text-[13px] text-slate-600">${escapeHtml(String(p.start_time ?? ''))} - ${escapeHtml(String(p.end_time ?? ''))}</div>
        <div class="text-[13px] text-slate-600">${formatAreaWan(Number(p.area_m2))}</div>
      `
      layer.bindPopup(html)
    }
  }).addTo(groups.corridor)
}

function syncDangerZones() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('dangerZones')
    return
  }
  groups.dangerZones.clearLayers()
  if (!store.layers.dangerZones) return
  const fc = store.mapLayers?.danger_zones
  if (!fc?.features?.length) return
  L.geoJSON(fc as unknown as GeoJSON.GeoJsonObject, {
    style: (feat) => {
      const forbidden = Boolean(feat?.properties?.is_forbidden)
      return {
        color: forbidden ? '#DC2626' : '#EA580C',
        weight: 2,
        dashArray: forbidden ? undefined : '5 4',
        fillColor: forbidden ? '#EF4444' : '#F97316',
        fillOpacity: forbidden ? 0.2 : 0.12
      }
    },
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      const title = String(p.name ?? (p.is_forbidden ? '禁入区' : '警示区'))
      layer.bindTooltip(escapeHtml(title), {
        permanent: false,
        direction: 'top',
        className: 'pg-map-label',
        offset: [0, -6]
      })
      layer.bindPopup(`
        <div class="font-bold text-red-700 text-[14px]">${escapeHtml(title)}</div>
        <div class="mt-0.5 text-[13px] text-slate-600">${p.is_forbidden ? '禁入区 · 进入即 L3' : '警示区 · 靠近提醒'}</div>
      `)
    }
  }).addTo(groups.dangerZones)
}

function syncWalkways() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('walkways')
    return
  }
  groups.walkways.clearLayers()
  if (!store.layers.walkways) return
  const fc = store.mapLayers?.walkways
  if (!fc?.features?.length) return
  L.geoJSON(fc as unknown as GeoJSON.GeoJsonObject, {
    style: () => ({
      color: '#0284C7',
      weight: 2,
      opacity: 0.45,
      lineCap: 'round'
    }),
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      layer.bindPopup(`<div class="font-bold text-sky-900">${escapeHtml(String(p.name ?? '参考步道'))}</div>`)
    }
  }).addTo(groups.walkways)
}

function syncFamiliarPlaces() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('familiarPlaces')
    return
  }
  groups.familiarPlaces.clearLayers()
  if (!store.layers.familiarPlaces) return
  const fc = store.overview?.familiar_places
  if (!fc?.features?.length) return
  for (const f of fc.features) {
    const ll = pointToLatLng(f.geometry)
    if (!ll) continue
    const p = f.properties
    L.circle(ll, {
      radius: p.radius_m || 25,
      color: '#2563A8',
      weight: 1.5,
      dashArray: '4 4',
      fillColor: '#4F81BD',
      fillOpacity: 0.1
    }).addTo(groups.familiarPlaces)

    const shortChar = p.place_type === 'home' ? '家' : p.name.slice(0, 1) || '点'
    const icon = L.divIcon({
      className: '',
      html: `<div style="width:26px;height:26px;border-radius:999px;background:#2563A8;color:#fff;font-size:13px;font-weight:700;display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 3px 10px rgba(37,99,168,0.3);">${escapeHtml(shortChar)}</div>`,
      iconSize: [26, 26],
      iconAnchor: [13, 13]
    })

    L.marker(ll, { icon })
      .bindTooltip(`${escapeHtml(p.name)} (${p.radius_m}m)`, {
        direction: 'bottom',
        offset: [0, 12],
        className: 'pg-map-label'
      })
      .bindPopup(
        `<div class="font-bold text-[#003F88] text-[14px]">${escapeHtml(p.name)}</div>
         <div class="mt-0.5 text-[13px] text-slate-600">${escapeHtml(formatPlaceType(p.place_type))} · ${p.radius_m}m</div>`
      )
      .addTo(groups.familiarPlaces)
  }
}

function syncTracks() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('tracks')
    return
  }
  groups.tracks.clearLayers()
  if (store.sampleLine && store.overview?.permissions?.can_view_location) {
    const previewCoords: [number, number][] = store.sampleLine.coordinates.map(([lon, lat]) => [lat, lon])
    const previewPoly = L.polyline(previewCoords, { color: '#7c3aed', weight: 4.5, dashArray: '8 5' })
      .bindTooltip('历史样本预览')
      .addTo(groups.tracks)
    if (prefs.trackArrows && previewCoords.length >= 2) {
      L.polylineDecorator(previewPoly, {
        patterns: [
          {
            offset: 24,
            repeat: 64,
            symbol: L.Symbol.arrowHead({
              pixelSize: 9,
              polygon: false,
              pathOptions: { color: '#7c3aed', weight: 2, opacity: 0.9 }
            })
          }
        ]
      }).addTo(groups.tracks)
    }
  }
  if (!store.layers.tracks || !store.tracks) return

  if (store.tracks.line?.geometry?.coordinates?.length) {
    const latlngs: [number, number][] = store.tracks.line.geometry.coordinates.map(([lon, lat]) => [lat, lon])
    const mainPoly = L.polyline(latlngs, {
      color: '#003F88',
      weight: 3.4,
      opacity: 0.88,
      lineCap: 'round',
      lineJoin: 'round'
    }).addTo(groups.tracks)

    if (prefs.trackArrows && latlngs.length >= 2) {
      L.polylineDecorator(mainPoly, {
        patterns: [
          {
            offset: 20,
            repeat: 56,
            symbol: L.Symbol.arrowHead({
              pixelSize: 9,
              headAngle: 46,
              polygon: false,
              pathOptions: {
                color: '#003F88',
                weight: 2.2,
                opacity: 0.92
              }
            })
          }
        ]
      }).addTo(groups.tracks)
    }
  }

  const pts = store.tracks.points?.features ?? []
  const deviatedLatLngs: [number, number][] = []
  for (const pt of pts) {
    const ll = pointToLatLng(pt.geometry)
    if (!ll) continue
    const p = pt.properties
    const q = p.quality_flag ?? 'valid'
    const qMeta = QUALITY_META[q] ?? QUALITY_META.valid

    if (q === 'valid' && p.in_corridor === false) {
      deviatedLatLngs.push(ll)
    }

    if (q === 'drift') {
      const icon = L.divIcon({
        className: '',
        html: `<div style="width:11px;height:11px;background:#7C3AED;border:2px solid #fff;transform:rotate(45deg);box-shadow:0 2px 6px rgba(124,58,237,0.35);"></div>`,
        iconSize: [11, 11],
        iconAnchor: [5.5, 5.5]
      })
      L.marker(ll, { icon })
        .bindPopup(
          `<div class="font-bold text-violet-800 text-[14px]">漂移点 · ${formatTimeShort(p.recorded_at)}</div>
           <div class="mt-0.5 text-[13px] text-slate-600">速度 ${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s · 已过滤</div>`
        )
        .addTo(groups.tracks)
    } else if (q === 'pending') {
      L.circleMarker(ll, {
        radius: 5,
        color: '#D97706',
        weight: 2,
        dashArray: '3 2',
        fillColor: '#FEF3C7',
        fillOpacity: 0.95
      })
        .bindPopup(
          `<div class="font-bold text-amber-800 text-[14px]">待核点 · ${formatTimeShort(p.recorded_at)}</div>
           <div class="mt-0.5 text-[13px] text-slate-600">速度 ${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s</div>`
        )
        .addTo(groups.tracks)
    } else {
      L.circleMarker(ll, {
        radius: p.in_corridor === false ? 3.8 : 2.8,
        color: p.in_corridor === false ? '#EA580C' : qMeta.color,
        weight: 1.4,
        fillColor: p.in_corridor === false ? '#FDBA74' : '#E2EEFD',
        fillOpacity: 0.96
      })
        .bindPopup(
          `<div class="font-bold text-[#003F88] text-[14px]">${formatTimeShort(p.recorded_at)}</div>
           <div class="mt-0.5 text-[13px] text-slate-600">距走廊 ${formatMeters(p.distance_to_corridor_m)} · 距风险 ${formatMeters(p.distance_to_danger_m)}</div>
           <div class="text-[13px] text-slate-600">对照圆 ${p.in_circular_fence == null ? '--' : p.in_circular_fence ? '内' : '外'} · ${p.speed_mps == null ? '--' : p.speed_mps.toFixed(1) + ' m/s'}</div>`
        )
        .addTo(groups.tracks)
    }
  }

  if (prefs.trackArrows && deviatedLatLngs.length >= 2) {
    const devLine = L.polyline(deviatedLatLngs, {
      color: '#EA580C',
      weight: 3.4,
      opacity: 0.9,
      lineCap: 'round'
    }).addTo(groups.tracks)

    L.polylineDecorator(devLine, {
      patterns: [
        {
          offset: 18,
          repeat: 44,
          symbol: L.Symbol.arrowHead({
            pixelSize: 9,
            headAngle: 48,
            polygon: false,
            pathOptions: {
              color: '#C2410C',
              weight: 2.2,
              opacity: 0.95
            }
          })
        }
      ]
    }).addTo(groups.tracks)
  }
}

function syncWorkers() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('workers')
    return
  }
  groups.workers.clearLayers()
  if (!store.layers.workers) return
  const fc = store.mapLayers?.workers
  if (!fc?.features?.length) return
  for (const f of fc.features) {
    const ll = pointToLatLng(f.geometry)
    if (!ll) continue
    const p = f.properties
    const isMe = p.user_id === store.currentUserId
    const bg = isMe ? '#2B5B9E' : p.on_duty ? '#475569' : '#94a3b8'
    const icon = L.divIcon({
      className: '',
      iconSize: [32, 32],
      iconAnchor: [16, 16],
      html: `<svg width="32" height="32"><circle cx="16" cy="16" r="10" stroke="white" stroke-width="2" fill="${bg}"/><circle cx="16" cy="12.5" r="2.6" fill="white"/><path d="M11 21a5 5 0 0 1 10 0" fill="white"/></svg>`
    })
    L.marker(ll, { icon })
      .bindTooltip(escapeHtml(p.name))
      .bindPopup(
        `<div class="font-bold text-slate-900 text-[14px]">${escapeHtml(p.name)}</div>
         <div class="mt-0.5 text-[13px] text-slate-600">${escapeHtml(p.community ?? '社区未知')} · ${p.on_duty ? '在岗' : '离岗'}</div>`
      )
      .addTo(groups.workers)
  }
}

function syncGuidance() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('guidance')
    return
  }
  groups.guidance.clearLayers()
  if (!store.layers.guidance) return
  const task = store.acceptedTaskWithGuidance
  if (!task?.guidance) return
  const elderLL = pointToLatLng(task.elder_latest?.geom)
  if (!elderLL) return

  const workerFeat = store.mapLayers?.workers?.features?.find(
    (f) => f.properties.user_id === task.assignee_id
  )
  const workerLL = workerFeat ? pointToLatLng(workerFeat.geometry) : null
  if (task.guidance.walk_path) {
    const pathLayer = L.geoJSON(task.guidance.walk_path, {
      style: { color: '#2563A8', weight: 5, opacity: 0.9 }
    })
      .bindTooltip(`道路参考段 ${formatMeters(task.guidance.walk_path_m)}`)
      .addTo(groups.guidance)
    pathLayer.eachLayer((l) => {
      if (l instanceof L.Polyline) {
        L.polylineDecorator(l, {
          patterns: [
            {
              offset: 20,
              repeat: 52,
              symbol: L.Symbol.arrowHead({
                pixelSize: 9,
                polygon: false,
                pathOptions: { color: '#002F6C', weight: 2.2 }
              })
            }
          ]
        }).addTo(groups.guidance)
      }
    })
  }
  if (workerLL) {
    L.polyline([workerLL, elderLL], {
      color: '#EA580C',
      weight: 2.8,
      dashArray: '6 5'
    })
      .bindTooltip(
        `${formatMeters(task.guidance.distance_m)} · ${escapeHtml(String(task.guidance.direction_zh ?? ''))}`,
        { sticky: true }
      )
      .addTo(groups.guidance)
  }

  const closestLL = pointToLatLng(task.guidance.nearest_walkway_point)
  if (closestLL) {
    L.polyline([elderLL, closestLL], {
      color: '#0A66C2',
      weight: 2.8,
      dashArray: '4 4'
    }).addTo(groups.guidance)

    L.circleMarker(closestLL, {
      radius: 6,
      color: '#003F88',
      weight: 2.5,
      fillColor: '#E2EEFD',
      fillOpacity: 1
    })
      .bindTooltip(
        `${escapeHtml(task.guidance.nearest_walkway_name ?? '最近步道')} (${formatMeters(task.guidance.distance_to_walkway_m)})`,
        { direction: 'top', className: 'pg-map-label', offset: [0, -6] }
      )
      .addTo(groups.guidance)
  }
}

function syncElderMarker() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('elder')
    return
  }
  if (!store.canSeeElderLocation) {
    clearElderMarker()
    return
  }
  const latest = store.effectiveLatestState
  const ll = pointToLatLng(latest?.geom)
  if (!ll) {
    clearElderMarker()
    return
  }
  // 若正在打车送医中，出租车图标已取代老人单点
  if (activeRescue.value?.phase === 'taxi_to_hospital') {
    clearElderMarker()
    return
  }

  const lvl = store.activeAlert?.level ?? null
  const color = lvl ? ALERT_LEVEL_META[lvl].accentHex : '#003F88'
  const timeText = formatTimeShort(latest?.last_valid_at ?? latest?.last_reported_at)
  const name = escapeHtml(store.overview?.elder?.name ?? '受护老人')
  const offlineLabel = latest?.offline ? ' · 离线' : ''
  const escortLabel =
    activeRescue.value?.phase === 'escorting_home'
      ? ` · ${escapeHtml(activeRescue.value.worker_name ?? '网格员')}护送中`
      : ''
  const tooltipText = escortLabel ? `${name}${escortLabel}` : `${name} · ${timeText}${offlineLabel}`
  const popupHtml = `<div class="font-bold text-[#003F88] text-[14px]">${name}</div>
     <div class="mt-0.5 text-[13px] text-slate-600">${timeText} · ${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}</div>
     ${latest?.battery != null ? `<div class="text-[13px] text-slate-600">手表电量 ${latest.battery}%</div>` : ''}`

  if (elderMarker) {
    elderMarker.setLatLng(ll)
    if (elderMarkerColor !== color) {
      elderMarker.setIcon(
        L.divIcon({
          className: '',
          html: `
            <div style="position:relative;width:32px;height:32px;display:flex;align-items:center;justify-content:center;">
              <span class="pg-beacon-ring" style="position:absolute;inset:0;border-radius:999px;background:${color};"></span>
              <span style="position:relative;width:18px;height:18px;border-radius:999px;background:${color};border:3px solid #fff;box-shadow:0 3px 12px rgba(0,47,104,0.38);"></span>
            </div>
          `,
          iconSize: [32, 32],
          iconAnchor: [16, 16]
        })
      )
      elderMarkerColor = color
    }
    if (elderMarkerTooltip !== tooltipText) {
      elderMarker.setTooltipContent(tooltipText)
      elderMarkerTooltip = tooltipText
    }
    elderMarker.setPopupContent(popupHtml)
    return
  }

  const icon = L.divIcon({
    className: '',
    html: `
      <div style="position:relative;width:32px;height:32px;display:flex;align-items:center;justify-content:center;">
        <span class="pg-beacon-ring" style="position:absolute;inset:0;border-radius:999px;background:${color};"></span>
        <span style="position:relative;width:18px;height:18px;border-radius:999px;background:${color};border:3px solid #fff;box-shadow:0 3px 12px rgba(0,47,104,0.38);"></span>
      </div>
    `,
    iconSize: [32, 32],
    iconAnchor: [16, 16]
  })

  elderMarker = L.marker(ll, { icon, zIndexOffset: 900 })
    .bindTooltip(tooltipText, {
      permanent: true,
      direction: 'right',
      offset: [15, 0],
      className: 'pg-map-label'
    })
    .bindPopup(popupHtml)
    .addTo(groups.elder)
  elderMarkerColor = color
  elderMarkerTooltip = tooltipText
}

function syncPickedMarker() {
  groups.picked.clearLayers()
  if (!store.pickedCoord) return
  L.circleMarker([store.pickedCoord.lat, store.pickedCoord.lon], {
    radius: 7,
    color: '#003F88',
    weight: 2.5,
    fillColor: '#DCE8F8',
    fillOpacity: 0.94
  })
    .bindTooltip('已选点', { permanent: true, direction: 'top', className: 'pg-map-label' })
    .addTo(groups.picked)
}

const liveMarkers = new Map<number, L.CircleMarker>()
function syncOthers() {
  if (isMapAnimating()) {
    dirtyAfterZoom.add('others')
    return
  }
  const rows = store.showAll ? store.walkers : []
  for (const [id, marker] of liveMarkers) {
    if (!rows.some((w) => w.elder_id === id && w.point)) {
      groups.others.removeLayer(marker)
      liveMarkers.delete(id)
    }
  }
  for (const w of rows) {
    const ll = pointToLatLng(w.point)
    if (!ll) continue
    const id = w.elder_id
    const name = store.users.find((u) => u.role === 'elder' && u.elder_id === id)?.name ?? '老人'
    const label = escapeHtml(name) + (w.level ? ' · L' + w.level : '')
    const fillColor = w.offline ? '#64748b' : w.level ? '#dc2626' : '#0369a1'
    const marker = liveMarkers.get(id)
    if (marker) {
      marker.setLatLng(ll).setStyle({ fillColor }).setTooltipContent(label)
      continue
    }
    liveMarkers.set(
      id,
      L.circleMarker(ll, { radius: 8, weight: 3, color: '#fff', fillOpacity: 1, fillColor })
        .bindTooltip(label, { permanent: true, direction: 'top', offset: [0, -9], className: 'pg-map-label' })
        .on('click', () => void store.focusPerson(id))
        .addTo(groups.others)
    )
  }
}

function fitPeople() {
  if (!map) return
  const bounds = L.latLngBounds([])
  for (const w of store.walkers) {
    const ll = pointToLatLng(w.point)
    if (ll) bounds.extend(ll)
  }
  if (bounds.isValid()) {
    map.stop()
    map.fitBounds(bounds, {
      paddingTopLeft: [56, 56],
      paddingBottomRight: [68, 56],
      maxZoom: 15,
      animate: false
    })
  } else map.setView([30.255, 120.16], 12)
}

function resetRescueAnimationState() {
  clearRescuePins()
  rescueCarTarget = null
  lastRescueKey = ''
  pendingFitRescue = false
  if (rescueCarRaf) {
    cancelAnimationFrame(rescueCarRaf)
    rescueCarRaf = 0
  }
}

function flushDirtyAfterZoom() {
  if (!map || isMapAnimating()) return
  if (pendingResize) {
    pendingResize = false
    map.invalidateSize({ animate: false, pan: false })
  }
  if (dirtyAfterZoom.size) {
    const keys = Array.from(dirtyAfterZoom)
    dirtyAfterZoom.clear()
    for (const k of keys) {
      switch (k) {
        case 'hospitals':
          syncHospitals()
          break
        case 'nearbyWorkers':
          syncNearbyWorkers()
          break
        case 'nearbyRadius':
          syncNearbyRadius()
          break
        case 'rescue':
          syncRescueRoute()
          break
        case 'elder':
          syncElderMarker()
          break
        case 'others':
          syncOthers()
          break
        case 'tracks':
          syncTracks()
          break
        case 'corridors':
          syncCorridors()
          break
        case 'circularFence':
          syncCircularFence()
          break
        case 'dangerZones':
          syncDangerZones()
          break
        case 'walkways':
          syncWalkways()
          break
        case 'familiarPlaces':
          syncFamiliarPlaces()
          break
        case 'workers':
          syncWorkers()
          break
        case 'guidance':
          syncGuidance()
          break
      }
    }
  }
  if (pendingFitRescue) {
    pendingFitRescue = false
    fitRescueBounds()
  }
  // 将缩放前中断的网格员/出租车插值直接对齐至最新目标坐标，避免滞后或错位
  if (workerAnimTargets.size) {
    for (const [id, anim] of workerAnimTargets) {
      nearbyWorkerMarkers.get(id)?.setLatLng(anim.to)
    }
    workerAnimTargets.clear()
  }
  if (rescueCarMarker && rescueCarTarget) {
    rescueCarMarker.setLatLng(rescueCarTarget.to)
    rescueCarTarget = { from: rescueCarTarget.to, to: rescueCarTarget.to, start: performance.now() }
  }
}

function syncAllLayers() {
  if (store.showAll) {
    resetRescueAnimationState()
    clearElderMarker()
    for (const [key, group] of Object.entries(groups)) {
      if (key === 'others' || key === 'nearbyRadius' || key === 'nearbyWorkers' || key === 'hospitals') {
        continue
      }
      group.clearLayers()
    }
    syncOthers()
    syncNearbyRadius()
    syncNearbyWorkers()
    syncHospitals()
    return
  }
  syncOthers()
  syncNearbyRadius()
  syncCircularFence()
  syncCorridors()
  syncDangerZones()
  syncWalkways()
  syncFamiliarPlaces()
  syncTracks()
  syncHospitals()
  syncWorkers()
  syncNearbyWorkers()
  syncGuidance()
  syncRescueRoute()
  syncElderMarker()
  syncPickedMarker()
}

function fitCorridorView() {
  if (!map || store.showAll) return
  const bounds = L.latLngBounds([])
  const corridor = store.overview?.habit_corridors
  if (corridor?.features?.length) {
    bounds.extend(L.geoJSON(corridor as unknown as GeoJSON.GeoJsonObject).getBounds())
  }
  const places = store.overview?.familiar_places
  if (places?.features?.length) {
    bounds.extend(L.geoJSON(places as unknown as GeoJSON.GeoJsonObject).getBounds())
  }
  const latest = pointToLatLng(store.effectiveLatestState?.geom)
  if (latest) bounds.extend(latest)
  const me = store.mapLayers?.workers?.features?.find((w) => w.properties.user_id === store.currentUserId)
  if (me) bounds.extend([me.geometry.coordinates[1], me.geometry.coordinates[0]])
  const route = store.acceptedTaskWithGuidance?.guidance?.walk_path
  if (route) bounds.extend(L.geoJSON(route).getBounds())
  if (bounds.isValid()) {
    map.fitBounds(bounds, {
      paddingTopLeft: [56, 68],
      paddingBottomRight: [72, 60],
      maxZoom: 16,
      animate: false
    })
  } else {
    const worker = pointToLatLng(store.mapLayers?.workers?.features?.[0]?.geometry)
    if (worker) map.setView(worker, 15)
  }
}

function focusOnElder() {
  if (!map || !store.canSeeElderLocation) return
  const ll = pointToLatLng(store.effectiveLatestState?.geom)
  if (!ll) return
  map.flyTo(ll, Math.max(map.getZoom(), 16), { duration: 0.65 })
}

function zoomIn() {
  if (!map || !canZoomIn.value) return
  map.zoomIn()
}

function zoomOut() {
  if (!map || !canZoomOut.value) return
  map.zoomOut()
}

const hasViewControls = computed(
  () => store.canSeeElderLocation || (!store.showAll && Boolean(store.overview || store.currentRole === 'worker'))
)

onMounted(() => {
  if (!mapEl.value) return
  map = L.map(mapEl.value, {
    center: DEFAULT_CENTER,
    zoom: DEFAULT_ZOOM,
    minZoom: minZoom.value,
    maxZoom: maxZoom.value,
    zoomControl: false
  })
  currentZoom.value = map.getZoom()
  map.on('zoomstart', () => {
    isZooming = true
    if (zoomEndRaf) {
      cancelAnimationFrame(zoomEndRaf)
      zoomEndRaf = 0
    }
    stopDynamicRafs()
    viewTileLoads = 0
    viewTileErrors = 0
  })
  map.on('movestart', () => {
    viewTileLoads = 0
    viewTileErrors = 0
  })
  map.on('zoomend', () => {
    if (!map) return
    currentZoom.value = map.getZoom()
    if (zoomEndRaf) cancelAnimationFrame(zoomEndRaf)
    // 等待一帧确保 Leaflet 移除 .leaflet-zoom-anim 后再补同步，杜绝标签飞入与 transform 冲突
    zoomEndRaf = requestAnimationFrame(() => {
      zoomEndRaf = 0
      isZooming = false
      if (!map) return
      currentZoom.value = map.getZoom()
      if (currentZoom.value < HOSPITAL_MIN_ZOOM) {
        clearHospitalMarkers()
      }
      flushDirtyAfterZoom()
      refreshViewportHospitals()
    })
  })
  map.on('moveend', () => {
    if (!map || isMapAnimating()) return
    currentZoom.value = map.getZoom()
    if (currentZoom.value < HOSPITAL_MIN_ZOOM) {
      clearHospitalMarkers()
    }
    refreshViewportHospitals()
  })
  attachBasemap(store.basemap)
  disposeReferences = attachReferences(map, store, () => localAvailable.value && waitingForTiles.value)

  Object.values(groups).forEach((g) => g.addTo(map!))

  map.on('click', (e: L.LeafletMouseEvent) => {
    if (store.pickPlaceMode) {
      store.pickedCoord = { lon: e.latlng.lng, lat: e.latlng.lat }
      if (store.currentRole !== 'admin') {
        store.pickPlaceMode = false
        store.notify('已选取地图坐标', 'success')
      }
      return
    }
    if (store.activeMapPopover) {
      store.closeMapPopover()
    }
  })

  syncAllLayers()
  refreshViewportHospitals()
  if (store.showAll) {
    syncOthers()
    fitPeople()
  } else if (store.overview || store.currentRole === 'worker') {
    fitCorridorView()
  }
})

watch(
  () => store.walkers,
  (rows, prev) => {
    syncOthers()
    if (store.showAll && rows.filter((w) => w.point).length !== prev.filter((w) => w.point).length) {
      fitPeople()
    }
  }
)
watch(
  () => store.showAll,
  (value) => {
    syncAllLayers()
    if (value) fitPeople()
    else fitCorridorView()
  }
)
watch(
  () => store.hospitals,
  () => syncHospitals()
)
watch(
  () => store.layers.hospitals,
  (show) => {
    if (!show || currentZoom.value < HOSPITAL_MIN_ZOOM) {
      clearHospitalMarkers()
      return
    }
    refreshViewportHospitals()
    syncHospitals()
  }
)
watch(
  () => store.simState?.sim_time,
  (next) => {
    const ms = next ? new Date(next).getTime() : NaN
    if (!Number.isFinite(ms)) {
      lastSimTimeMs = null
      return
    }
    if (lastSimTimeMs !== null) {
      const activeSpeed = Math.max(1, store.simState?.speed ?? 1)
      const isPlaying =
        store.simState?.status === 'running' || store.simState?.status === 'playing'
      const deltaMs = ms - lastSimTimeMs
      const maxPlaybackDeltaMs = Math.max(15_000, activeSpeed * 2_500)
      if (!isPlaying || deltaMs < 0 || deltaMs > maxPlaybackDeltaMs) {
        workerSnapPending = true
        rescueSnapPending = true
      }
    }
    lastSimTimeMs = ms
  }
)
watch(
  () => [store.nearbyWorkers, store.nearbyRadiusM, store.nearbyElderAnchor] as const,
  () => {
    syncNearbyRadius()
    syncNearbyWorkers()
  }
)
watch(
  () => store.rescue,
  () => {
    syncRescueRoute()
    syncElderMarker()
    syncNearbyWorkers()
    syncHospitals()
  },
  { deep: true }
)
watch(
  () => store.highlightedCorridor,
  (id) => {
    syncCorridors()
    const feature = store.overview?.habit_corridors?.features?.find((f) => f.properties.corridor_id === id)
    if (feature?.geometry && map) {
      const bounds = L.geoJSON(feature.geometry as GeoJSON.Geometry).getBounds()
      if (bounds.isValid()) map.fitBounds(bounds, { padding: [48, 48], maxZoom: 17 })
    }
  }
)
watch(
  () => [store.drawing, store.drawPolygon] as const,
  ([points, polygon]) => {
    groups.drawing.clearLayers()
    const vertices: L.LatLngTuple[] = points.map(([lon, lat]) => [lat, lon])
    const style = { color: '#003F88', dashArray: '6 5', interactive: false }
    if (polygon && vertices.length >= 3) L.polygon(vertices, style).addTo(groups.drawing)
    else if (vertices.length > 1) L.polyline(vertices, style).addTo(groups.drawing)
    for (const point of vertices) {
      L.circleMarker(point, {
        radius: 4,
        color: '#003F88',
        weight: 2,
        fillColor: '#fff',
        fillOpacity: 1,
        interactive: false
      }).addTo(groups.drawing)
    }
  },
  { deep: true }
)
watch(
  () => store.referenceView,
  (view) => {
    if (!view || !map) return
    if (view.point) map.setView(view.point, 15)
    else {
      map.fitBounds(
        [
          [30.077, 119.993],
          [30.403, 120.292]
        ],
        { padding: [24, 24] }
      )
    }
  }
)
watch(
  () => store.mapLayers,
  (next, prev) => {
    if (next && !prev && store.currentRole === 'worker') fitCorridorView()
    if (store.showAll) return
    syncDangerZones()
    syncWalkways()
    syncWorkers()
    syncGuidance()
  }
)
watch(
  () => [store.basemap, localAvailable.value] as const,
  ([id]) => attachBasemap(id)
)
watch(
  () => prefs.trackArrows,
  () => {
    if (!store.showAll) syncTracks()
  }
)
watch(
  () => store.fitCoreSeq,
  () => fitCorridorView()
)
watch(
  () => store.focusElderSeq,
  () => focusOnElder()
)
watch(
  () => store.layers,
  () => syncAllLayers(),
  { deep: true }
)
watch(
  () => [store.tracks, store.sampleLine, store.overview?.permissions.can_view_location],
  () => {
    if (!store.showAll) syncTracks()
  }
)
watch(
  () => store.overview,
  () => {
    if (store.showAll) return
    syncCircularFence()
    syncCorridors()
    syncFamiliarPlaces()
    syncNearbyRadius()
  }
)
watch(
  () => [store.overview, store.tasks, store.activeAlert, store.currentUserId],
  () => {
    if (store.showAll) return
    syncGuidance()
    syncElderMarker()
    syncNearbyRadius()
  }
)
watch(
  () => store.pickedCoord,
  () => {
    if (!store.showAll) syncPickedMarker()
  }
)
watch(
  () => store.acceptedTaskWithGuidance?.task_id,
  (id) => {
    if (id && store.currentRole === 'worker') fitCorridorView()
  }
)
watch(
  () => store.overview?.habit_corridors,
  (next, prev) => {
    if (!store.showAll && next?.features?.length && !prev?.features?.length) {
      fitCorridorView()
    }
  }
)
watch(
  () => store.pickPlaceMode,
  (active) => {
    if (active) map?.closePopup()
    if (mapEl.value) {
      mapEl.value.classList.toggle('picking', active)
      mapEl.value.style.cursor = active ? 'crosshair' : ''
    }
  }
)

onUnmounted(() => {
  if (resizeRaf) {
    cancelAnimationFrame(resizeRaf)
    resizeRaf = 0
  }
  if (zoomEndRaf) {
    cancelAnimationFrame(zoomEndRaf)
    zoomEndRaf = 0
  }
  stopDynamicRafs()
  resetRescueAnimationState()
  clearElderMarker()
  lastSimTimeMs = null
  workerSnapPending = false
  dirtyAfterZoom.clear()
  pendingResize = false
  lastRescueElderId = -1
  baseTileLayer = null
  disposeReferences?.()
  if (map) {
    Object.values(groups).forEach((g) => g.clearLayers())
    nearbyWorkerMarkers.clear()
    hospitalMarkers.clear()
    workerAnimTargets.clear()
    liveMarkers.clear()
    map.remove()
    map = null
  }
})
</script>

<template>
  <div
    class="relative h-full w-full overflow-hidden bg-[#edf2f6]"
    :class="
      store.basemap === 'local_light'
        ? localAvailable
          ? 'pg-basemap-local'
          : 'pg-basemap-light'
        : ''
    "
  >
    <!-- 离线网格占位 -->
    <div
      v-if="tileErrorCount >= 4 && waitingForTiles && !(props.demo && store.dataMode === 'postgres')"
      class="pointer-events-none absolute inset-0 z-0 opacity-65"
      style="
        background-image:
          linear-gradient(to right, rgba(0, 63, 136, 0.08) 1px, transparent 1px),
          linear-gradient(to bottom, rgba(0, 63, 136, 0.08) 1px, transparent 1px);
        background-size: 36px 36px;
      "
      aria-hidden="true"
    />

    <!-- Full-bleed Leaflet Canvas (勿绑定动态 :class，避免 Vue 覆盖 Leaflet 注入的 leaflet-container 类) -->
    <div ref="mapEl" class="h-full w-full" aria-label="杭州空间守护地图" />

    <!-- 实时救援状态浮标 -->
    <Transition
      enter-active-class="transition duration-200 ease-apple"
      enter-from-class="opacity-0 -translate-y-2 scale-95"
      enter-to-class="opacity-100 translate-y-0 scale-100"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="opacity-100 translate-y-0 scale-100"
      leave-to-class="opacity-0 -translate-y-2 scale-95"
    >
      <button
        v-if="rescueBannerMeta && !store.showAll"
        type="button"
        class="apple-press absolute left-1/2 top-4 z-[430] flex max-w-[min(92vw,360px)] -translate-x-1/2 items-center gap-2.5 rounded-xl border bg-white px-3.5 py-2 text-left shadow-[0_6px_20px_rgba(15,23,42,0.1)]"
        :class="
          rescueBannerMeta.tone === 'rose'
            ? 'border-rose-200 text-rose-950'
            : rescueBannerMeta.tone === 'zju'
              ? 'border-[#C5D7EE] text-[#002F6C]'
              : 'border-amber-200 text-amber-950'
        "
        @click="fitRescueBounds"
      >
        <span
          class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
          :class="
            rescueBannerMeta.tone === 'rose'
              ? 'bg-rose-50 text-rose-600'
              : rescueBannerMeta.tone === 'zju'
                ? 'bg-[#EEF4FB] text-[#003F88]'
                : 'bg-amber-50 text-amber-600'
          "
        >
          <CarFront v-if="activeRescue?.phase === 'taxi_to_hospital'" class="h-4 w-4" aria-hidden="true" />
          <Footprints v-else-if="activeRescue?.phase === 'escorting_home'" class="h-4 w-4" aria-hidden="true" />
          <CheckCircle2
            v-else-if="activeRescue?.phase === 'completed_home' || activeRescue?.phase === 'arrived_hospital'"
            class="h-4 w-4"
            aria-hidden="true"
          />
          <Siren v-else-if="activeRescue?.assist_type === 'sos'" class="h-4 w-4" aria-hidden="true" />
          <Navigation v-else class="h-4 w-4" aria-hidden="true" />
        </span>
        <div class="min-w-0">
          <div class="truncate text-[14px] font-semibold">{{ rescueBannerMeta.title }}</div>
          <div class="truncate text-[13px] text-[#475569]">{{ rescueBannerMeta.sub }}</div>
        </div>
      </button>
    </Transition>

    <!-- 右侧统一悬浮控制栏：视图控制 / 地图内容 / 缩放，组内 8px，组间 16px -->
    <div
      class="absolute bottom-10 right-5 z-[440] flex flex-col items-end gap-4"
      role="toolbar"
      aria-label="地图控制工具栏"
      aria-orientation="vertical"
      data-testid="map-control-rail"
    >
      <div
        v-if="store.layers.hospitals && currentZoom < HOSPITAL_MIN_ZOOM"
        class="rounded-lg border border-[#D8E1EC] bg-white px-3 py-1.5 text-[13px] font-medium text-[#475569] shadow-[0_2px_8px_rgba(15,23,42,0.08)]"
      >
        Z{{ Math.round(currentZoom) }} · 放大至 13 级显示医院
      </div>

      <TooltipProvider :delay-duration="200">
        <!-- 视图控制组 -->
        <div
          v-if="hasViewControls"
          class="flex flex-col gap-2"
          role="group"
          aria-label="视图控制"
          data-map-group="view"
        >
          <TooltipRoot v-if="store.canSeeElderLocation">
            <TooltipTrigger as-child>
              <button
                type="button"
                data-testid="map-control-locate"
                class="apple-press flex h-10 w-10 items-center justify-center rounded-[10px] border border-[#D8E1EC] bg-white text-[#334155] shadow-[0_2px_8px_rgba(15,23,42,0.08)] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:border-[#003F88] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#003F88]/25"
                aria-label="定位到老人"
                @click="store.requestFocusElder()"
              >
                <LocateFixed class="h-[18px] w-[18px]" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipPortal>
              <TooltipContent
                side="left"
                :side-offset="8"
                class="z-[1150] rounded-md bg-[#0F172A] px-2.5 py-1 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
              >
                定位老人
              </TooltipContent>
            </TooltipPortal>
          </TooltipRoot>

          <TooltipRoot v-if="!store.showAll && (store.overview || store.currentRole === 'worker')">
            <TooltipTrigger as-child>
              <button
                type="button"
                data-testid="map-control-fit"
                class="apple-press flex h-10 w-10 items-center justify-center rounded-[10px] border border-[#D8E1EC] bg-white text-[#334155] shadow-[0_2px_8px_rgba(15,23,42,0.08)] hover:border-[#C5D7EE] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:border-[#003F88] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#003F88]/25"
                aria-label="查看全局范围"
                @click="store.requestFitCore()"
              >
                <Maximize2 class="h-[18px] w-[18px]" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipPortal>
              <TooltipContent
                side="left"
                :side-offset="8"
                class="z-[1150] rounded-md bg-[#0F172A] px-2.5 py-1 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
              >
                查看全览
              </TooltipContent>
            </TooltipPortal>
          </TooltipRoot>
        </div>

        <!-- 地图内容组 -->
        <div
          class="flex flex-col gap-2"
          role="group"
          aria-label="地图内容"
          data-map-group="content"
        >
          <MapLayersPopover :local-available="localAvailable" @reset="emit('reset')" />
          <MapLegendPopover />
        </div>

        <!-- 缩放控制组（双键胶囊，细分割线） -->
        <div
          class="flex flex-col overflow-hidden rounded-[10px] border border-[#D8E1EC] bg-white shadow-[0_2px_8px_rgba(15,23,42,0.08)]"
          role="group"
          aria-label="地图缩放"
          data-map-group="zoom"
        >
          <TooltipRoot>
            <TooltipTrigger as-child>
              <button
                type="button"
                data-testid="map-control-zoom-in"
                class="apple-press flex h-10 w-10 items-center justify-center bg-white text-[#334155] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:relative focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#003F88]/30 disabled:cursor-not-allowed disabled:text-[#CBD5E1] disabled:hover:bg-white disabled:hover:text-[#CBD5E1]"
                aria-label="放大地图"
                :disabled="!canZoomIn"
                @click="zoomIn"
              >
                <Plus class="h-[18px] w-[18px]" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipPortal>
              <TooltipContent
                side="left"
                :side-offset="8"
                class="z-[1150] rounded-md bg-[#0F172A] px-2.5 py-1 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
              >
                放大
              </TooltipContent>
            </TooltipPortal>
          </TooltipRoot>

          <TooltipRoot>
            <TooltipTrigger as-child>
              <button
                type="button"
                data-testid="map-control-zoom-out"
                class="apple-press flex h-10 w-10 items-center justify-center border-t border-[#E2E8F0] bg-white text-[#334155] hover:bg-[#EEF4FB] hover:text-[#003F88] focus-visible:relative focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#003F88]/30 disabled:cursor-not-allowed disabled:text-[#CBD5E1] disabled:hover:bg-white disabled:hover:text-[#CBD5E1]"
                aria-label="缩小地图"
                :disabled="!canZoomOut"
                @click="zoomOut"
              >
                <Minus class="h-[18px] w-[18px]" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipPortal>
              <TooltipContent
                side="left"
                :side-offset="8"
                class="z-[1150] rounded-md bg-[#0F172A] px-2.5 py-1 text-[13px] font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
              >
                缩小
              </TooltipContent>
            </TooltipPortal>
          </TooltipRoot>
        </div>
      </TooltipProvider>
    </div>

    <!-- 选点模式提示条 -->
    <Transition
      enter-active-class="transition duration-200 ease-apple"
      enter-from-class="opacity-0 -translate-y-2 scale-95"
      enter-to-class="opacity-100 translate-y-0 scale-100"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="opacity-100 translate-y-0 scale-100"
      leave-to-class="opacity-0 -translate-y-2 scale-95"
    >
      <div
        v-if="store.pickPlaceMode"
        class="absolute left-1/2 top-4 z-[450] flex -translate-x-1/2 items-center gap-2 rounded-lg border border-[#C5D7EE] bg-white px-3.5 py-1.5 text-[14px] font-semibold text-[#002F6C] shadow-[0_6px_20px_rgba(15,23,42,0.1)]"
      >
        <Crosshair class="h-3.5 w-3.5 text-[#003F88]" aria-hidden="true" />
        <span>点击地图选取坐标</span>
        <button
          type="button"
          class="apple-press flex h-5 w-5 items-center justify-center rounded-md bg-[#EEF4FB] text-[#003F88] hover:bg-[#E3EDF9]"
          aria-label="取消坐标拾取"
          @click="store.pickPlaceMode = false"
        >
          <X class="h-3 w-3" aria-hidden="true" />
        </button>
      </div>
    </Transition>

    <!-- 离线底图提示（置于左上角，避免占用左下角演示按钮位置） -->
    <div
      v-if="tileErrorCount >= 4 && waitingForTiles && !(props.demo && store.dataMode === 'postgres')"
      class="absolute left-5 top-4 z-[410] rounded-lg border border-amber-200 bg-white px-3 py-1.5 text-[13px] font-medium text-amber-900 shadow-[0_2px_8px_rgba(15,23,42,0.08)]"
    >
      底图暂不可用，已切换网格视图
    </div>
  </div>
</template>
