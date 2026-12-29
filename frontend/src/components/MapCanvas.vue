<script setup lang="ts">
import L from 'leaflet'
import 'leaflet-polylinedecorator'
import { useResizeObserver } from '@vueuse/core'
import { attachReferences } from './map/referenceLayers'
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { Crosshair, X } from 'lucide-vue-next'
import { type BasemapId, usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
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
import MapLayersPopover from './map/MapLayersPopover.vue'
const props = defineProps<{ demo: boolean }>()
defineEmits(['reset'])
const store = usePathGuardStore()
const prefs = usePreferencesStore()

const mapEl = ref<HTMLElement | null>(null)
const tileErrorCount = ref(0)
const waitingForTiles = ref(true)
const localAvailable = props.demo && store.dataMode === 'postgres'

// Xiaohe Straight Street reference point (Hangzhou)
const DEFAULT_CENTER: [number, number] = [30.308495, 120.132773]
const DEFAULT_ZOOM = 16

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
  drawing: L.layerGroup(),
  circularFence: L.layerGroup(),
  corridor: L.layerGroup(),
  dangerZones: L.layerGroup(),
  walkways: L.layerGroup(),
  familiarPlaces: L.layerGroup(),
  tracks: L.layerGroup(),
  workers: L.layerGroup(),
  guidance: L.layerGroup(),
  elder: L.layerGroup(),
  others: L.layerGroup(),
  picked: L.layerGroup()
}

let resizeRaf = 0
useResizeObserver(mapEl, () => {
  if (!map) return
  if (resizeRaf) cancelAnimationFrame(resizeRaf)
  resizeRaf = requestAnimationFrame(() => {
    map?.invalidateSize({ animate: false, pan: true })
    if (store.showAll) fitPeople()
    else if (store.overview && !store.pickPlaceMode) fitCorridorView()
    resizeRaf = 0
  })
})

function attachBasemap(id: BasemapId) {
  if (!map) return
  if (baseTileLayer) {
    baseTileLayer.remove()
    baseTileLayer = null
  }
  tileErrorCount.value = 0
  waitingForTiles.value = true
  if (id === 'local_light' && localAvailable) return
  const cfg = id === 'local_light' ? BASEMAPS.osm : (BASEMAPS[id] ?? BASEMAPS.osm)
  const layer = L.tileLayer(cfg.url, {
    attribution: cfg.attribution,
    subdomains: cfg.subdomains ?? 'abc',
    maxZoom: cfg.maxZoom
  })
  layer.on('tileload', () => {
    if (layer === baseTileLayer) waitingForTiles.value = false
  })
  layer.on('tileerror', () => {
    tileErrorCount.value += 1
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
      color: '#0F5C78',
      weight: store.highlightedCorridor === f?.properties.corridor_id ? 3 : 1.5,
      fillColor: '#0F5C78',
      fillOpacity: store.highlightedCorridor === f?.properties.corridor_id ? 0.32 : 0.12
    }),
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      const html = `
        <div class="font-bold text-[#003F88]">${escapeHtml(String(p.route_name ?? '习惯走廊'))}</div>
        <div class="mt-1 text-[11px] text-slate-600">${escapeHtml(String(p.start_time ?? ''))} - ${escapeHtml(String(p.end_time ?? ''))}</div>
        <div class="text-[11px] text-slate-600">${formatAreaWan(Number(p.area_m2))}</div>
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
        <div class="mt-0.5 text-[11px] text-slate-600">${p.is_forbidden ? '禁入区 · L3' : '警示区 · 15m'}</div>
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
      opacity: 0.4,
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
      color: '#059669',
      weight: 1.5,
      dashArray: '4 4',
      fillColor: '#10B981',
      fillOpacity: 0.12
    }).addTo(groups.familiarPlaces)

    const shortChar = p.name.slice(0, 1) || '点'
    const icon = L.divIcon({
      className: '',
      html: `<div style="width:24px;height:24px;border-radius:999px;background:#059669;color:#fff;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 3px 10px rgba(5,150,105,0.32);">${escapeHtml(shortChar)}</div>`,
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
        `
        <div class="font-bold text-emerald-900">${escapeHtml(p.name)}</div>
        <div class="mt-0.5 text-[11px] text-slate-600">${escapeHtml(formatPlaceType(p.place_type))} · ${p.radius_m}m</div>
      `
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

    // Direction arrows via leaflet-polylinedecorator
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
  // Also highlight deviated trajectory segment with subtle orange arrows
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
          `
          <div class="font-bold text-violet-800">漂移点 · ${formatTimeShort(p.recorded_at)}</div>
          <div class="mt-0.5 text-[11px] text-slate-600">速度 ${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s · 已过滤</div>
        `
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
          `
          <div class="font-bold text-amber-800">待核点 · ${formatTimeShort(p.recorded_at)}</div>
          <div class="mt-0.5 text-[11px] text-slate-600">速度 ${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s</div>
        `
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
          `
          <div class="font-bold text-[#003F88]">${formatTimeShort(p.recorded_at)}</div>
          <div class="mt-0.5 text-[11px] text-slate-600">距走廊 ${formatMeters(p.distance_to_corridor_m)} · 距风险 ${formatMeters(p.distance_to_danger_m)}</div>
          <div class="text-[11px] text-slate-600">对照圆 ${p.in_circular_fence == null ? '--' : p.in_circular_fence ? '内' : '外'} · ${p.speed_mps == null ? '--' : p.speed_mps.toFixed(1) + ' m/s'}</div>
        `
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
    const bg = isMe ? '#0f5c78' : p.on_duty ? '#334155' : '#94a3b8'
    const icon = L.divIcon({
      className: '',
      iconSize: [40, 40],
      iconAnchor: [20, 20],
      html: `<svg width="40" height="40"><circle cx="20" cy="20" r="12" stroke="white" stroke-width="2" fill="${bg}"/><circle cx="20" cy="16" r="3" fill="white"/><path d="M14 26a6 6 0 0 1 12 0" fill="white"/></svg>`
    })
    L.marker(ll, { icon })
      .bindTooltip(escapeHtml(p.name))
      .bindPopup(
        `
        <div class="font-bold text-slate-900">${escapeHtml(p.name)} (#${p.user_id})</div>
        <div class="mt-0.5 text-[11px] text-slate-600">${escapeHtml(p.community ?? '社区未知')} · ${p.on_duty ? '在岗' : '离岗'}</div>
      `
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
    L.geoJSON(task.guidance.walk_path, { style: { color: '#087f68', weight: 5, opacity: 0.9 } })
      .bindTooltip(`道路参考段 ${formatMeters(task.guidance.walk_path_m)}`)
      .addTo(groups.guidance)
  }
  if (workerLL) {
    L.polyline([workerLL, elderLL], {
      color: '#EA580C',
      weight: 2.8,
      dashArray: '6 5'
    })
      .bindTooltip(`${formatMeters(task.guidance.distance_m)} · ${task.guidance.direction_zh}`, {
        sticky: true
      })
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
      `
      <div class="font-bold text-[#003F88]">${name}</div>
      <div class="mt-0.5 text-[11px] text-slate-600">${timeText} · ${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}</div>
      ${latest?.battery != null ? `<div class="text-[11px] text-slate-600">手表电量 ${latest.battery}%</div>` : ''}
    `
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
    fillColor: '#8EBDF6',
    fillOpacity: 0.92
  })
    .bindTooltip('已选点', { permanent: true, direction: 'top', className: 'pg-map-label' })
    .addTo(groups.picked)
}

const liveMarkers = new Map<number, L.CircleMarker>()
function syncOthers() {
  const rows = store.showAll && store.currentRole === 'family' ? store.walkers : []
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
        .bindTooltip(label, { permanent: true, direction: 'top', offset: [0, -9] })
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
      paddingTopLeft: [28, 28],
      paddingBottomRight: [60, 40],
      maxZoom: 16,
      animate: false
    })
  } else map.setView([30.255, 120.16], 12)
}

watch(
  () => store.walkers,
  (rows, prev) => {
    syncOthers()
    if (store.showAll && rows.filter((w) => w.point).length !== prev.filter((w) => w.point).length)
      fitPeople()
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

function syncAllLayers() {
  if (store.showAll) {
    for (const group of Object.values(groups)) if (group !== groups.others) group.clearLayers()
    syncOthers()
    return
  }
  syncOthers()
  syncCircularFence()
  syncCorridors()
  syncDangerZones()
  syncWalkways()
  syncFamiliarPlaces()
  syncTracks()
  syncWorkers()
  syncGuidance()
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
  const me = store.mapLayers?.workers.features.find((w) => w.properties.user_id === store.currentUserId)
  if (me) bounds.extend([me.geometry.coordinates[1], me.geometry.coordinates[0]])
  const route = store.acceptedTaskWithGuidance?.guidance?.walk_path
  if (route) bounds.extend(L.geoJSON(route).getBounds())
  if (bounds.isValid())
    map.fitBounds(bounds, {
      paddingTopLeft: [48, Math.min(110, map.getSize().y * 0.18)],
      paddingBottomRight: [Math.min(100, map.getSize().x * 0.2), Math.min(150, map.getSize().y * 0.24)],
      maxZoom: 17,
      animate: false
    })
  else {
    const worker = pointToLatLng(store.mapLayers?.workers.features[0]?.geometry)
    if (worker) map.setView(worker, 16)
  }
}

function focusOnElder() {
  if (!map || !store.canSeeElderLocation) return
  const ll = pointToLatLng(store.effectiveLatestState?.geom)
  if (!ll) return
  map.flyTo(ll, Math.max(map.getZoom(), 17), { duration: 0.65 })
}

onMounted(() => {
  if (!mapEl.value) return
  map = L.map(mapEl.value, {
    center: DEFAULT_CENTER,
    zoom: DEFAULT_ZOOM,
    zoomControl: false
  })
  L.control.zoom({ position: 'bottomright' }).addTo(map)
  attachBasemap(store.basemap)
  disposeReferences = attachReferences(map, store, () => localAvailable && waitingForTiles.value)

  Object.values(groups).forEach((g) => g.addTo(map!))

  map.on('click', (e: L.LeafletMouseEvent) => {
    if (store.pickPlaceMode) {
      store.pickedCoord = { lon: e.latlng.lng, lat: e.latlng.lat }
      if (store.currentRole !== 'admin') store.pickPlaceMode = false
      if (store.currentRole !== 'admin') store.notify('已选取地图坐标', 'success')
      return
    }
    if (store.activeMapPopover) {
      store.closeMapPopover()
    }
  })

  syncAllLayers()
  if (store.showAll) {
    syncOthers()
    fitPeople()
  } else if (store.overview || store.currentRole === 'worker') {
    fitCorridorView()
  }
})

watch(
  () => store.highlightedCorridor,
  (id) => {
    syncCorridors()
    const feature = store.overview?.habit_corridors.features.find((f) => f.properties.corridor_id === id)
    if (feature?.geometry && map) {
      const bounds = L.geoJSON(feature.geometry as GeoJSON.Geometry).getBounds()
      if (bounds.isValid()) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 17 })
    }
  }
)
watch(
  () => [store.drawing, store.drawPolygon] as const,
  ([points, polygon]) => {
    groups.drawing.clearLayers()
    const vertices: L.LatLngTuple[] = points.map(([lon, lat]) => [lat, lon])
    const style = { color: '#0f5c78', dashArray: '6 5', interactive: false }
    if (polygon && vertices.length >= 3) L.polygon(vertices, style).addTo(groups.drawing)
    else if (vertices.length > 1) L.polyline(vertices, style).addTo(groups.drawing)
    for (const point of vertices)
      L.circleMarker(point, {
        radius: 4,
        color: '#0f5c78',
        weight: 2,
        fillColor: '#fff',
        fillOpacity: 1,
        interactive: false
      }).addTo(groups.drawing)
  },
  { deep: true }
)
onUnmounted(() => {
  if (resizeRaf) cancelAnimationFrame(resizeRaf)
  disposeReferences?.()
  if (map) {
    Object.values(groups).forEach((g) => g.clearLayers())
    map.remove()
    map = null
  }
})

watch(
  () => store.referenceView,
  (view) => {
    if (!view || !map) return
    if (view.point) map.setView(view.point, 16)
    else
      map.fitBounds(
        [
          [30.077, 119.993],
          [30.403, 120.292]
        ],
        { padding: [15, 15] }
      )
  }
)
watch(
  () => store.mapLayers,
  (next, prev) => {
    if (next && !prev && store.currentRole === 'worker') fitCorridorView()
  }
)
watch(
  () => store.basemap,
  (id) => attachBasemap(id)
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
    if (ll && !map.getBounds().pad(-0.18).contains(ll)) fitCorridorView()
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
  () => store.mapLayers,
  () => {
    if (store.showAll) return
    syncDangerZones()
    syncWalkways()
    syncWorkers()
    syncGuidance()
  }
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
  }
)
watch(
  () => [store.overview, store.tasks, store.activeAlert, store.currentUserId],
  () => {
    if (store.showAll) return
    syncGuidance()
    syncElderMarker()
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
</script>

<template>
  <div class="relative h-full w-full overflow-hidden bg-[#f4f6f7]">
    <!-- Offline Schematic Grid -->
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

    <!-- Full-bleed Leaflet Canvas -->
    <div
      ref="mapEl"
      class="h-full w-full"
      :class="store.basemap === 'local_light' && !localAvailable ? 'pg-basemap-light' : ''"
      aria-label="杭州空间守护地图"
    />

    <div class="maptools">
      <button v-if="store.canSeeElderLocation" @click="store.requestFocusElder()">定位</button>
      <button @click="store.toggleMapPopover('layers')">图层</button>
    </div>
    <div v-if="store.activeMapPopover === 'layers'" class="layerpopup">
      <select v-model="store.basemap" aria-label="底图">
        <option v-for="(b, id) in BASEMAPS" :key="id" :value="id">
          {{ id === 'local_light' && !localAvailable ? '浅色' : b.label }}
        </option>
      </select>
      <button class="tool" @click="$emit('reset')">恢复默认</button>
      <MapLayersPopover />
    </div>
    <!-- Pick Coordinate Active Pill -->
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
        class="apple-glass-strong absolute left-1/2 top-16 z-[450] flex -translate-x-1/2 items-center gap-2 rounded-full border-zju-300 px-3.5 py-1.5 text-xs font-semibold text-zju-900"
      >
        <Crosshair class="h-3.5 w-3.5 text-zju-800" aria-hidden="true" />
        <span>点击地图选点</span>
        <button
          type="button"
          class="apple-press flex h-5 w-5 items-center justify-center rounded-full bg-zju-50 text-zju-800 hover:bg-zju-100"
          aria-label="取消坐标拾取"
          @click="store.pickPlaceMode = false"
        >
          <X class="h-3 w-3" aria-hidden="true" />
        </button>
      </div>
    </Transition>

    <!-- Offline Tile Notice -->
    <div
      v-if="tileErrorCount >= 4 && waitingForTiles && !(props.demo && store.dataMode === 'postgres')"
      class="apple-glass absolute bottom-20 left-4 z-[410] rounded-xl px-3 py-1 text-[11px] font-medium text-amber-900"
    >
      底图暂不可用，已切换网格视图
    </div>
  </div>
</template>
