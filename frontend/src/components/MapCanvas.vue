<script setup lang="ts">
import L from 'leaflet'
import { attachReferences } from './map/referenceLayers'
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { Crosshair, X } from 'lucide-vue-next'
import { type BasemapId, usePathGuardStore } from '@/stores/pathguard'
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
import MapToolbar from '@/components/map/MapToolbar.vue'
import MapLayersPopover from '@/components/map/MapLayersPopover.vue'
import SpatialComparisonCard from '@/components/map/SpatialComparisonCard.vue'
import AnomalySimulatorPopover from '@/components/map/AnomalySimulatorPopover.vue'
import MapLegendPopover from '@/components/map/MapLegendPopover.vue'
import RlsMaskCard from '@/components/map/RlsMaskCard.vue'
import PlaybackDock from '@/components/PlaybackDock.vue'

const store = usePathGuardStore()

const mapEl = ref<HTMLElement | null>(null)
const tileErrorCount = ref(0)

// Xiaohe Straight Street reference point (Hangzhou)
const DEFAULT_CENTER: [number, number] = [30.308495, 120.132773]
const DEFAULT_ZOOM = 16

const BASEMAPS: Record<
  BasemapId,
  { label: string; url: string; attribution: string; subdomains?: string; maxZoom: number }
> = {
  carto_light: {
    label: '浅白',
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19
  },
  osm: {
    label: '标准',
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19
  },
  osm_hot: {
    label: '人文',
    url: 'https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors, HOT',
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
let disposeReferences: (()=>void) | undefined
let baseTileLayer: L.TileLayer | null = null
let resizeObserver: ResizeObserver | null = null

const groups = {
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

function attachBasemap(id: BasemapId) {
  if (!map) return
  if (baseTileLayer) {
    baseTileLayer.remove()
    baseTileLayer = null
  }
  tileErrorCount.value = 0
  const cfg = BASEMAPS[id] ?? BASEMAPS.carto_light
  const layer = L.tileLayer(cfg.url, {
    attribution: cfg.attribution,
    subdomains: cfg.subdomains ?? 'abc',
    maxZoom: cfg.maxZoom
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
    .bindTooltip(`传统圆形围栏 r=${fence.radius_m}m（约 ${formatAreaWan(fence.area_m2)}）`, {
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
    style: () => ({
      color: '#003F88',
      weight: 2.2,
      fillColor: '#1A73E8',
      fillOpacity: 0.18
    }),
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      const html = `
        <div class="font-bold text-[#003F88]">${escapeHtml(String(p.route_name ?? '习惯走廊'))}</div>
        <div class="mt-1 text-[11px] text-slate-600">时段：${escapeHtml(String(p.start_time ?? ''))} - ${escapeHtml(String(p.end_time ?? ''))}</div>
        <div class="text-[11px] text-slate-600">面积：${formatAreaWan(Number(p.area_m2))}</div>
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
        fillOpacity: forbidden ? 0.28 : 0.16
      }
    },
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      const title = String(p.name ?? (p.is_forbidden ? '临水禁入区' : '风险警示区'))
      layer.bindTooltip(escapeHtml(title), {
        permanent: Boolean(p.is_forbidden),
        direction: 'top',
        className: 'pg-map-label',
        offset: [0, -6]
      })
      layer.bindPopup(`
        <div class="font-bold text-red-700">${escapeHtml(title)}</div>
        <div class="mt-1 text-[11px] text-slate-600">类型：${escapeHtml(String(p.zone_type ?? 'danger'))}</div>
        <div class="text-[11px] text-slate-600">${p.is_forbidden ? '进入即触发三级告警（含边界）' : '靠近 15m 内触发警示'}</div>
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
    filter: f => store.selectedElderId !== 1 || f.properties?.path_id === 1,
    style: () => ({
      color: '#0284C7',
      weight: store.selectedElderId === 1 ? 4 : 2,
      opacity: store.selectedElderId === 1 ? 0.72 : 0.4,
      lineCap: 'round'
    }),
    onEachFeature: (feature, layer) => {
      const p = feature.properties ?? {}
      layer.bindPopup(`
        <div class="font-bold text-sky-900">${escapeHtml(String(p.name ?? '参考步道'))}</div>
        <div class="mt-1 text-[11px] text-slate-600">供 ST_ClosestPoint 计算接单引导参考点</div>
      `)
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
      html: `<div style="width:26px;height:26px;border-radius:999px;background:#059669;color:#fff;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;border:2.5px solid #fff;box-shadow:0 3px 10px rgba(5,150,105,0.32);">${escapeHtml(shortChar)}</div>`,
      iconSize: [26, 26],
      iconAnchor: [13, 13]
    })

    L.marker(ll, { icon })
      .bindTooltip(`${escapeHtml(p.name)} (${p.radius_m}m)`, {
        direction: 'bottom',
        offset: [0, 11],
        className: 'pg-map-label'
      })
      .bindPopup(`
        <div class="font-bold text-emerald-900">${escapeHtml(p.name)}</div>
        <div class="mt-1 text-[11px] text-slate-600">类型：${escapeHtml(formatPlaceType(p.place_type))}</div>
        <div class="text-[11px] text-slate-600">容忍半径：${p.radius_m} m</div>
      `)
      .addTo(groups.familiarPlaces)
  }
}

function syncTracks() {
  groups.tracks.clearLayers()
  if (store.sampleLine && store.overview?.permissions?.can_view_location) {
    L.geoJSON(store.sampleLine, { style: { color: '#7c3aed', weight: 5, dashArray: '8 5' } })
      .bindTooltip('历史行程预览').addTo(groups.tracks)
  }
  if (!store.layers.tracks || !store.tracks) return

  if (store.tracks.line) {
    L.geoJSON(store.tracks.line as unknown as GeoJSON.GeoJsonObject, {
      style: () => ({
        color: '#003F88',
        weight: 3.2,
        opacity: 0.85,
        lineCap: 'round',
        lineJoin: 'round'
      })
    }).addTo(groups.tracks)
  }

  const pts = store.tracks.points?.features ?? []
  for (const pt of pts) {
    const ll = pointToLatLng(pt.geometry)
    if (!ll) continue
    const p = pt.properties
    const q = p.quality_flag ?? 'valid'
    const qMeta = QUALITY_META[q] ?? QUALITY_META.valid

    if (q === 'drift') {
      const icon = L.divIcon({
        className: '',
        html: `<div style="width:12px;height:12px;background:#7C3AED;border:2px solid #fff;transform:rotate(45deg);box-shadow:0 2px 6px rgba(124,58,237,0.35);"></div>`,
        iconSize: [12, 12],
        iconAnchor: [6, 6]
      })
      L.marker(ll, { icon })
        .bindPopup(`
          <div class="font-bold text-violet-800">漂移点 (drift)</div>
          <div class="mt-1 text-[11px] text-slate-600">时间：${formatTimeShort(p.recorded_at)}</div>
          <div class="text-[11px] text-slate-600">估算速度：${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s</div>
          <div class="text-[10px] text-slate-500">已过滤，不移动老人当前标记</div>
        `)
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
        .bindPopup(`
          <div class="font-bold text-amber-800">待核点 (pending)</div>
          <div class="mt-1 text-[11px] text-slate-600">时间：${formatTimeShort(p.recorded_at)}</div>
          <div class="text-[11px] text-slate-600">速度：${p.speed_mps != null ? p.speed_mps.toFixed(1) : '--'} m/s</div>
        `)
        .addTo(groups.tracks)
    } else {
      L.circleMarker(ll, {
        radius: p.in_corridor === false ? 4 : 3,
        color: p.in_corridor === false ? '#EA580C' : qMeta.color,
        weight: 1.5,
        fillColor: p.in_corridor === false ? '#FDBA74' : '#E2EEFD',
        fillOpacity: 0.96
      })
        .bindPopup(`
          <div class="font-bold text-[#003F88]">有效点 · ${formatTimeShort(p.recorded_at)}</div>
          <div class="mt-1 text-[11px] text-slate-600">距走廊：${formatMeters(p.distance_to_corridor_m)}</div>
          <div class="text-[11px] text-slate-600">距临水区：${formatMeters(p.distance_to_danger_m)}</div>
          <div class="text-[11px] text-slate-600">615m 圆内：${p.in_circular_fence ? '是' : '否'}</div>
        `)
        .addTo(groups.tracks)
    }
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
    const shortName = p.name.replace('网格员', '') || p.name
    const bg = isMe ? '#003F88' : p.on_duty ? '#1E293B' : '#94A3B8'
    const icon = L.divIcon({
      className: '',
      html: `<div style="display:flex;align-items:center;justify-content:center;min-width:28px;height:28px;padding:0 6px;border-radius:10px;background:${bg};color:#fff;font-size:11px;font-weight:700;border:2.5px solid #fff;box-shadow:0 3px 10px rgba(0,47,104,0.28);">${escapeHtml(shortName)}</div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14]
    })
    L.marker(ll, { icon })
      .bindPopup(`
        <div class="font-bold text-slate-900">${escapeHtml(p.name)} (#${p.user_id})</div>
        <div class="mt-1 text-[11px] text-slate-600">社区：${escapeHtml(p.community ?? '小河社区')}</div>
        <div class="text-[11px] text-slate-600">状态：${p.on_duty ? '值班中' : '未值班'}</div>
      `)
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
  if (workerLL) {
    L.polyline([workerLL, elderLL], {
      color: '#EA580C',
      weight: 2.8,
      dashArray: '6 5'
    })
      .bindTooltip(`直线距离约 ${formatMeters(task.guidance.distance_m)}（${task.guidance.direction_zh}）`, {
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
        `最近步道点：${escapeHtml(task.guidance.nearest_walkway_name ?? '路口步道')} (${formatMeters(task.guidance.distance_to_walkway_m)})`,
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
    .bindPopup(`
      <div class="font-bold text-[#003F88]">${name}（当前有效位置）</div>
      <div class="mt-1 text-[11px] text-slate-600">定位时间：${timeText}</div>
      <div class="text-[11px] text-slate-600">最后上报：${formatTimeShort(latest?.last_reported_at)}</div>
      <div class="text-[11px] text-slate-600">坐标：${ll[1].toFixed(6)}, ${ll[0].toFixed(6)}</div>
      ${latest?.battery != null ? `<div class="text-[11px] text-slate-600">电量：${latest.battery}%</div>` : ''}
    `)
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
    .bindTooltip('新常去地点位置', { permanent: true, direction: 'top', className: 'pg-map-label' })
    .addTo(groups.picked)
}

const liveMarkers = new Map<number,L.CircleMarker>()
function syncOthers() {
  const rows = store.showAll && store.currentRole==='family' ? store.walkers : []
  for (const [id,marker] of liveMarkers) {
    if (!rows.some(w=>w.elder_id===id && w.point)) {
      groups.others.removeLayer(marker)
      liveMarkers.delete(id)
    }
  }
  for (const w of rows) {
    const ll = pointToLatLng(w.point)
    if (!ll) continue
    const id = w.elder_id
    const name = store.users.find(u=>u.role==='elder' && u.elder_id===id)?.name ?? '老人'
    const label = escapeHtml(name)+(w.level?' · L'+w.level:'')
    const fillColor = w.offline?'#64748b':w.level?'#dc2626':'#0369a1'
    const marker = liveMarkers.get(id)
    if (marker) {
      marker.setLatLng(ll).setStyle({fillColor}).setTooltipContent(label)
      continue
    }
    liveMarkers.set(id,L.circleMarker(ll,{radius:8,weight:3,color:'#fff',fillOpacity:1,fillColor})
      .bindTooltip(label,{permanent:true,direction:id===1?'bottom':'top',offset:[0,id===1?9:-9]})
      .on('click',()=>void store.focusPerson(id)).addTo(groups.others))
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
    map.fitBounds(bounds,{paddingTopLeft:[65,80],paddingBottomRight:[95,125],maxZoom:16,animate:false})
  } else map.setView([30.255,120.16],12)

}

watch(() => store.walkers, (rows,prev) => {
  syncOthers()
  if (store.showAll && rows.filter(w=>w.point).length !== prev.filter(w=>w.point).length) fitPeople()
})
watch(() => store.showAll, value => {
  syncAllLayers()
  if (value) fitPeople()
  else fitCorridorView()
})

function syncAllLayers() {
  if (store.showAll) {
    for (const group of Object.values(groups)) if (group!==groups.others) group.clearLayers()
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
  if (store.selectedElderId !== 1) {
    if (bounds.isValid()) map.fitBounds(bounds, {
      paddingTopLeft:[48,Math.min(90,map.getSize().y * 0.15)],
      paddingBottomRight:[Math.min(100,map.getSize().x * 0.2),Math.min(150,map.getSize().y * 0.24)],
      maxZoom:17,animate:false
    })
    else {
      const worker = pointToLatLng(store.mapLayers?.workers.features[0]?.geometry)
      if (worker) map.setView(worker,16)
    }
    return
  }
  const walkways = store.mapLayers?.walkways
  if (walkways?.features?.length) {
    bounds.extend(L.geoJSON(walkways.features[0] as unknown as GeoJSON.GeoJsonObject).getBounds())
  }
  const dangers = store.mapLayers?.danger_zones
  if (dangers?.features?.length) {
    bounds.extend(L.geoJSON(dangers as unknown as GeoJSON.GeoJsonObject).getBounds())
  }
  if (bounds.isValid()) {
    map.fitBounds(bounds.pad(0.28), { maxZoom: 17 })
  } else {
    map.setView(DEFAULT_CENTER, DEFAULT_ZOOM)
  }
}

function focusOnElder() {
  if (!map || !store.canSeeElderLocation) return
  const ll = pointToLatLng(store.effectiveLatestState?.geom)
  if (!ll) return
  map.flyTo(ll, Math.max(map.getZoom(), 17), { duration: 0.65 })
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && store.activeMapPopover) {
    store.closeMapPopover()
  }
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
  disposeReferences = attachReferences(map, store)

  Object.values(groups).forEach((g) => g.addTo(map!))

  map.on('click', (e: L.LeafletMouseEvent) => {
    if (store.pickPlaceMode) {
      store.pickedCoord = { lon: e.latlng.lng, lat: e.latlng.lat }
      if (store.activeTab === 'manage') store.pickPlaceMode = false
      store.notify(`已拾取坐标：${e.latlng.lng.toFixed(5)}, ${e.latlng.lat.toFixed(5)}`, 'success')
      return
    }
    if (store.activeMapPopover) {
      store.closeMapPopover()
    }
  })

  resizeObserver = new ResizeObserver(() => {
    map?.invalidateSize()
  })
  resizeObserver.observe(mapEl.value)
  document.addEventListener('keydown', onKeydown)

  syncAllLayers()
  if (store.showAll) { syncOthers(); fitPeople() }
  else if (store.overview) fitCorridorView()
})

onUnmounted(() => {
  document.removeEventListener('keydown', onKeydown)
  disposeReferences?.()
  resizeObserver?.disconnect()
  resizeObserver = null
  if (map) {
    Object.values(groups).forEach((g) => g.clearLayers())
    map.remove()
    map = null
  }
})

watch(()=>store.referenceView, view=>{
  if(!view || !map) return
  if(view.point) map.setView(view.point,16)
  else map.fitBounds([[30.077,119.993],[30.403,120.292]],{padding:[15,15]})
})
watch(() => store.basemap, (id) => attachBasemap(id))
watch(() => store.effectiveLatestState?.last_valid_at, () => {
  if (!map || store.showAll || store.selectedElderId === 1) return
  const ll = pointToLatLng(store.effectiveLatestState?.geom)
  if (ll && !map.getBounds().pad(-0.18).contains(ll)) fitCorridorView()
})
watch(() => store.fitCoreSeq, () => fitCorridorView())
watch(() => store.focusElderSeq, () => focusOnElder())

watch(
  () => store.layers,
  () => syncAllLayers(),
  { deep: true }
)

watch(
  () => [
    store.overview,
    store.tracks,
    store.sampleLine,
    store.mapLayers,
    store.tasks,
    store.activeAlert,
    store.currentUserId,
    store.pickedCoord
  ],
  () => {
    syncAllLayers()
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
    if (mapEl.value) {
      mapEl.value.style.cursor = active ? 'crosshair' : ''
    }
  }
)
</script>

<template>
  <div class="relative h-full w-full overflow-hidden bg-[#edf3f9]">
    <!-- Subtle ZJU-blue schematic grid shown only when external tiles are unreachable -->
    <div
      v-if="tileErrorCount >= 4"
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
      :class="store.basemap === 'carto_light' ? 'pg-basemap-light' : ''"
      aria-label="杭州空间守护地图"
    />

    <!-- Top Floating Modular Toolbar -->
    <MapToolbar />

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
        class="apple-glass-strong absolute left-1/2 top-16 z-[450] flex -translate-x-1/2 items-center gap-2.5 rounded-full border-zju-300 px-4 py-2 text-xs font-semibold text-zju-900"
      >
        <Crosshair class="h-4 w-4 text-zju-800" aria-hidden="true" />
        <span>点击地图选取位置</span>
        <button
          type="button"
          class="apple-press ml-1 flex h-6 w-6 items-center justify-center rounded-full bg-zju-50 text-zju-800 hover:bg-zju-100"
          aria-label="取消坐标拾取"
          @click="store.pickPlaceMode = false"
        >
          <X class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </Transition>

    <!-- Single-slot On-Demand Popover Host (Never Stacks Multiple Panels!) -->
    <Transition
      enter-active-class="transition duration-200 ease-apple origin-top-left"
      enter-from-class="opacity-0 scale-95 -translate-y-1.5"
      enter-to-class="opacity-100 scale-100 translate-y-0"
      leave-active-class="transition duration-150 ease-in origin-top-left"
      leave-from-class="opacity-100 scale-100 translate-y-0"
      leave-to-class="opacity-0 scale-95 -translate-y-1.5"
    >
      <div
        v-if="store.activeMapPopover"
        class="absolute left-4 top-[68px] z-[430]"
      >
        <MapLayersPopover v-if="store.activeMapPopover === 'layers'" />
        <SpatialComparisonCard v-else-if="store.activeMapPopover === 'compare'" />
        <AnomalySimulatorPopover v-else-if="store.activeMapPopover === 'simulate'" />
        <MapLegendPopover v-else-if="store.activeMapPopover === 'legend'" />
      </div>
    </Transition>

    <!-- Tile Fallback Notice (Bottom Left, only on offline tiles) -->
    <div
      v-if="tileErrorCount >= 4"
      class="apple-glass absolute bottom-24 left-4 z-[410] rounded-full px-3.5 py-1.5 text-[11px] font-medium text-amber-900"
    >
      底图瓦片离线，已启用矢量参考网格
    </div>

    <!-- Bottom Floating Stack: RLS Card (when active) + Floating Playback Capsule -->
    <div class="pointer-events-none absolute inset-x-4 bottom-4 z-[420] flex flex-col items-center gap-3 pr-12 sm:pr-14">
      <RlsMaskCard />
      <PlaybackDock v-if="store.simState?.playback_enabled && (store.dataMode!=='postgres' || ['family','elder'].includes(store.currentRole))" />
    </div>
  </div>
</template>
