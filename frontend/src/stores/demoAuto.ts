import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/api/client'
import { usePathGuardStore } from './pathguard'

export type AutoDemoMode = 'idle' | 'single' | 'fleet'

export interface AutoStage {
  label: string
  detail: string
  index: number
  total: number
}

export const useDemoAutoStore = defineStore('demoAuto', () => {
  const store = usePathGuardStore()

  const mode = ref<AutoDemoMode>('idle')
  const paused = ref(false)
  const targetElderId = ref<number | null>(null)
  const stageIndex = ref(0)
  const stageTotal = ref(0)
  const stageLabel = ref('')
  const stageDetail = ref('')
  const runId = { value: 0 }

  const isRunning = computed(() => mode.value !== 'idle')
  const currentStage = computed<AutoStage | null>(() =>
    mode.value === 'idle'
      ? null
      : {
          label: stageLabel.value,
          detail: stageDetail.value,
          index: stageIndex.value,
          total: stageTotal.value
        }
  )

  function setStage(index: number, total: number, label: string, detail: string) {
    stageIndex.value = index
    stageTotal.value = total
    stageLabel.value = label
    stageDetail.value = detail
  }

  async function sleep(ms: number, id: number, actorId: number): Promise<boolean> {
    const step = 200
    let elapsed = 0
    while (elapsed < ms) {
      if (id !== runId.value || store.currentUserId !== actorId) return false
      if (!paused.value) {
        elapsed += step
      }
      await new Promise((r) => window.setTimeout(r, step))
    }
    return id === runId.value && store.currentUserId === actorId
  }

  function stop() {
    runId.value += 1
    mode.value = 'idle'
    paused.value = false
    targetElderId.value = null
    stageIndex.value = 0
    stageTotal.value = 0
    stageLabel.value = ''
    stageDetail.value = ''
  }

  function togglePause() {
    if (mode.value === 'idle') return
    paused.value = !paused.value
  }

  /**
   * 单老人多场景自动演示：
   * 1. 日常出行
   * 2. 走错路并触发普通求助（网格员赶往汇合 -> 护送回家）
   * 3. 切换场景并触发 SOS（网格员汇合 -> 打车送往最近综合/中医院）
   */
  async function startSingleSequence(elderId?: number) {
    stop()
    const id = ++runId.value
    const actorId = store.currentUserId
    const eid = elderId ?? store.selectedElderId
    targetElderId.value = eid
    mode.value = 'single'
    paused.value = false
    store.showAll = false

    const stillActive = () => id === runId.value && store.currentUserId === actorId

    try {
      setStage(1, 3, '日常出行', '沿着常走路线正常行驶，周边 5km 网格员沿路网巡逻')
      const ok1 = await store.chooseScene(eid, 0)
      if (!stillActive()) return
      if (!ok1) {
        stop()
        return
      }
      await store.controlSim('start', { speed: 30 })
      if (!stillActive()) return
      void store.refreshNearbyWorkers(true)
      if (!(await sleep(5500, id, actorId))) {
        if (id === runId.value) stop()
        return
      }

      setStage(2, 3, '走错路 · 普通求助', '偏离日常路线后发起普通求助，网格员赶往并护送回家')
      const ok2 = await store.chooseScene(eid, 1)
      if (!stillActive()) return
      if (!ok2) {
        stop()
        return
      }
      const devIndex = Math.max(8, (store.simState?.first_deviation ?? 12) + 4)
      await store.controlSim('seek', { index: devIndex })
      if (!stillActive()) return
      await store.injectEvent('assist')
      if (!stillActive()) return
      await store.controlSim('start', { speed: 30 })
      if (!(await sleep(11000, id, actorId))) {
        if (id === runId.value) stop()
        return
      }

      setStage(3, 3, 'SOS 紧急送医', '触发 SOS 求助，网格员汇合后打车前往最近综合/中医院')
      const ok3 = await store.chooseScene(eid, 2)
      if (!stillActive()) return
      if (!ok3) {
        stop()
        return
      }
      const stayIndex = Math.max(10, Math.min((store.simState?.total_points ?? 40) - 8, 28))
      await store.controlSim('seek', { index: stayIndex })
      if (!stillActive()) return
      await store.injectEvent('sos')
      if (!stillActive()) return
      await store.controlSim('start', { speed: 30 })
      if (!(await sleep(12000, id, actorId))) {
        if (id === runId.value) stop()
        return
      }

      if (stillActive()) {
        store.notify('单老人自动演示已完成', 'success')
        stop()
      }
    } catch (e) {
      if (id === runId.value) {
        if (store.currentUserId === actorId) {
          store.notify(e instanceof Error ? e.message : '自动演示中断', 'error')
        }
        stop()
      }
    }
  }

  /**
   * 四人并发演示（调用后端 demo-all，保持家属 RLS 严格隔离）：
   * 管理员视角可直接看到全部 4 位老人同步运行。
   */
  async function startFleetConcurrent() {
    stop()
    const id = ++runId.value
    const actorId = store.currentUserId
    mode.value = 'fleet'
    paused.value = false
    setStage(1, 2, '启动四人并发', '为四位老人分配日常、走错路、停留、徘徊四种场景并启动')

    try {
      const res = await api.simulationDemoAll({ action: 'start', speed: 25, mixed: true })
      if (id !== runId.value || store.currentUserId !== actorId) {
        if (id === runId.value) stop()
        return
      }
      if (store.currentRole === 'admin') {
        store.showAll = true
      }
      await store.refreshWalkersSummary()
      if (id !== runId.value || store.currentUserId !== actorId) return
      await store.refreshWalkers()
      await store.refreshDynamicData(true)
      void store.refreshNearbyWorkers(true)
      if (id !== runId.value || store.currentUserId !== actorId) return
      setStage(2, 2, '四人并发运行中', '4 位老人同步回放，网格员沿实际陆地路网巡逻')
      store.notify(res.message || '四人并发演示已启动', 'success')
    } catch (e) {
      if (id === runId.value) {
        if (store.currentUserId === actorId) {
          store.notify(e instanceof Error ? e.message : '四人并发启动失败', 'error')
        }
        stop()
      }
    }
  }

  async function pauseFleet() {
    stop()
    try {
      await api.simulationDemoAll({ action: 'pause' })
      await store.refreshWalkersSummary()
      await store.refreshDynamicData(true)
      store.notify('已暂停全部演示行程', 'info')
    } catch (e) {
      store.notify(e instanceof Error ? e.message : '暂停失败', 'error')
    }
  }

  return {
    mode,
    paused,
    targetElderId,
    isRunning,
    currentStage,
    startSingleSequence,
    startFleetConcurrent,
    pauseFleet,
    togglePause,
    stop
  }
})
