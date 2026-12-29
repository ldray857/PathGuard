import L from 'leaflet'
import { watch } from 'vue'
import { api } from '@/api/client'
import type { usePathGuardStore } from '@/stores/pathguard'

export const references = ['boundary', 'water', 'waterway', 'road', 'poi'] as const
export type Reference = typeof references[number]
export const districtViews = {
  拱墅区: [30.308495,120.132773],
  上城区: [30.249,120.173],
  西湖区: [30.261,120.123],
  滨江区: [30.208,120.211]
} satisfies Record<string, L.LatLngTuple>

const styles: Record<Reference,L.PathOptions> = {
  boundary:{color:'#6d28d9',weight:2,dashArray:'8 5',fill:false},
  water:{color:'#0284c7',weight:1.2,fillOpacity:0.34},
  waterway:{color:'#0369a1',weight:1.7,dashArray:'4 3'},
  road:{color:'#b45309',weight:1.4,opacity:0.48},
  poi:{color:'#fff',weight:1,fillColor:'#047857',fillOpacity:0.92}
}

export function attachReferences(map:L.Map, store:ReturnType<typeof usePathGuardStore>) {
  const pane='osm-reference'
  map.createPane(pane).style.zIndex='360'
  const renderer=L.canvas({pane})
  const groups=new Map<Reference,L.GeoJSON>()
  const pending=new Map<Reference,AbortController>()
  let timer:number|undefined
  let lastBounds=''
  async function draw(key:Reference,bounds:string) {
    const controller=new AbortController()
    pending.set(key,controller)
    try {
      const data=await api.osm(key, key==='boundary'?'':bounds, controller.signal)
      if(controller.signal.aborted) return
      const group=L.geoJSON(data,{
        pane,
        style:()=>({...styles[key],renderer}),
        pointToLayer:(_,ll)=>L.circleMarker(ll,{...styles.poi,pane,renderer,radius:3}),
        onEachFeature:(feature,layer)=>{
          const p=feature.properties
          const label=document.createElement('span')
          label.textContent=key==='boundary'?p.district:[p.name,p.category,p.district].filter(Boolean).join(' · ')
          layer.bindTooltip(label,{sticky:true})
        }
      })
      groups.set(key,group)
      group.addTo(map)
      if(data.truncated) store.notify('当前视野要素较多，请放大查看全部细节','info')
    } catch(e) {
      if(!controller.signal.aborted) store.notify(e instanceof Error?e.message:'参考图层加载失败','error')
    } finally {
      if(pending.get(key)===controller) pending.delete(key)
    }
  }
  function sync() {
    const b=map.getBounds()
    const query=new URLSearchParams({west:String(b.getWest()),south:String(b.getSouth()),east:String(b.getEast()),north:String(b.getNorth())}).toString()
    const detailed=map.getZoom()>=15 && b.getEast()-b.getWest()<0.25
    for(const key of references) {
      const visible=store.dataMode==='postgres' && store.layers[key] && (key==='boundary'||detailed)
      if(!visible || (key!=='boundary' && query!==lastBounds)) {
        pending.get(key)?.abort()
        pending.delete(key)
        groups.get(key)?.remove()
        groups.delete(key)
      }
      if(visible && !groups.has(key) && !pending.has(key)) void draw(key,query)
    }
    lastBounds=query
  }
  function schedule() {
    window.clearTimeout(timer)
    timer=window.setTimeout(sync,150)
  }
  const stop=watch(()=>[store.dataMode,...references.map(k=>store.layers[k])],schedule,{immediate:true})
  map.on('moveend',schedule)
  map.attributionControl.addAttribution('<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors · ODbL</a>')
  return ()=>{
    stop()
    window.clearTimeout(timer)
    map.off('moveend',schedule)
    pending.forEach(c=>c.abort())
  }
}
