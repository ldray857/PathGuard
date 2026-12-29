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

const styles: Record<Reference, L.PathOptions> = {
  boundary: { color: '#6d28d9', weight: 2, dashArray: '8 5', fill: false },
  water: { color: '#0284c7', weight: 1.2, fillOpacity: 0.34 },
  waterway: { color: '#0369a1', weight: 1.7, dashArray: '4 3' },
  road: { color: '#b45309', weight: 1.4, opacity: 0.48 },
  poi: { color: '#fff', weight: 1, fillColor: '#047857', fillOpacity: 0.92 }
}

export function attachReferences(
  map: L.Map,
  store: ReturnType<typeof usePathGuardStore>,
  fallback: () => boolean
) {
  const pane = 'osm-reference'
  map.createPane(pane).style.zIndex = '360'
  const renderer = L.canvas({ pane })
  map.createPane('street-labels').style.zIndex = '370'
  function addLabels(group: L.GeoJSON) {
    const placed: L.Point[] = []
    const names = new Set<string>()
    const size = map.getSize()
    const candidates = group
      .getLayers()
      .filter((l): l is L.Polyline => l instanceof L.Polyline && !!l.feature?.properties?.name)
    const priority = (line: L.Polyline) =>
      ['trunk', 'primary', 'secondary', 'tertiary'].indexOf(line.feature?.properties.category)
    for (const line of candidates.sort(
      (a, b) => (priority(a) < 0 ? 10 : priority(a)) - (priority(b) < 0 ? 10 : priority(b))
    )) {
      const name = line.feature?.properties.name
      if (typeof name !== 'string' || name.length > 12 || names.has(name)) continue
      const center = line.getBounds().getCenter()
      const at = map.latLngToContainerPoint(center)
      if (at.x < 50 || at.y < 25 || at.x > size.x - 50 || at.y > size.y - 35) continue
      if (placed.some((p) => Math.abs(p.x - at.x) < 126 && Math.abs(p.y - at.y) < 65)) continue
      const label = document.createElement('span')
      label.textContent = name
      group.addLayer(
        L.marker(center, {
          interactive: false,
          keyboard: false,
          pane: 'street-labels',
          icon: L.divIcon({ html: label, className: 'street-name', iconSize: [140, 20] })
        })
      )
      names.add(name)
      placed.push(at)
    }
  }
  const groups = new Map<Reference, L.GeoJSON>()
  const pending = new Map<Reference, AbortController>()
  let timer: number | undefined
  let previousMode = ''
  let lastBounds = ''
  async function draw(key: Reference, bounds: string) {
    const base = fallback() && !store.layers[key]
    const controller = new AbortController()
    pending.set(key, controller)
    try {
      const data = await api.osm(key, key === 'boundary' ? '' : bounds, controller.signal)
      if (controller.signal.aborted) return
      const group = L.geoJSON(data, {
        pane,
        style: (feature) => {
          if (!base) return { ...styles[key], renderer }
          if (key === 'boundary') return { renderer, color: '#9aafba', weight: 1.5, fillOpacity: 0.08 }
          if (key === 'water')
            return { renderer, color: '#acd7e8', weight: 1, fillColor: '#bce1ef', fillOpacity: 0.9 }
          const major = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary'].includes(
            feature?.properties?.category
          )
          return { renderer, color: major ? '#c4ced6' : '#d7dfe5', weight: major ? 4 : 1.8, opacity: 0.96 }
        },
        pointToLayer: (_, ll) => L.circleMarker(ll, { ...styles.poi, pane, renderer, radius: 3 }),
        onEachFeature: (feature, layer) => {
          if (base) return
          const p = feature.properties
          const label = document.createElement('span')
          label.textContent =
            key === 'boundary' ? p.district : [p.name, p.category, p.district].filter(Boolean).join(' · ')
          layer.bindTooltip(label, { sticky: true })
        }
      })
      groups.set(key, group)
      group.addTo(map)
      if (base && key === 'road') addLabels(group)
      if (!base && data.truncated) store.notify('当前视野要素较多，请放大查看全部细节', 'info')
    } catch (e) {
      if (!controller.signal.aborted)
        store.notify(e instanceof Error ? e.message : '参考图层加载失败', 'error')
    } finally {
      if (pending.get(key) === controller) pending.delete(key)
    }
  }
  function sync() {
    const b = map.getBounds()
    const query = new URLSearchParams({
      west: String(b.getWest()),
      south: String(b.getSouth()),
      east: String(b.getEast()),
      north: String(b.getNorth())
    }).toString()

    const detailed =
      map.getZoom() >= (fallback() ? 14 : 15) &&
      b.getEast() - b.getWest() < 0.25 &&
      b.getNorth() - b.getSouth() < 0.25
    const mode = [fallback(), detailed, store.layers.boundary, store.layers.road, store.layers.water].join()
    for (const key of references) {
      const visible =
        store.currentRole !== 'doctor' &&
        store.dataMode === 'postgres' &&
        (store.layers[key] ||
          (fallback() && (detailed ? key === 'road' || key === 'water' : key === 'boundary'))) &&
        (key === 'boundary' || detailed)
      if (!visible || mode !== previousMode || (key !== 'boundary' && query !== lastBounds)) {
        pending.get(key)?.abort()
        pending.delete(key)
        groups.get(key)?.remove()
        groups.delete(key)
      }
      if (visible && !groups.has(key) && !pending.has(key)) void draw(key, query)
    }
    previousMode = mode
    lastBounds = query
  }
  function schedule() {
    window.clearTimeout(timer)
    timer = window.setTimeout(sync, 150)
  }
  const stop = watch(
    () => [fallback(), store.dataMode, store.currentRole, ...references.map((k) => store.layers[k])],
    schedule,
    { immediate: true }
  )
  map.on('moveend', schedule)
  map.attributionControl.addAttribution(
    '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors · ODbL</a>'
  )
  return () => {
    stop()
    window.clearTimeout(timer)
    map.off('moveend', schedule)
    pending.forEach((c) => c.abort())
  }
}
