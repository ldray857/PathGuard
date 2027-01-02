import L from 'leaflet'
import { watch } from 'vue'
import { api } from '@/api/client'
import type { usePathGuardStore } from '@/stores/pathguard'

export const references = ['boundary', 'water', 'waterway', 'road', 'poi'] as const
export type Reference = (typeof references)[number]
export const districtViews = {
  拱墅区: [30.308495, 120.132773],
  上城区: [30.249, 120.173],
  西湖区: [30.261, 120.123],
  滨江区: [30.208, 120.211]
} satisfies Record<string, L.LatLngTuple>

// 杭州四区完整外接框，低缩放级别直接复用固定范围以减少重复请求。
const HANGZHOU_BOUNDS = {
  west: 119.95,
  south: 30.05,
  east: 120.32,
  north: 30.42
}

const styles: Record<Reference, L.PathOptions> = {
  boundary: { color: '#6d28d9', weight: 2, dashArray: '8 5', fill: false },
  water: { color: '#0284c7', weight: 1.2, fillOpacity: 0.34 },
  waterway: { color: '#0369a1', weight: 1.7, dashArray: '4 3' },
  road: { color: '#b45309', weight: 1.4, opacity: 0.48 },
  poi: { color: '#fff', weight: 1, fillColor: '#2563A8', fillOpacity: 0.92 }
}

const ROAD_PRIORITY: Record<string, number> = {
  motorway: 0,
  trunk: 1,
  trunk_link: 2,
  primary: 3,
  primary_link: 4,
  secondary: 5,
  secondary_link: 6,
  tertiary: 7
}

function zoomBucket(z: number): number {
  const rounded = Math.round(z)
  if (rounded >= 15) return 15
  if (rounded <= 7) return 7
  if (rounded <= 10) return 10
  return rounded
}

function baseRoadStyle(category: string | undefined, z: number, renderer: L.Canvas): L.PathOptions {
  if (category === 'motorway' || category === 'motorway_link') {
    return {
      renderer,
      color: '#e5a454',
      weight: z >= 15 ? 5 : z >= 13 ? 3.2 : z >= 11 ? 2.4 : 1.8,
      opacity: 0.95
    }
  }
  if (category === 'trunk' || category === 'trunk_link') {
    return {
      renderer,
      color: '#edc472',
      weight: z >= 15 ? 4.4 : z >= 13 ? 2.8 : z >= 11 ? 2.0 : 1.5,
      opacity: 0.94
    }
  }
  if (category === 'primary' || category === 'primary_link') {
    return {
      renderer,
      color: z >= 14 ? '#c3ced8' : '#b7c5d1',
      weight: z >= 15 ? 3.8 : z >= 13 ? 2.2 : 1.4,
      opacity: 0.95
    }
  }
  if (category === 'secondary' || category === 'secondary_link') {
    return {
      renderer,
      color: '#cfd9e2',
      weight: z >= 15 ? 3.0 : z >= 13 ? 1.7 : 1.1,
      opacity: 0.92
    }
  }
  if (category === 'tertiary') {
    return {
      renderer,
      color: '#d8e0e7',
      weight: z >= 15 ? 2.2 : 1.3,
      opacity: 0.9
    }
  }
  return {
    renderer,
    color: '#dfe6ec',
    weight: z >= 16 ? 1.6 : 1.1,
    opacity: 0.88
  }
}

export function attachReferences(
  map: L.Map,
  store: ReturnType<typeof usePathGuardStore>,
  fallback: () => boolean
) {
  const panes: Record<Reference, { name: string; renderer: L.Canvas }> = {
    boundary: { name: 'osm-base', renderer: L.canvas({ pane: 'osm-base' }) },
    water: { name: 'osm-water', renderer: L.canvas({ pane: 'osm-water' }) },
    waterway: { name: 'osm-water', renderer: L.canvas({ pane: 'osm-water' }) },
    road: { name: 'osm-reference', renderer: L.canvas({ pane: 'osm-reference' }) },
    poi: { name: 'osm-reference', renderer: L.canvas({ pane: 'osm-reference' }) }
  }
  map.createPane('osm-base').style.zIndex = '350'
  map.createPane('osm-water').style.zIndex = '355'
  map.createPane('osm-reference').style.zIndex = '360'
  map.createPane('street-labels').style.zIndex = '370'

  function addRoadLabels(group: L.GeoJSON, z: number) {
    if (z < 11) return
    const placed: L.Point[] = []
    const names = new Set<string>()
    const size = map.getSize()
    const candidates = group
      .getLayers()
      .filter((l): l is L.Polyline => l instanceof L.Polyline && !!l.feature?.properties?.name)
    const minDx = z >= 14 ? 126 : 150
    const minDy = z >= 14 ? 65 : 78
    const maxLabels = z >= 14 ? 26 : 12
    for (const line of candidates.sort((a, b) => {
      const pa = ROAD_PRIORITY[String(a.feature?.properties?.category)] ?? 10
      const pb = ROAD_PRIORITY[String(b.feature?.properties?.category)] ?? 10
      return pa - pb
    })) {
      if (placed.length >= maxLabels) break
      const name = line.feature?.properties?.name
      if (typeof name !== 'string' || name.length > 12 || names.has(name)) continue
      const center = line.getBounds().getCenter()
      const at = map.latLngToContainerPoint(center)
      if (at.x < 90 || at.y < 40 || at.x > size.x - 90 || at.y > size.y - 45) continue
      if (placed.some((p) => Math.abs(p.x - at.x) < minDx && Math.abs(p.y - at.y) < minDy)) continue
      const label = document.createElement('span')
      label.textContent = name
      group.addLayer(
        L.marker(center, {
          interactive: false,
          keyboard: false,
          pane: 'street-labels',
          icon: L.divIcon({
            html: label,
            className: 'street-name',
            iconSize: [140, 20],
            iconAnchor: [70, 10]
          })
        })
      )
      names.add(name)
      placed.push(at)
    }
  }

  function addDistrictLabels(group: L.GeoJSON, z: number) {
    if (z >= 14) return
    if (z <= 10) {
      // 远景时以单标签标示杭州主城四区，避免 4 个区名挤作一团。
      const label = document.createElement('span')
      label.textContent = '杭州市（四区）'
      group.addLayer(
        L.marker([30.255, 120.16], {
          interactive: false,
          keyboard: false,
          pane: 'street-labels',
          icon: L.divIcon({
            html: label,
            className: 'district-name',
            iconSize: [120, 22],
            iconAnchor: [60, 11]
          })
        })
      )
      return
    }
    const centers: Record<string, L.LatLngTuple> = {
      拱墅区: [30.322, 120.145],
      上城区: [30.268, 120.205],
      西湖区: [30.245, 120.095],
      滨江区: [30.195, 120.202]
    }
    for (const [name, coord] of Object.entries(centers)) {
      const label = document.createElement('span')
      label.textContent = name
      group.addLayer(
        L.marker(coord, {
          interactive: false,
          keyboard: false,
          pane: 'street-labels',
          icon: L.divIcon({
            html: label,
            className: 'district-name',
            iconSize: [80, 22],
            iconAnchor: [40, 11]
          })
        })
      )
    }
  }

  function addWaterLabels(group: L.GeoJSON, z: number) {
    if (z < 11 || z >= 15) return
    const placed: L.LatLng[] = []
    const names = new Set<string>()
    const minDeg = z <= 11 ? 0.045 : 0.022
    for (const layer of group.getLayers()) {
      if (!(layer instanceof L.Polygon)) continue
      const name = layer.feature?.properties?.name
      if (typeof name !== 'string' || !name || name.length > 8 || names.has(name)) continue
      const bounds = layer.getBounds()
      const span = Math.max(
        bounds.getEast() - bounds.getWest(),
        bounds.getNorth() - bounds.getSouth()
      )
      if (span < (z <= 11 ? 0.018 : 0.008)) continue
      const center = bounds.getCenter()
      if (
        placed.some(
          (p) => Math.abs(p.lat - center.lat) < minDeg && Math.abs(p.lng - center.lng) < minDeg
        )
      )
        continue
      const label = document.createElement('span')
      label.textContent = name
      group.addLayer(
        L.marker(center, {
          interactive: false,
          keyboard: false,
          pane: 'street-labels',
          icon: L.divIcon({
            html: label,
            className: 'water-name',
            iconSize: [100, 18],
            iconAnchor: [50, 9]
          })
        })
      )
      names.add(name)
      placed.push(center)
      if (placed.length >= 6) break
    }
  }

  const groups = new Map<Reference, L.GeoJSON>()
  const pending = new Map<Reference, AbortController>()
  const drawnSig = new Map<Reference, string>()
  const pendingSwaps = new Map<Reference, { group: L.GeoJSON; sig: string; notifyTruncated: boolean }>()
  let timer: number | undefined
  let isZooming = false
  let zoomEndRaf = 0

  function isMapZoomAnimating(): boolean {
    return isZooming || map.getContainer().classList.contains('leaflet-zoom-anim')
  }

  function applySwap(key: Reference, group: L.GeoJSON, sig: string, notifyTruncated: boolean) {
    groups.get(key)?.remove()
    groups.set(key, group)
    drawnSig.set(key, sig)
    group.addTo(map)
    if (notifyTruncated) store.notify('当前视野要素较多，请放大查看全部细节', 'info')
  }

  function flushPendingSwaps() {
    if (isMapZoomAnimating()) return
    for (const [key, item] of pendingSwaps) {
      applySwap(key, item.group, item.sig, item.notifyTruncated)
    }
    pendingSwaps.clear()
  }

  function removeLayer(key: Reference) {
    pending.get(key)?.abort()
    pending.delete(key)
    pendingSwaps.delete(key)
    groups.get(key)?.remove()
    groups.delete(key)
    drawnSig.delete(key)
  }

  async function draw(key: Reference, query: string, sig: string, z: number, base: boolean) {
    pending.get(key)?.abort()
    const controller = new AbortController()
    pending.set(key, controller)
    try {
      const data = await api.osm(key, query, controller.signal)
      if (controller.signal.aborted) return
      const { name: paneName, renderer } = panes[key]
      const group = L.geoJSON(data, {
        pane: paneName,
        style: (feature) => {
          if (!base) return { ...styles[key], renderer }
          if (key === 'boundary') {
            return {
              renderer,
              color: z <= 13 ? '#8aa1b1' : '#b7c7d2',
              weight: z <= 13 ? 1.8 : 1.1,
              dashArray: z <= 13 ? '6 4' : undefined,
              fillColor: '#f8fafc',
              fillOpacity: z <= 13 ? 0.82 : 0.45
            }
          }
          if (key === 'water') {
            return {
              renderer,
              color: '#93c8df',
              weight: z >= 14 ? 1 : 0.7,
              fillColor: '#bbe0ef',
              fillOpacity: 0.92
            }
          }
          if (key === 'waterway') {
            return {
              renderer,
              color: '#9fd0e5',
              weight: z >= 15 ? 2.2 : z >= 12 ? 1.7 : 1.2,
              opacity: 0.9
            }
          }
          return baseRoadStyle(feature?.properties?.category, z, renderer)
        },
        pointToLayer: (_, ll) =>
          L.circleMarker(ll, {
            ...styles.poi,
            pane: paneName,
            renderer,
            radius: z >= 15 ? 3 : 3.5
          }),
        onEachFeature: (feature, layer) => {
          if (base) return
          const p = feature.properties
          if (!p) return
          const label = document.createElement('span')
          label.textContent =
            key === 'boundary' ? p.district : [p.name, p.category, p.district].filter(Boolean).join(' · ')
          layer.bindTooltip(label, { sticky: true })
        }
      })
      if (base && key === 'road') addRoadLabels(group, z)
      if (base && key === 'boundary') addDistrictLabels(group, z)
      if (base && key === 'water') addWaterLabels(group, z)

      // 数据就绪后再替换旧图层，避免缩放或平移过程中出现白屏闪烁。
      // 缩放动画期间暂存新图层，等 zoomend 结束且移除 leaflet-zoom-anim 后再挂载，杜绝路名/区名从左上角飞入。
      if (isMapZoomAnimating()) {
        pendingSwaps.set(key, { group, sig, notifyTruncated: !base && Boolean(data.truncated) })
      } else {
        pendingSwaps.delete(key)
        applySwap(key, group, sig, !base && Boolean(data.truncated))
      }
    } catch (e) {
      if (!controller.signal.aborted)
        store.notify(e instanceof Error ? e.message : '参考图层加载失败', 'error')
    } finally {
      if (pending.get(key) === controller) pending.delete(key)
    }
  }

  function buildQuery(key: Reference, z: number): string {
    const bucket = zoomBucket(z)
    if (key === 'boundary') {
      return new URLSearchParams({ zoom: String(bucket) }).toString()
    }
    if (bucket <= 11) {
      return new URLSearchParams({
        west: String(HANGZHOU_BOUNDS.west),
        south: String(HANGZHOU_BOUNDS.south),
        east: String(HANGZHOU_BOUNDS.east),
        north: String(HANGZHOU_BOUNDS.north),
        zoom: String(bucket)
      }).toString()
    }
    const raw = map.getBounds()
    const padded = raw.pad(0.08)
    let west = padded.getWest()
    let south = padded.getSouth()
    let east = padded.getEast()
    let north = padded.getNorth()
    // 15 级及以上全量模式保持后端 0.25° 视窗限制，若超宽屏略超则按中心收束。
    if (bucket >= 15) {
      const c = raw.getCenter()
      if (east - west > 0.24) {
        west = c.lng - 0.115
        east = c.lng + 0.115
      }
      if (north - south > 0.24) {
        south = c.lat - 0.115
        north = c.lat + 0.115
      }
    }
    return new URLSearchParams({
      west: west.toFixed(5),
      south: south.toFixed(5),
      east: east.toFixed(5),
      north: north.toFixed(5),
      zoom: String(bucket)
    }).toString()
  }

  function sync() {
    const z = Math.round(map.getZoom())
    const isFallback = fallback()
    for (const key of references) {
      const baseOnly =
        isFallback &&
        !store.layers[key] &&
        (key === 'boundary' || key === 'water' || key === 'waterway' || key === 'road')
      const visible =
        store.dataMode === 'postgres' &&
        (store.layers[key] || baseOnly)

      if (!visible) {
        removeLayer(key)
        continue
      }
      const query = buildQuery(key, z)
      // 区名和水名标注会随 z 变化；包含 base/bucket/z 的签名确保切级重绘，平移低缩放不重复拉取。
      const sig = `${baseOnly ? 'base' : 'overlay'}|${z <= 13 ? z : zoomBucket(z)}|${query}`
      if (drawnSig.get(key) === sig) continue
      void draw(key, query, sig, z, baseOnly)
    }
  }

  function schedule() {
    window.clearTimeout(timer)
    timer = window.setTimeout(sync, 120)
  }

  function onZoomStart() {
    isZooming = true
    if (zoomEndRaf) {
      cancelAnimationFrame(zoomEndRaf)
      zoomEndRaf = 0
    }
  }

  function onZoomEnd() {
    if (zoomEndRaf) cancelAnimationFrame(zoomEndRaf)
    // 等待 Leaflet 完成 _onZoomTransitionEnd 并移除 .leaflet-zoom-anim 类
    zoomEndRaf = requestAnimationFrame(() => {
      zoomEndRaf = 0
      isZooming = false
      flushPendingSwaps()
      schedule()
    })
  }

  const stop = watch(
    () => [fallback(), store.dataMode, store.currentRole, ...references.map((k) => store.layers[k])],
    schedule,
    { immediate: true }
  )
  map.on('zoomstart', onZoomStart)
  map.on('zoomend', onZoomEnd)
  map.on('moveend', schedule)
  map.attributionControl?.addAttribution(
    '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors · ODbL</a>'
  )
  return () => {
    stop()
    window.clearTimeout(timer)
    if (zoomEndRaf) {
      cancelAnimationFrame(zoomEndRaf)
      zoomEndRaf = 0
    }
    map.off('zoomstart', onZoomStart)
    map.off('zoomend', onZoomEnd)
    map.off('moveend', schedule)
    pending.forEach((c) => c.abort())
    pending.clear()
    pendingSwaps.clear()
    groups.forEach((g) => g.remove())
    groups.clear()
    drawnSig.clear()
  }
}
