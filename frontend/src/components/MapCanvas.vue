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
  elder: L.layerGroup(),
  others: L.layerGroup(),
  drawing: L.layerGroup(),
  picked: L.layerGroup()
}

// 持久 Marker 集合与平滑插值动画
const nearbyWorkerMarkers = new Map<number, L.Marker>()
const workerAnimTargets = new Map<number, { from: [number, number]; to: [number, number]; start: number }>()
let workerAnimRaf = 0
let lastRescueKey = ''
let lastRescueElderId = -1
let rescueCarMarker: L.Marker | null = null
let rescueCarTarget: { from: [number, number]; to: [number, number]; start: number } | null = null
let rescueCarRaf = 0
let resizeRaf = 0

useResizeObserver(mapEl, () => {
  if (!map) return
  if (resizeRaf) cancelAnimationFrame(resizeRaf)
  resizeRaf = requestAnimationFrame(() => {
    map?.invalidateSize({ animate: false, pan: false })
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
        title: `${r.worker_name ?? '网格员'}正赶往老人位置`,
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
  if (!map) return
  const z = map.getZoom()
  currentZoom.value = z
  if (!store.layers.hospitals || z < HOSPITAL_MIN_ZOOM) {
    groups.hospitals.clearLayers()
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

function syncHospitals() {
  groups.hospitals.clearLayers()
  if (!map || !store.layers.hospitals || currentZoom.value < HOSPITAL_MIN_ZOOM) return
  const list = store.hospitals ?? []
  if (!list.length) return

  const elderLL = getElderAnchorLatLng()
  const placedLabels: L.Point[] = []
  const allowPermanent = currentZoom.value >= 14
  const maxPermanent = currentZoom.value >= 16 ? 24 : currentZoom.value >= 15 ? 16 : 10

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
    const size = target ? 34 : currentZoom.value >= 15 ? 26 : 22

    const iconHtml = target
      ? `<div style="position:relative;width:${size}px;height:${size}px;display:flex;align-items:center;justify-content:center;">
           <span class="pg-beacon-ring" style="position:absolute;inset:-4px;border-radius:999px;background:#e11d48;"></span>
           <span style="position:relative;width:28px;height:28px;border-radius:9px;background:#e11d48;color:#fff;border:2px solid #fff;box-shadow:0 4px 14px rgba(225,29,72,0.45);display:flex;align-items:center;justify-content:center;">
             <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 6v12"/><path d="M6 12h12"/></svg>
           </span>
         </div>`
      : `<div style="width:${size}px;height:${size}px;border-radius:8px;background:#ffffff;color:#e11d48;border:1.5px solid #fda4af;box-shadow:0 2px 8px rgba(15,23,42,0.14);display:flex;align-items:center;justify-content:center;">
           <svg width="${size >= 26 ? 13 : 11}" height="${size >= 26 ? 13 : 11}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 6v12"/><path d="M6 12h12"/></svg>
         </div>`

    const icon = L.divIcon({
      className: '',
      html: iconHtml,
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2]
    })

    const distM =
      h.distance_m != null
        ? h.distance_m
        : elderLL
          ? haversineMeters(elderLL[0], elderLL[1], h.lat, h.lon)
          : null

    const metaParts = [h.district, h.kind].filter(Boolean).map((s) => escapeHtml(String(s)))
    const popupHtml = `
      <div class="font-bold text-rose-700">${escapeHtml(h.name)}${target ? '（目标医院）' : ''}</div>
      ${metaParts.length ? `<div class="mt-0.5 text-pg-xs text-slate-600">${metaParts.join(' · ')}</div>` : ''}
      ${h.address ? `<div class="mt-0.5 text-pg-xs text-slate-500">${escapeHtml(h.address)}</div>` : ''}
      ${distM != null ? `<div class="mt-1 text-pg-xs font-medium text-slate-700">距当前老人直线约 ${formatMeters(distM)}</div>` : ''}
    `

    const marker = L.marker(ll, {
      icon,
      zIndexOffset: target ? 820 : 320
    }).bindPopup(popupHtml)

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
    marker.bindTooltip(escapeHtml(target ? h.name : shortLabel), {
      permanent,
      direction: 'top',
      offset: [0, target ? -24 : -(size / 2 + 4)],
      className: target ? 'pg-map-label pg-hospital-target' : 'pg-map-label pg-hospital-label'
    })

    marker.addTo(groups.hospitals)
  }
}

// 5km 守护范围虚线圈
function syncNearbyRadius() {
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
      html: `<span style="display:inline-flex;align-items:center;justify-content:center;padding:1px 7px;border-radius:999px;background:rgba(255,255,255,0.94);border:1px solid rgba(74,111,165,0.42);color:#003F88;font-size:var(--pg-text-xs);font-weight:600;white-space:nowrap;">${(radiusM / 1000).toFixed(0)}km 范围</span>`
    })
  }).addTo(groups.nearbyRadius)
}

function stepWorkerAnimations(now: number) {
  let active = false
  const duration = 760
  for (const [id, anim] of workerAnimTargets) {
    const marker = nearbyWorkerMarkers.get(id)
    if (!marker) {
      workerAnimTargets.delete(id)
      continue
    }
    const t = Math.min(1, (now - anim.start) / duration)
    // smooth ease-out cubic
    const eased = 1 - Math.pow(1 - t, 3)
    const lat = anim.from[0] + (anim.to[0] - anim.from[0]) * eased
    const lon = anim.from[1] + (anim.to[1] - anim.from[1]) * eased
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

  for (const w of list) {
    alive.add(w.user_id)
    const isAssigned = Boolean(w.assigned || (r?.worker_id != null && r.worker_id === w.user_id))
    const targetLL: [number, number] =
      isAssigned && r?.worker_lat != null && r?.worker_lon != null
        ? [r.worker_lat, r.worker_lon]
        : [w.lat, w.lon]

    const statusText = isAssigned ? '响应中' : w.on_duty ? '在岗' : '离岗'
    const tooltipText = `${escapeHtml(w.name)} · ${formatMeters(w.distance_m)} · ${statusText}`
    const popupHtml = `
      <div class="font-bold text-slate-900">${escapeHtml(w.name)}${isAssigned ? ' · 正在响应' : ''}</div>
      <div class="mt-0.5 text-pg-xs text-slate-600">${escapeHtml(w.community || '社区网格')} · ${statusText}</div>
      <div class="mt-0.5 text-pg-xs text-slate-600">距老人 ${formatMeters(w.distance_m)}</div>
      ${w.recorded_at ? `<div class="mt-0.5 text-pg-xs text-slate-500">更新于 ${formatTimeShort(w.recorded_at)}</div>` : ''}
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
      if (moved > 1.5 && moved < 2500) {
        workerAnimTargets.set(w.user_id, {
          from: [cur.lat, cur.lng],
          to: targetLL,
          start: performance.now()
        })
        if (!workerAnimRaf) workerAnimRaf = requestAnimationFrame(stepWorkerAnimations)
      } else if (moved >= 2500) {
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

  // 若救援已分配网格员但暂不在 nearbyWorkers 列表中，单独补充绘制
  if (r?.worker_id != null && !alive.has(r.worker_id) && r.worker_lat != null && r.worker_lon != null) {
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

function stepRescueCar(now: number) {
  if (!rescueCarMarker || !rescueCarTarget) {
    rescueCarRaf = 0
    return
  }
  const t = Math.min(1, (now - rescueCarTarget.start) / 680)
  const eased = 1 - Math.pow(1 - t, 3)
  const lat = rescueCarTarget.from[0] + (rescueCarTarget.to[0] - rescueCarTarget.from[0]) * eased
  const lon = rescueCarTarget.from[1] + (rescueCarTarget.to[1] - rescueCarTarget.from[1]) * eased
  rescueCarMarker.setLatLng([lat, lon])
  if (t < 1) {
    rescueCarRaf = requestAnimationFrame(stepRescueCar)
  } else {
    rescueCarTarget = null
    rescueCarRaf = 0
  }
}

function fitRescueBounds() {
  if (!map) return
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
    map.fitBounds(bounds, { padding: [64, 64], maxZoom: 16, animate: true })
  }
}

function syncRescueRoute() {
  groups.rescue.clearLayers()
  rescueCarMarker = null
  const r = activeRescue.value
  if (!r || !map) {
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

  // 出租车移动图标（SOS 送医阶段）
  if (r.phase === 'taxi_to_hospital') {
    const carPos = elderLL ?? workerLL
    if (carPos) {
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
      const etaLabel = r.eta_seconds != null ? ` · 约 ${formatEta(r.eta_seconds)}` : ''
      const prevLatLng = rescueCarTarget ? rescueCarTarget.to : carPos
      rescueCarMarker = L.marker(prevLatLng, { icon: taxiIcon, zIndexOffset: 980 })
        .bindTooltip(`打车送医${escapeHtml(r.destination_name ? ' · ' + r.destination_name : '')}${etaLabel}`, {
          permanent: true,
          direction: 'top',
          offset: [0, -24],
          className: 'pg-map-label'
        })
        .addTo(groups.rescue)
      if (!rescueCarTarget || prevLatLng[0] !== carPos[0] || prevLatLng[1] !== carPos[1]) {
        rescueCarTarget = { from: prevLatLng, to: carPos, start: performance.now() }
        if (prevLatLng[0] !== carPos[0] || prevLatLng[1] !== carPos[1]) {
          if (!rescueCarRaf) rescueCarRaf = requestAnimationFrame(stepRescueCar)
        }
      }
    }
  }

  // 终点标记（家 / 医院）
  if (destLL) {
    const isHospital = r.destination_type === 'hospital'
    const isDone = r.phase === 'completed_home' || r.phase === 'arrived_hospital'
    // 医院在 zoom >= 13 且图层开启时已在 hospitals 层有脉冲高亮，此处仅在 zoom < 13 或抵达或回家时补画
    const needDestPin = !isHospital || isDone || currentZoom.value < HOSPITAL_MIN_ZOOM || !store.layers.hospitals
    if (needDestPin) {
      const bg = isHospital ? '#e11d48' : '#003F88'
      const destIcon = L.divIcon({
        className: '',
        iconSize: [34, 34],
        iconAnchor: [17, 17],
        html: `<div style="position:relative;width:34px;height:34px;display:flex;align-items:center;justify-content:center;">
          ${isDone ? '' : `<span class="pg-beacon-ring" style="position:absolute;inset:-4px;border-radius:999px;background:${bg};"></span>`}
          <span style="position:relative;width:28px;height:28px;border-radius:9px;background:${bg};color:#fff;border:2px solid #fff;box-shadow:0 4px 12px rgba(15,23,42,0.3);display:flex;align-items:center;justify-content:center;">
            ${
              isHospital
                ? '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M12 6v12"/><path d="M6 12h12"/></svg>'
                : '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>'
            }
          </span>
        </div>`
      })
      const label = isDone
        ? isHospital
          ? `已抵达 · ${r.destination_name ?? '医院'}`
          : '已护送回家'
        : isHospital
          ? r.destination_name ?? '目标医院'
          : '回家终点'
      L.marker(destLL, { icon: destIcon, zIndexOffset: 880 })
        .bindTooltip(escapeHtml(label), {
          permanent: true,
          direction: 'top',
          offset: [0, -24],
          className: 'pg-map-label'
        })
        .bindPopup(
          `<div class="font-bold text-slate-900">${escapeHtml(label)}</div>
           ${r.message ? `<div class="mt-0.5 text-pg-xs text-slate-600">${escapeHtml(r.message)}</div>` : ''}
           ${r.completed_at ? `<div class="mt-0.5 text-pg-xs text-slate-500">时间 ${formatTimeShort(r.completed_at)}</div>` : ''}`
        )
        .addTo(groups.rescue)
    }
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
        <div class="font-bold text-[#003F88]">${escapeHtml(String(p.route_name ?? '习惯走廊'))}</div>
        <div class="mt-1 text-pg-xs text-slate-600">${escapeHtml(String(p.start_time ?? ''))} - ${escapeHtml(String(p.end_time ?? ''))}</div>
        <div class="text-pg-xs text-slate-600">${formatAreaWan(Number(p.area_m2))}</div>
      `
      layer.bindPopup(html)
    }
  }).addTo(groups.corridor)
}

function syncDangerZones() {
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
        <div class="font-bold text-red-700">${escapeHtml(title)}</div>
        <div class="mt-0.5 text-pg-xs text-slate-600">${p.is_forbidden ? '禁入区 · 进入即 L3' : '警示区 · 靠近提醒'}</div>
      `)
    }
  }).addTo(groups.dangerZones)
}

function syncWalkways() {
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
      html: `<div style="width:24px;height:24px;border-radius:999px;background:#2563A8;color:#fff;font-size:var(--pg-text-xs);font-weight:700;display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 3px 10px rgba(37,99,168,0.3);">${escapeHtml(shortChar)}</div>`,
      iconSize: [24, 24],
      iconAnchor: [12, 12]
    })

    L.marker(ll, { icon })
      .bindTooltip(`${escapeHtml(p.name)} (${p.radius_m}m)`, {
        direction: 'bottom',
        offset: [0, 10],
        className: 'pg-map-label'
      })
      .bindPopup(
        `<div class="font-bold text-[#003F88]">${escapeHtml(p.name)}</div>
         <div class="mt-0.5 text-pg-xs text-slate-600">${escapeHtml(formatPlaceType(p.place_type))} · ${p.radius_m}m</div>`
      )
      .addTo(groups.familiarPlaces)
  }
}

function syncTracks() {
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
          `<div class="font-bold text-violet-800">漂移点 · ${formatTimeShort(p.recorded_at)}</div>
           <div class="mt-0.5 text-pg-xs text-slate-600">速度 ${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s · 已过滤</div>`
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
          `<div class="font-bold text-amber-800">待核点 · ${formatTimeShort(p.recorded_at)}</div>
           <div class="mt-0.5 text-pg-xs text-slate-600">速度 ${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s</div>`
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
          `<div class="font-bold text-[#003F88]">${formatTimeShort(p.recorded_at)}</div>
           <div class="mt-0.5 text-pg-xs text-slate-600">距走廊 ${formatMeters(p.distance_to_corridor_m)} · 距风险 ${formatMeters(p.distance_to_danger_m)}</div>
           <div class="text-pg-xs text-slate-600">对照圆 ${p.in_circular_fence == null ? '--' : p.in_circular_fence ? '内' : '外'} · ${p.speed_mps == null ? '--' : p.speed_mps.toFixed(1) + ' m/s'}</div>`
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
        `<div class="font-bold text-slate-900">${escapeHtml(p.name)}</div>
         <div class="mt-0.5 text-pg-xs text-slate-600">${escapeHtml(p.community ?? '社区未知')} · ${p.on_duty ? '在岗' : '离岗'}</div>`
      )
      .addTo(groups.workers)
  }
}

function syncGuidance() {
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
  groups.elder.clearLayers()
  if (!store.canSeeElderLocation) return
  const latest = store.effectiveLatestState
  const ll = pointToLatLng(latest?.geom)
  if (!ll) return
  // 若正在打车送医中，出租车图标已取代老人单点
  if (activeRescue.value?.phase === 'taxi_to_hospital') return

  const lvl = store.activeAlert?.level ?? null
  const color = lvl ? ALERT_LEVEL_META[lvl].accentHex : '#003F88'
  const timeText = formatTimeShort(latest?.last_valid_at ?? latest?.last_reported_at)
  const name = escapeHtml(store.overview?.elder?.name ?? '受护老人')
  const offlineLabel = latest?.offline ? ' · 离线' : ''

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

  L.marker(ll, { icon, zIndexOffset: 900 })
    .bindTooltip(`${name} · ${timeText}${offlineLabel}`, {
      permanent: true,
      direction: 'right',
      offset: [15, 0],
      className: 'pg-map-label'
    })
    .bindPopup(
      `<div class="font-bold text-[#003F88]">${name}</div>
       <div class="mt-0.5 text-pg-xs text-slate-600">${timeText} · ${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}</div>
       ${latest?.battery != null ? `<div class="text-pg-xs text-slate-600">手表电量 ${latest.battery}%</div>` : ''}`
    )
    .addTo(groups.elder)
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
  rescueCarMarker = null
  rescueCarTarget = null
  lastRescueKey = ''
  if (rescueCarRaf) {
    cancelAnimationFrame(rescueCarRaf)
    rescueCarRaf = 0
  }
}

function syncAllLayers() {
  if (store.showAll) {
    resetRescueAnimationState()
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
  map.on('zoomstart movestart', () => {
    viewTileLoads = 0
    viewTileErrors = 0
  })
  map.on('zoomend moveend', () => {
    if (!map) return
    currentZoom.value = map.getZoom()
    if (currentZoom.value < HOSPITAL_MIN_ZOOM) {
      groups.hospitals.clearLayers()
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
  () => [store.layers.hospitals, currentZoom.value] as const,
  ([show, z]) => {
    if (!show || z < HOSPITAL_MIN_ZOOM) {
      groups.hospitals.clearLayers()
      return
    }
    refreshViewportHospitals()
    syncHospitals()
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
  () => store.effectiveLatestState?.last_valid_at,
  () => {
    if (!map || store.showAll) return
    const ll = pointToLatLng(store.effectiveLatestState?.geom)
    if (ll && !activeRescue.value && !map.getBounds().pad(-0.18).contains(ll)) fitCorridorView()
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
  if (workerAnimRaf) {
    cancelAnimationFrame(workerAnimRaf)
    workerAnimRaf = 0
  }
  resetRescueAnimationState()
  lastRescueElderId = -1
  baseTileLayer = null
  disposeReferences?.()
  if (map) {
    Object.values(groups).forEach((g) => g.clearLayers())
    nearbyWorkerMarkers.clear()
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
          <div class="truncate text-pg-sm font-semibold">{{ rescueBannerMeta.title }}</div>
          <div class="truncate text-pg-xs text-[#475569]">{{ rescueBannerMeta.sub }}</div>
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
        class="rounded-lg border border-[#D8E1EC] bg-white px-2.5 py-1 text-pg-xs font-medium text-[#475569] shadow-[0_2px_8px_rgba(15,23,42,0.08)]"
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
                class="z-[1150] rounded-md bg-[#0F172A] px-2 py-1 text-pg-xs font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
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
                class="z-[1150] rounded-md bg-[#0F172A] px-2 py-1 text-pg-xs font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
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
                class="z-[1150] rounded-md bg-[#0F172A] px-2 py-1 text-pg-xs font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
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
                class="z-[1150] rounded-md bg-[#0F172A] px-2 py-1 text-pg-xs font-medium text-white shadow-[0_4px_12px_rgba(15,23,42,0.18)]"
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
        class="absolute left-1/2 top-4 z-[450] flex -translate-x-1/2 items-center gap-2 rounded-lg border border-[#C5D7EE] bg-white px-3.5 py-1.5 text-pg-sm font-semibold text-[#002F6C] shadow-[0_6px_20px_rgba(15,23,42,0.1)]"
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
      class="absolute left-5 top-4 z-[410] rounded-lg border border-amber-200 bg-white px-3 py-1.5 text-pg-xs font-medium text-amber-900 shadow-[0_2px_8px_rgba(15,23,42,0.08)]"
    >
      底图暂不可用，已切换网格视图
    </div>
  </div>
</template>
