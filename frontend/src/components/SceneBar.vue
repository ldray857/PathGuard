<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { usePathGuardStore } from '@/stores/pathguard'
import type { WalkerState } from '@/api/client'

const store = usePathGuardStore()
const people = computed(() => store.users.filter(u => u.role==='elder' && u.elder_id))
const family = computed(() => store.currentRole==='family' && people.value.length>1 && !!store.simState?.playback_enabled)
const mode = ref(0)
const modes = ['日常出行','走错路','偏离后停留']
const changed = computed(() => mode.value !== store.simState?.scenario)
const name = (id:number) => people.value.find(p=>p.elder_id===id)?.name
function status(w: WalkerState) {
  if (w.offline) return '断联'
  if (w.status==='idle') return '待出发'
  const label = w.status==='finished'?'结束':w.status==='paused'?'暂停':'行走'
  return label+' '+Math.round(100*w.current_index/(w.total_points-1))+'%'
}
watch([() => store.selectedElderId, () => store.simState?.scenario], () => {
  mode.value = store.simState?.scenario ?? 0
},{immediate:true})
watch(family,(active,_,cleanup)=>{
  if (!active) return
  void store.refreshWalkers()
  const timer = window.setInterval(()=>void store.refreshWalkers(),1000)
  cleanup(()=>window.clearInterval(timer))
},{immediate:true})
</script>

<template>
  <section v-if="family" class="shrink-0 bg-white border-b px-4 py-2 text-xs" aria-label="工作台场景">
    <div class="flex items-center gap-2 overflow-x-auto whitespace-nowrap">
      <button v-for="w in store.walkers" :key="w.elder_id" :disabled="store.switchingScene"
        :aria-pressed="!store.showAll && w.elder_id===store.selectedElderId"
        class="rounded-lg px-3 py-2 border font-semibold"
        :class="w.elder_id===store.selectedElderId?'bg-sky-50 text-zju-800 border-sky-400':'border-slate-200'"
        @click="store.focusPerson(w.elder_id)">
        {{ name(w.elder_id) }} <span class="ml-1 font-normal">{{ status(w) }}</span>
        <b v-if="w.level" class="ml-1 text-rose-700">L{{ w.level }}</b>
      </button>
      <button class="ml-auto rounded-lg px-3 py-2 bg-zju-800 text-white" :disabled="store.switchingScene" @click="store.controlGroup('start')">全部运行</button>
      <button class="rounded-lg px-3 py-2 bg-slate-100" :disabled="store.switchingScene" @click="store.controlGroup('pause')">全部暂停</button>
      <button class="rounded-lg px-3 py-2 bg-slate-100" @click="store.showAll ? store.requestFitCore() : store.showAll=true">{{ store.showAll?'返回单人':'实库总览' }}</button>
    </div>
    <div class="mt-2 flex items-center gap-2 overflow-x-auto whitespace-nowrap">
      <strong>{{ name(store.selectedElderId) }} · {{ store.overview?.elder.community }}</strong>
      <template v-if="store.selectedElderId!==1">
        <select v-model="mode" aria-label="选择场景" class="rounded-lg border bg-slate-50 p-1">
          <option v-for="(m,i) in modes" :key="m" :value="i">{{ m }}</option>
        </select>
        <button v-if="changed" :disabled="store.switchingScene" class="rounded-lg bg-zju-800 text-white px-2 py-1"
          @click="store.chooseScene(store.selectedElderId,mode)">载入场景</button>
      </template>
      <span v-else>原样例 · 临水告警</span>
      <span v-if="changed" class="text-amber-800">更换场景仅重置该老人的轨迹、告警和任务</span>
      <span v-else class="text-slate-500">点击姓名查看个人行程，底部时间轴仅控制当前老人</span>
    </div>
  </section>
</template>
