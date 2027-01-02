import { defineStore } from 'pinia'
import { computed, ref, shallowRef, watch } from 'vue'
import { useIntervalFn } from '@vueuse/core'
import { toast } from 'vue-sonner'
import { ApiError, api, setApiUserId, type WalkerState } from '@/api/client'
import { PathGuardSseClient } from '@/api/sse'
import { usePreferencesStore } from './preferences'
import type {
  AlertHistoryItem,
  AlertItem,
  AppUser,
  AssistTask,
  CareAccessRecord,
  ConcurrentAcceptDemoResponse,
  DataMode,
  ElderInfo,
  ElderOverview,
  HealthEvent,
  HospitalPoi,
  InjectionType,
  MapLayersResponse,
  NearbyWorker,
  RescueState,
  SimulationState,
  TracksResponse,
  UserPermissions,
  WalkerSummaryItem,
  WorkerDutyState
} from '@/types/api'

export type BasemapId = 'local_light' | 'osm' | 'osm_hot' | 'esri_imagery'
export type MapPopoverKey = 'layers' | 'compare' | 'simulate' | 'legend' | null
export type ModalKey =
  | null
  | 'alerts'
  | 'tasks'
  | 'health'
  | 'corridors'
  | 'places'
  | 'access'
  | 'duty'
  | 'spatial'
  | 'devices'
  | 'users'
  | 'fleet'
  | 'compare'
  | 'settings'

export interface LayerVisibility {
  road: boolean
  poi: boolean
  boundary: boolean
  water: boolean
  waterway: boolean
  corridor: boolean
  circularFence: boolean
  familiarPlaces: boolean
  dangerZones: boolean
  walkways: boolean
  tracks: boolean
  workers: boolean
  guidance: boolean
  nearbyWorkers: boolean
  nearbyRadius: boolean
  hospitals: boolean
}

export interface ToastMessage {
  id: number
  kind: 'info' | 'success' | 'warning' | 'error'
  text: string
}

const FALLBACK_USERS: AppUser[] = [
  { user_id: 202, name: '陈奶奶家属', role: 'family', community: '拱墅区', elder_id: 2, switchable: true },
  { user_id: 203, name: '李爷爷家属', role: 'family', community: '上城区', elder_id: 3, switchable: true },
  { user_id: 204, name: '周奶奶家属', role: 'family', community: '西湖区', elder_id: 4, switchable: true },
  { user_id: 205, name: '吴爷爷家属', role: 'family', community: '滨江区', elder_id: 5, switchable: true },
  { user_id: 102, name: '陈奶奶', role: 'elder', community: '拱墅区', elder_id: 2, switchable: true },
  { user_id: 103, name: '李爷爷', role: 'elder', community: '上城区', elder_id: 3, switchable: true },
  { user_id: 104, name: '周奶奶', role: 'elder', community: '西湖区', elder_id: 4, switchable: true },
  { user_id: 105, name: '吴爷爷', role: 'elder', community: '滨江区', elder_id: 5, switchable: true },
  { user_id: 501, name: '系统管理员', role: 'admin', community: '杭州市', switchable: true }
]

const EMPTY_PERMISSIONS: UserPermissions = {
  can_view_location: false,
  can_view_tracks: false,
  can_view_health: false,
  can_confirm_safe: false,
  can_manage_access: false,
  can_request_assist: false
}

export const usePathGuardStore = defineStore('pathguard', () => {
  const highlightedCorridor = ref<number | null>(null)
  const drawPolygon = ref(false)
  const drawing = ref<[number, number][]>([])
  const followActiveAlert = ref(true)
  const initialized = ref(false)
  const loading = ref(false)
  const backendError = ref<string | null>(null)
  const dataMode = ref<DataMode>('mock')
  const sseState = ref<'connecting' | 'open' | 'reconnecting' | 'closed'>('closed')

  const users = ref<AppUser[]>(FALLBACK_USERS)
  const currentUserId = ref(202)
  const currentUser = ref<AppUser>(FALLBACK_USERS[0])
  const permissions = ref<UserPermissions>({ ...EMPTY_PERMISSIONS })

  const elders = ref<ElderInfo[]>([])
  const selectedElderId = ref<number>(2)
  const walkers = shallowRef<WalkerState[]>([])
  const walkersSummary = shallowRef<WalkerSummaryItem[]>([])
  const workerDuty = ref<WorkerDutyState | null>(null)
  const totalHospitalCount = ref<number>(104)
  const showAll = ref(false)
  let fleetVersion = 0
  async function refreshWalkers() {
    const version = ++fleetVersion
    if (currentRole.value === 'admin') {
      try {
        const [rows, summary] = await Promise.all([
          dataMode.value === 'postgres' ? api.walkers().catch(() => [] as WalkerState[]) : Promise.resolve([] as WalkerState[]),
          api.adminEldersOverview().catch(() => [] as WalkerSummaryItem[])
        ])
        if (version === fleetVersion) {
          walkers.value = rows
          walkersSummary.value = summary
        }
      } catch {
        if (version === fleetVersion) walkers.value = []
      }
      return
    }
    if (dataMode.value !== 'postgres' || currentRole.value !== 'family') return
    try {
      const [rows, summary] = await Promise.all([
        api.walkers().catch(() => [] as WalkerState[]),
        api.walkersSummary().catch(() => [] as WalkerSummaryItem[])
      ])
      if (version === fleetVersion) {
        walkers.value = rows
        if (summary.length) walkersSummary.value = summary
      }
    } catch {
      if (version === fleetVersion) walkers.value = []
    }
  }

  async function refreshWalkersSummary() {
    const requested = session
    try {
      const rows =
        currentRole.value === 'admin' ? await api.adminEldersOverview() : await api.walkersSummary()
      if (requested === session && Array.isArray(rows)) walkersSummary.value = rows
    } catch {
      // keep previous summary
    }
  }

  const overview = shallowRef<ElderOverview | null>(null)
  const sampleLine = shallowRef<GeoJSON.LineString | null>(null)
  const tracks = shallowRef<TracksResponse | null>(null)
  const mapLayers = shallowRef<MapLayersResponse | null>(null)

  const alerts = ref<AlertItem[]>([])
  const selectedAlertId = ref<number | null>(null)
  const alertHistory = ref<AlertHistoryItem[]>([])

  const tasks = ref<AssistTask[]>([])
  const concurrentDemoResult = ref<ConcurrentAcceptDemoResponse | null>(null)
  const accessList = ref<CareAccessRecord[]>([])
  const healthEvents = ref<HealthEvent[]>([])

  const simState = ref<SimulationState | null>(null)
  const rescue = computed<RescueState | null>(
    () => simState.value?.rescue ?? overview.value?.rescue ?? null
  )

  // Nearby 5km dynamic grid workers (1s live push / refresh cadence)
  const nearbyWorkers = shallowRef<NearbyWorker[]>([])
  const nearbyRadiusM = ref(5000)
  const nearbyComputedAt = ref<string | null>(null)
  const nearbySecondsLeft = ref(1)
  const nearbyElderAnchor = ref<[number, number] | null>(null)
  const nearbyLoading = ref(false)
  let nearbyVersion = 0
  let lastWorkersSseAt = 0

  // Hangzhou hospital POIs (shown at zoom >= 13)
  const hospitals = shallowRef<HospitalPoi[]>([])
  const hospitalLoading = ref(false)
  let hospitalAbort: AbortController | null = null

  // Modal & Demo panel coordination
  const activeModal = ref<ModalKey>(null)
  const demoPanelOpen = ref(false)
  const modalPickingHint = ref('')

  function openModal(key: Exclude<ModalKey, null>) {
    activeModal.value = key
    demoPanelOpen.value = false
    activeMapPopover.value = null
  }

  function closeModal() {
    activeModal.value = null
    pickPlaceMode.value = false
    drawPolygon.value = false
    modalPickingHint.value = ''
  }

  // Permission flags for explicit UI explanation
  const tracksDeniedReason = ref<string | null>(null)
  const healthDeniedReason = ref<string | null>(null)
  const accessDeniedReason = ref<string | null>(null)
  const alertsDeniedReason = ref<string | null>(null)

  // UI state
  const prefs = usePreferencesStore()
  const activeMapPopover = ref<MapPopoverKey>(null)
  const focusElderSeq = ref(0)
  const fitCoreSeq = ref(0)
  const basemap = computed<BasemapId>({
    get: () => prefs.basemap || 'local_light',
    set: (v) => {
      prefs.basemap = v
    }
  })
  const referenceView = ref<{ point: [number, number] | null } | null>(null)
  const layers = ref<LayerVisibility>({
    road: false,
    poi: false,
    boundary: false,
    water: false,
    waterway: false,
    corridor: true,
    circularFence: false,
    familiarPlaces: false,
    dangerZones: true,
    walkways: false,
    tracks: true,
    workers: false,
    guidance: true,
    nearbyWorkers: true,
    nearbyRadius: true,
    hospitals: true
  })

  function toggleMapPopover(key: Exclude<MapPopoverKey, null>) {
    activeMapPopover.value = activeMapPopover.value === key ? null : key
  }

  function closeMapPopover() {
    activeMapPopover.value = null
  }

  function requestFocusElder() {
    showAll.value = false
    focusElderSeq.value += 1
  }

  function requestFitCore() {
    showAll.value = false
    fitCoreSeq.value += 1
  }

  // Map pick mode for adding a familiar place
  const pickPlaceMode = ref(false)
  const pickedCoord = ref<{ lon: number; lat: number } | null>(null)

  // Notifications & accessibility live region
  const toasts = ref<ToastMessage[]>([])
  const liveAnnouncement = ref('')
  let nextToastId = 1

  // SSE management + throttled refresh
  let replayTrip: number | undefined
  let session = 0
  let switchVersion = 0
  let refreshVersion = 0
  let simStateSeq = 0
  let lastPauseRequestedAt = 0

  function invalidatePrivateData() {
    session++
    if (refreshTimer !== null) {
      window.clearTimeout(refreshTimer)
      refreshTimer = null
    }
    toast.dismiss()
    toasts.value = []
    liveAnnouncement.value = ''
    followActiveAlert.value = true
    highlightedCorridor.value = null
    drawing.value = []
    pickedCoord.value = null
    workerDuty.value = null
    pickPlaceMode.value = false
    fleetVersion++
    walkers.value = []
    showAll.value = false
    refreshVersion++
    overview.value = null
    sampleLine.value = null
    tracks.value = null
    tasks.value = []
    simState.value = null
    alerts.value = []
    alertHistory.value = []
    selectedAlertId.value = null
    healthEvents.value = []
    accessList.value = []
    permissions.value = { ...EMPTY_PERMISSIONS }
    concurrentDemoResult.value = null
    tracksDeniedReason.value = null
    healthDeniedReason.value = null
    accessDeniedReason.value = null
    alertsDeniedReason.value = null
    nearbyVersion++
    nearbyWorkers.value = []
    nearbyComputedAt.value = null
    nearbyElderAnchor.value = null
    nearbySecondsLeft.value = 1
    nearbyLoading.value = false
    lastWorkersSseAt = 0
  }

  let refreshTimer: number | null = null
  let refreshingTick = false
  let reloadTrack = true
  const sseClient = new PathGuardSseClient({
    onEvent: (eventName, payload) => handleSseEvent(eventName, payload),
    onStateChange: (state) => {
      if (state === 'open' && sseState.value === 'reconnecting' && initialized.value) {
        void loadAllForCurrentUser()
      }
      sseState.value = state
    }
  })

  function notify(text: string, kind: ToastMessage['kind'] = 'info') {
    const id = nextToastId++
    toasts.value = [...toasts.value.slice(-3), { id, kind, text }]
    liveAnnouncement.value = text
    if (kind === 'success') toast.success(text)
    else if (kind === 'warning') toast.warning(text)
    else if (kind === 'error') toast.error(text)
    else toast.info(text)
    window.setTimeout(() => {
      toasts.value = toasts.value.filter((t) => t.id !== id)
    }, 4200)
  }

  function dismissToast(id: number) {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }

  const currentRole = computed(() => currentUser.value?.role ?? 'family')

  const activeAlert = computed<AlertItem | null>(() => {
    if (overview.value?.active_alert && overview.value.active_alert.status !== 'closed') {
      return overview.value.active_alert
    }
    const found = alerts.value.find((a) => a.status !== 'closed')
    return found ?? null
  })

  const acceptedTaskWithGuidance = computed<AssistTask | null>(() => {
    const fromList = tasks.value.find(
      (t) => !t.end_time && t.assignee_id !== null && (t.guidance || t.elder_latest)
    )
    if (fromList) return fromList
    const fromOverview = overview.value?.active_task
    if (fromOverview && !fromOverview.end_time && (fromOverview.guidance || fromOverview.elder_latest)) {
      return fromOverview
    }
    return null
  })

  const canSeeElderLocation = computed(() => {
    if (currentRole.value === 'admin') return false
    if (currentRole.value === 'worker') {
      return Boolean(acceptedTaskWithGuidance.value?.elder_latest?.geom)
    }
    return Boolean(overview.value?.permissions?.can_view_location && overview.value?.latest_state)
  })

  const effectiveLatestState = computed(() => {
    if (currentRole.value === 'worker') {
      return acceptedTaskWithGuidance.value?.elder_latest ?? null
    }
    if (currentRole.value === 'admin') {
      return null
    }
    return overview.value?.latest_state ?? null
  })

  async function refreshNearbyWorkers(force = false) {
    const elderId = selectedElderId.value
    if (!initialized.value && !elders.value.length) return
    if (!elderId || !elders.value.length) return
    if (currentRole.value === 'admin') return
    if (currentRole.value === 'family' && overview.value !== null && !overview.value.permissions?.can_view_location) {
      return
    }
    const version = ++nearbyVersion
    nearbyLoading.value = true
    try {
      const res = await api.nearbyWorkers(elderId, nearbyRadiusM.value, force)
      if (version !== nearbyVersion) return
      nearbyWorkers.value = Array.isArray(res.workers) ? res.workers : []
      nearbyComputedAt.value = res.computed_at ?? new Date().toISOString()
      nearbySecondsLeft.value = Math.max(
        1,
        Math.min(1, Math.round(res.next_refresh_seconds ?? res.refresh_interval_seconds ?? 1))
      )
      if (res.elder_lon != null && res.elder_lat != null) {
        nearbyElderAnchor.value = [res.elder_lon, res.elder_lat]
      }
    } catch (err) {
      if (version === nearbyVersion) {
        if (err instanceof ApiError && err.status === 403) {
          nearbyWorkers.value = []
          nearbyComputedAt.value = null
          nearbyElderAnchor.value = null
        }
        nearbySecondsLeft.value = 1
      }
    } finally {
      if (version === nearbyVersion) nearbyLoading.value = false
    }
  }

  async function fetchHospitals(bbox: string, zoom: number) {
    if (zoom < 13) {
      hospitalAbort?.abort()
      hospitalAbort = null
      hospitals.value = []
      return
    }
    hospitalAbort?.abort()
    const controller = new AbortController()
    hospitalAbort = controller
    hospitalLoading.value = true
    try {
      const res = await api.hospitals(bbox, zoom, controller.signal)
      if (controller.signal.aborted) return
      const list: HospitalPoi[] = (res.features ?? [])
        .filter((f) => f.geometry?.type === 'Point' && Array.isArray(f.geometry.coordinates))
        .map((f) => ({
          ...f.properties,
          id: String(f.properties?.id ?? ''),
          name: String(f.properties?.name ?? '医院'),
          lon: f.geometry.coordinates[0],
          lat: f.geometry.coordinates[1]
        }))
      hospitals.value = list
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return
    } finally {
      if (hospitalAbort === controller) {
        hospitalAbort = null
        hospitalLoading.value = false
      }
    }
  }

  // 1-second refresh for nearby 5km workers only while playback is running (fallback when SSE workers stream is idle)
  useIntervalFn(() => {
    if (!initialized.value || document.hidden) return
    if (!elders.value.length || currentRole.value === 'admin') return
    if (currentRole.value === 'family' && !permissions.value.can_view_location) return
    if (simState.value?.status !== 'running') return
    if (Date.now() - lastWorkersSseAt < 2200) {
      nearbySecondsLeft.value = 1
      return
    }
    if (!nearbyLoading.value) {
      nearbySecondsLeft.value = 1
      void refreshNearbyWorkers(true)
    }
  }, 1000)

  // Escalation notification via vue-sonner when active alert level rises
  watch(
    () => [activeAlert.value?.alert_id, activeAlert.value?.level] as const,
    ([nextId, nextLevel], [prevId, prevLevel]) => {
      if (!initialized.value || !nextId || !nextLevel) return
      if (nextId === prevId && nextLevel === prevLevel) return
      if (prevId && nextId === prevId && prevLevel && nextLevel <= prevLevel) return
      const elderName = overview.value?.elder?.name ?? '老人'
      if (nextLevel === 3) {
        toast.error(`三级紧急告警：${elderName}`, { description: '请尽快联系老人或呼叫社区协助' })
      } else if (nextLevel === 2) {
        toast.warning(`二级警示：${elderName}`, { description: '请查看滞留、徘徊或风险区告警详情' })
      } else if (nextLevel === 1) {
        toast.warning(`一级提醒：${elderName}`, { description: '已偏离日常出行路线' })
      }
    }
  )

  let timelineDirty = true
  function scheduleRefresh(delayMs = 220) {
    if (refreshTimer !== null) return
    refreshTimer = window.setTimeout(async () => {
      refreshTimer = null
      if (refreshingTick) {
        scheduleRefresh(delayMs)
        return
      }
      refreshingTick = true
      try {
        await refreshDynamicData()
      } finally {
        refreshingTick = false
      }
    }, delayMs)
  }

  const switchingScene = ref(false)
  async function syncScene(state: SimulationState) {
    if (!state.elder_id) return
    invalidatePrivateData()
    const targetSession = session
    mapLayers.value = null
    pickedCoord.value = null
    pickPlaceMode.value = false
    activeMapPopover.value = null
    selectedElderId.value = state.elder_id
    simState.value = state
    await loadAllForCurrentUser()
    if (session !== targetSession) return
    await refreshWalkers()
    if (session !== targetSession) return
    fitCoreSeq.value++
  }

  async function focusPerson(person: number) {
    if (switchingScene.value) return
    switchingScene.value = true
    try {
      invalidatePrivateData()
      selectedElderId.value = person
      await loadAllForCurrentUser()
      fitCoreSeq.value++
    } catch {
      notify('读取对象数据失败', 'error')
    } finally {
      switchingScene.value = false
    }
  }

  async function controlGroup(action: 'start' | 'pause') {
    switchingScene.value = true
    const actor = session
    try {
      await refreshWalkers()
      if (actor !== session) return
      const targets = walkers.value.filter((w) =>
        action === 'start'
          ? !w.offline && w.status !== 'running' && w.status !== 'finished'
          : w.status === 'running'
      )
      if (!targets.length) {
        notify(
          action === 'start' ? '没有待播放的在线行程，已结束的行程可单独重播' : '没有正在运行的行程',
          'info'
        )
        return
      }
      const results = await Promise.allSettled(
        targets.map((w) => api.simulationControl({ action, elder_id: w.elder_id }))
      )
      if (actor !== session) return
      await refreshWalkers()
      if (actor !== session) return
      if (results.some((r) => r.status === 'rejected'))
        notify('部分行程控制失败，请检查授权和设备状态', 'error')
      if (action === 'start' && currentRole.value === 'family') showAll.value = true
      await refreshDynamicData(true)
    } finally {
      switchingScene.value = false
    }
  }

  async function chooseScene(elder_id: number, scenario: number) {
    if (switchingScene.value) return false
    switchingScene.value = true
    const actor = currentUserId.value
    try {
      const state = await api.simulationControl({ action: 'scene', elder_id, scenario })
      if (actor !== currentUserId.value) return false
      await syncScene(state)
      return true
    } catch (e) {
      notify(e instanceof Error ? e.message : '切换场景失败', 'error')
      return false
    } finally {
      switchingScene.value = false
    }
  }

  function handleSseEvent(eventName: string, payload: unknown) {
    const progress = (payload as { simulation?: SimulationState } | null)?.simulation
    if (progress?.elder_id && progress.elder_id !== selectedElderId.value) return
    if (
      progress?.elder_id &&
      progress.scenario !== undefined &&
      simState.value?.scenario !== undefined &&
      progress.scenario !== simState.value.scenario &&
      simState.value.playback_enabled
    ) {
      if (!switchingScene.value) void syncScene(progress)
      return
    }
    if (eventName === 'workers' && payload && typeof payload === 'object') {
      const p = payload as {
        elder_id?: number
        computed_at?: string
        refresh_interval_seconds?: number
        workers?: NearbyWorker[]
      }
      if (p.elder_id !== undefined && p.elder_id !== selectedElderId.value) return
      if (currentRole.value === 'admin') return
      if (currentRole.value === 'family' && !permissions.value.can_view_location) return
      if (Array.isArray(p.workers)) {
        nearbyWorkers.value = p.workers
        nearbyComputedAt.value = p.computed_at ?? new Date().toISOString()
        nearbySecondsLeft.value = Math.max(1, Math.min(1, Math.round(p.refresh_interval_seconds ?? 1)))
        lastWorkersSseAt = Date.now()
      }
      return
    }
    if (eventName === 'tick' && payload && typeof payload === 'object') {
      const p = payload as Record<string, unknown>
      const incoming =
        p.simulation && typeof p.simulation === 'object'
          ? (p.simulation as Partial<SimulationState>)
          : 'current_index' in p || 'sim_time' in p
            ? (p as Partial<SimulationState>)
            : null
      if (incoming) {
        const merged = { ...(simState.value ?? ({} as SimulationState)), ...incoming }
        // 避免暂停瞬间已发出的旧 tick 把状态刷回 running
        if (
          Date.now() - lastPauseRequestedAt < 1500 &&
          simState.value?.status === 'paused' &&
          merged.status === 'running'
        ) {
          merged.status = 'paused'
        }
        simState.value = merged
      }
      scheduleRefresh(180)
      return
    }
    if (eventName === 'alert' || eventName === 'task') timelineDirty = true
    if (eventName === 'alert') {
      scheduleRefresh(80)
      return
    }
    if (eventName === 'task') {
      scheduleRefresh(80)
      return
    }
    if (eventName === 'status' && payload && typeof payload === 'object') {
      const p = payload as Record<string, unknown>
      reloadTrack = true
      if (p.reason === 'connectivity' && Array.isArray(p.changes)) {
        const change = p.changes.find(
          (c): c is { elder_id: number; offline: boolean } =>
            Boolean(c) && typeof c === 'object' && 'elder_id' in c && c.elder_id === selectedElderId.value
        )
        const ov = overview.value
        if (change && ov?.latest_state)
          overview.value = { ...ov, latest_state: { ...ov.latest_state, offline: Boolean(change.offline) } }
        if (currentRole.value === 'worker') scheduleRefresh()
        return
      }
      if (p.reason === 'access_revoked' || p.reason === 'confirm_safe') {
        invalidatePrivateData()
        void loadAllForCurrentUser()
        return
      }
      if (
        p.reason === 'access_changed' ||
        (p.reason === 'data_changed' &&
          !elders.value.length &&
          ['family', 'elder'].includes(currentRole.value))
      ) {
        void loadAllForCurrentUser()
        return
      }
      if (p.reason === 'data_changed') {
        void refreshDynamicData(true)
        return
      }
      if (typeof p.data_mode === 'string') {
        dataMode.value = p.data_mode as DataMode
      }
      if (p.simulation && typeof p.simulation === 'object') {
        simState.value = {
          ...(simState.value ?? ({} as SimulationState)),
          ...(p.simulation as SimulationState)
        }
      } else if ('status' in p || 'current_index' in p) {
        simState.value = {
          ...(simState.value ?? ({} as SimulationState)),
          ...(p as Partial<SimulationState>)
        } as SimulationState
      }
      scheduleRefresh(120)
    }
  }

  async function bootstrap() {
    loading.value = true
    backendError.value = null
    setApiUserId(currentUserId.value)
    try {
      const [healthRes, usersRes] = await Promise.all([
        api.health().catch(() => null),
        api.users().catch(() => null)
      ])
      if (healthRes?.data_mode) {
        dataMode.value = healthRes.data_mode
      }
      if (Array.isArray(usersRes) && usersRes.length > 0) {
        users.value = usersRes
        const matched = usersRes.find((u) => u.user_id === currentUserId.value)
        if (matched) currentUser.value = matched
      }
      await loadAllForCurrentUser()
      sseClient.connect(currentUserId.value)
      initialized.value = true
    } catch (err) {
      backendError.value = err instanceof Error ? err.message : '无法连接后端服务'
    } finally {
      loading.value = false
    }
  }

  async function switchUser(userId: number) {
    if (userId === currentUserId.value && initialized.value) return
    cleanup()
    const switching = ++switchVersion
    activeMapPopover.value = null
    currentUserId.value = userId
    setApiUserId(userId)
    concurrentDemoResult.value = null
    pickPlaceMode.value = false
    pickedCoord.value = null
    const matched = users.value.find((u) => u.user_id === userId)
    if (matched) currentUser.value = matched

    loading.value = true
    backendError.value = null
    try {
      await loadAllForCurrentUser()
      if (switchVersion !== switching || currentUserId.value !== userId) return
      sseClient.connect(userId)
    } catch (err) {
      if (switchVersion === switching) {
        backendError.value = err instanceof Error ? err.message : '切换账号失败'
      }
    } finally {
      if (switchVersion === switching) loading.value = false
    }
  }

  async function loadAllForCurrentUser() {
    const loadingSession = session
    tracksDeniedReason.value = null
    healthDeniedReason.value = null
    accessDeniedReason.value = null
    alertsDeniedReason.value = null

    const [meRes, eldersRes] = await Promise.all([
      api.me(selectedElderId.value).catch((e) => {
        if (loadingSession === session && e instanceof Error) backendError.value = e.message
        return null
      }),
      api.elders().catch(() => [] as ElderInfo[])
    ])

    if (session !== loadingSession) return
    if (meRes) {
      backendError.value = null
      currentUser.value = meRes.user
      if (meRes.data_mode) dataMode.value = meRes.data_mode
      if (meRes.permissions && !Array.isArray(meRes.permissions) && typeof meRes.permissions === 'object') {
        permissions.value = { ...EMPTY_PERMISSIONS, ...meRes.permissions }
      }
    }
    if (Array.isArray(eldersRes)) {
      elders.value = eldersRes
      if (!eldersRes.length && ['family', 'elder'].includes(currentRole.value)) {
        invalidatePrivateData()
        return
      }
      if (eldersRes.length > 0 && !eldersRes.some((e) => e.elder_id === selectedElderId.value)) {
        selectedElderId.value = eldersRes[0].elder_id
      }
    }
    if (currentUser.value.role === 'elder' && currentUser.value.elder_id)
      selectedElderId.value = currentUser.value.elder_id
    const simRes =
      ['elder', 'family'].includes(currentRole.value) && elders.value.length
        ? await api.simulationState(selectedElderId.value).catch(() => null)
        : null
    if (session !== loadingSession) return
    replayTrip = dataMode.value === 'postgres' && simRes?.playback_enabled ? 6 : undefined
    if (simRes) {
      simState.value = simRes
    } else if (!['elder', 'family'].includes(currentRole.value)) {
      simState.value = null
    }

    await refreshDynamicData(true)
    if (session !== loadingSession) return
    if (currentRole.value === 'admin') {
      void refreshWalkersSummary()
    }
    if (currentRole.value !== 'admin' && elders.value.length) {
      void refreshNearbyWorkers(true)
    }
  }

  async function loadTrack(eldId: number, full: boolean): Promise<TracksResponse> {
    const history = tracks.value?.points.features ?? []
    const trip = replayTrip
    if (full || reloadTrack || trip !== 6 || history.length < 12 || simState.value?.status !== 'running') {
      reloadTrack = false
      return api.tracks(eldId, trip, 500)
    }
    // 仅在同一轮连续播放时拼接。覆盖尾部，以便 GPS 跳点的复核结果能替换待核状态。
    const tail = await api.tracks(eldId, trip, 12)
    const fixes = tail.points.features
    if (fixes.length < 12) return tail
    const start = history.findIndex((p) => p.properties.recorded_at === fixes[0].properties.recorded_at)
    if (start < 0 || start >= history.length - 1) return api.tracks(eldId, trip, 500)
    const features = [...history.slice(0, start + 1), ...fixes.slice(1)].slice(-500)
    const coordinates = features
      .filter((p) => p.properties.quality_flag === 'valid')
      .map((p) => p.geometry.coordinates)
    return {
      points: { type: 'FeatureCollection', features },
      line:
        coordinates.length < 2
          ? null
          : {
              type: 'Feature',
              geometry: { type: 'LineString', coordinates },
              properties: { trip_id: trip, point_count: coordinates.length }
            },
      summary: tail.summary ?? tracks.value?.summary ?? null
    }
  }

  async function refreshDynamicData(includeStaticOverview = false) {
    // 写操作已主动刷新时，合并本窗口收到的同一条 SSE 通知。
    if (refreshTimer !== null) {
      window.clearTimeout(refreshTimer)
      refreshTimer = null
    }
    const version = ++refreshVersion
    const elderId = selectedElderId.value
    const role = currentRole.value

    const personal = role === 'elder' || role === 'family'
    const requests: Promise<unknown>[] = []
    if (personal && !elders.value.length) return
    if (personal && simState.value?.playback_enabled) {
      const reqSimSeq = simStateSeq
      requests.push(
        api
          .simulationState(elderId)
          .then((s) => {
            if (version !== refreshVersion || reqSimSeq !== simStateSeq) return
            simState.value = s
          })
          .catch(() => undefined)
      )
    }
    if (personal || role === 'worker')
      requests.push(
        api
          .tasks()
          .then((t) => {
            if (version !== refreshVersion) return
            tasks.value = Array.isArray(t)
              ? t.filter((item) => role === 'worker' || !item.elder_id || item.elder_id === elderId)
              : []
          })
          .catch(() => {
            if (version !== refreshVersion) return
            tasks.value = []
          })
      )

    if (personal) {
      requests.push(
        api
          .elderOverview(elderId)
          .then((ov) => {
            if (version !== refreshVersion) return
            overview.value = ov
            if (!ov?.permissions?.can_view_location) sampleLine.value = null
            if (ov?.permissions) {
              permissions.value = { ...EMPTY_PERMISSIONS, ...ov.permissions }
            }
          })
          .catch(() => {
            if (version !== refreshVersion) return
            permissions.value = { ...EMPTY_PERMISSIONS }
            overview.value = null
          })
      )
    }

    // Alerts (elder/family by elderId, worker receives RLS-filtered invited/assigned summaries without coordinates)
    if (personal || role === 'worker')
      requests.push(
        api
          .alerts(role === 'worker' ? null : elderId)
          .then((list) => {
            if (version !== refreshVersion) return
            alerts.value = Array.isArray(list) ? list : []
            alertsDeniedReason.value = null
            const active = alerts.value.find((a) => a.status !== 'closed')
            const selected = alerts.value.find((a) => a.alert_id === selectedAlertId.value)
            const chosen =
              (!followActiveAlert.value ? selected : active)?.alert_id ?? alerts.value[0]?.alert_id ?? null
            if (selected && chosen === selected.alert_id && !includeStaticOverview && !timelineDirty) return
            timelineDirty = false
            if (chosen !== null) {
              selectedAlertId.value = chosen
              return api
                .alertHistory(chosen)
                .then((hist) => {
                  if (version !== refreshVersion || selectedAlertId.value !== chosen) return
                  alertHistory.value = Array.isArray(hist) ? hist : []
                })
                .catch(() => {
                  if (version !== refreshVersion || selectedAlertId.value !== chosen) return
                  alertHistory.value = []
                })
            }
            selectedAlertId.value = null
            alertHistory.value = []
            return undefined
          })
          .catch((err) => {
            if (version !== refreshVersion) return
            alerts.value = []
            alertHistory.value = []
            if (err instanceof ApiError && err.status === 403) {
              alertsDeniedReason.value = err.detail
            }
          })
      )

    if (role === 'worker' && (includeStaticOverview || workerDuty.value === null)) {
      requests.push(
        api
          .workerDuty()
          .then((res) => {
            if (version !== refreshVersion) return
            workerDuty.value = res
          })
          .catch(() => {
            if (version !== refreshVersion) return
            workerDuty.value = { registered: false, on_duty: false }
          })
      )
    }

    // Only the two roles with track access request history. RLS remains authoritative.
    if (role === 'family' || role === 'elder')
      requests.push(
        loadTrack(elderId, includeStaticOverview)
          .then((res) => {
            if (version !== refreshVersion) return
            tracks.value = res
            tracksDeniedReason.value = null
          })
          .catch((err) => {
            if (version !== refreshVersion) return
            tracks.value = null
            if (err instanceof ApiError && err.status === 403) {
              tracksDeniedReason.value = err.detail || '当前角色无历史轨迹查询权限'
            }
          })
      )

    // Duty changes and zone edits send data_changed. Regular ticks only move people.
    if (includeStaticOverview || !mapLayers.value)
      requests.push(
        api
          .mapLayers()
          .then((res) => {
            if (version !== refreshVersion) return
            mapLayers.value = res
          })
          .catch(() => undefined)
      )

    // Health events are visible to elders and granted family members.
    if (role === 'elder' || role === 'family') {
      requests.push(
        api
          .healthEvents(elderId)
          .then((list) => {
            if (version !== refreshVersion) return
            healthEvents.value = Array.isArray(list) ? list : []
            healthDeniedReason.value = null
          })
          .catch((err) => {
            if (version !== refreshVersion) return
            healthEvents.value = []
            if (err instanceof ApiError && err.status === 403) {
              healthDeniedReason.value = err.detail || '暂无健康记录查看权限'
            }
          })
      )
    } else {
      healthEvents.value = []
      healthDeniedReason.value = '当前身份不查看健康记录'
    }

    // Access list (elder, family)
    if (includeStaticOverview && (role === 'elder' || role === 'family')) {
      requests.push(
        api
          .listAccess(elderId)
          .then((list) => {
            if (version !== refreshVersion) return
            accessList.value = Array.isArray(list) ? list : []
            accessDeniedReason.value = null
          })
          .catch((err) => {
            if (version !== refreshVersion) return
            accessList.value = []
            if (err instanceof ApiError && err.status === 403) {
              accessDeniedReason.value = err.detail || '无授权记录管理权限'
            }
          })
      )
    } else if (role !== 'elder' && role !== 'family') {
      accessList.value = []
    }

    await Promise.all(requests)
  }

  async function selectAlert(alertId: number) {
    followActiveAlert.value = false
    selectedAlertId.value = alertId
    alertHistory.value = []
    const requested = session
    try {
      const result = await api.alertHistory(alertId)
      if (requested === session && selectedAlertId.value === alertId) alertHistory.value = result
    } catch {
      if (requested === session && selectedAlertId.value === alertId) alertHistory.value = []
    }
  }

  // Simulation actions
  async function controlSim(
    action: 'start' | 'pause' | 'resume' | 'reset' | 'step' | 'seek',
    extra?: { speed?: number; index?: number }
  ) {
    try {
      const requested = session
      if (action === 'pause') {
        lastPauseRequestedAt = Date.now()
        simStateSeq += 1
        if (simState.value) {
          simState.value = { ...simState.value, status: 'paused' }
        }
      } else if (action === 'start' || action === 'resume') {
        lastPauseRequestedAt = 0
        simStateSeq += 1
      }
      const next = await api.simulationControl({ action, elder_id: selectedElderId.value, ...extra })
      if (requested !== session) return
      simStateSeq += 1
      simState.value = next
      if (action === 'seek' || action === 'start') concurrentDemoResult.value = null
      if (action === 'reset') {
        concurrentDemoResult.value = null
        notify('已重置到 08:00:00 起点', 'info')
        void refreshNearbyWorkers(true)
      } else if (action === 'seek' || action === 'step') {
        void refreshNearbyWorkers(true)
      }
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '回放控制失败', 'error')
    }
  }

  async function injectEvent(type: InjectionType) {
    const requested = session
    try {
      const result = await api.simulationInject(type, selectedElderId.value)
      if (requested !== session) return
      simState.value = result.data
      notify(
        result.message,
        type === 'sos' || type === 'fall' ? 'error' : type === 'assist' ? 'warning' : 'info'
      )
      await refreshDynamicData(true)
      if (type === 'assist' || type === 'sos' || type === 'fall') {
        void refreshNearbyWorkers(true)
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : '事件触发失败', 'error')
    }
  }

  // Alert & Task actions
  let confirming = false
  async function confirmSafe(alertId: number) {
    if (confirming || activeAlert.value?.alert_id !== alertId || !permissions.value.can_confirm_safe) return
    const actor = session
    confirming = true
    try {
      await api.confirmSafe(alertId)
      if (actor !== session) return
      notify('已确认平安，告警及关联协助任务已关闭', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '确认平安失败', 'error')
    } finally {
      confirming = false
    }
  }

  async function requestAssist(alertId: number) {
    const actor = session
    try {
      await api.requestAssist(alertId)
      if (actor !== session) return
      notify('已向同社区最近两名值班网格员发起协助邀请', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '发起协助失败', 'error')
    }
  }

  async function acceptTask(taskId: number) {
    const actor = session
    try {
      await api.acceptTask(taskId)
      if (actor !== session) return
      notify('接单成功，已解锁老人最新位置与步道指引', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor !== session) return
      if (err instanceof ApiError && err.status === 409) {
        notify('接单冲突：该任务已被其他网格员抢先接单', 'warning')
      } else {
        notify(err instanceof Error ? err.message : '接单失败', 'error')
      }
      await refreshDynamicData(true)
    }
  }

  async function runConcurrentAcceptDemo(taskId: number) {
    const actor = session
    try {
      const res = await api.concurrentAcceptDemo(taskId)
      if (actor !== session) return
      concurrentDemoResult.value = res
      notify('测试完成：同一任务仅允许一人接单成功', 'info')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '同时接单测试失败', 'error')
    }
  }

  async function submitTaskFeedback(taskId: number, result: string) {
    const actor = session
    try {
      await api.submitFeedback(taskId, result)
      if (actor !== session) return false
      notify('现场反馈已记录至任务与告警时间线', 'success')
      await refreshDynamicData(true)
      return true
    } catch (err) {
      if (actor !== session) return false
      if (err instanceof ApiError && err.status === 409) await refreshDynamicData(true)
      notify(err instanceof Error ? err.message : '提交反馈失败', 'error')
      return false
    }
  }

  // Elder settings, access & familiar places
  async function toggleAutoAssist(enabled: boolean) {
    const actor = session
    try {
      await api.updateElderSettings(selectedElderId.value, { auto_assist_enabled: enabled })
      if (actor !== session) return
      notify(enabled ? '已开启三级告警自动申请社区协助' : '已关闭自动协助', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '更新设置失败', 'error')
    }
  }

  async function grantAccess(userId: number, scope: string) {
    const actor = session
    try {
      await api.grantAccess(selectedElderId.value, { user_id: userId, scope })
      if (actor !== session) return
      notify(`已授予账号 ${userId}「${scope}」权限`, 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '授权失败', 'error')
    }
  }

  async function revokeAccess(userId: number, scope: string) {
    const actor = session
    try {
      await api.revokeAccess(selectedElderId.value, userId, scope)
      if (actor !== session) return
      notify(`已撤销账号 ${userId} 的权限，更改已生效`, 'warning')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '撤销授权失败', 'error')
    }
  }

  async function createFamiliarPlace(payload: {
    name: string
    place_type: string
    lon: number
    lat: number
    radius_m: number
  }) {
    const actor = session
    try {
      await api.addFamiliarPlace(selectedElderId.value, payload)
      if (actor !== session) return
      pickPlaceMode.value = false
      pickedCoord.value = null
      notify(`已新增常去地点「${payload.name}」`, 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '新增常去地点失败', 'error')
    }
  }

  async function removeFamiliarPlace(placeId: number) {
    const actor = session
    try {
      await api.deleteFamiliarPlace(placeId)
      if (actor !== session) return
      notify('已删除常去地点', 'info')
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '删除常去地点失败', 'error')
    }
  }

  async function triggerElderDeviceEvent(kind: 'sos' | 'fall') {
    const actor = session
    try {
      if (kind === 'sos') {
        await api.triggerSos(selectedElderId.value)
        if (actor !== session) return
        notify('已发送 SOS 求救事件', 'warning')
      } else {
        await api.triggerFall(selectedElderId.value)
        if (actor !== session) return
        notify('已发送疑似跌倒事件', 'warning')
      }
      await refreshDynamicData(true)
    } catch (err) {
      if (actor === session) notify(err instanceof Error ? err.message : '事件触发失败', 'error')
    }
  }

  function cleanup() {
    switchVersion++
    invalidatePrivateData()
    walkersSummary.value = []
    mapLayers.value = null
    elders.value = []
    hospitalAbort?.abort()
    hospitalAbort = null
    hospitals.value = []
    hospitalLoading.value = false
    if (refreshTimer !== null) {
      window.clearTimeout(refreshTimer)
      refreshTimer = null
    }
    sseClient.disconnect()
  }

  return {
    highlightedCorridor,
    drawPolygon,
    drawing,
    followActiveAlert,
    initialized,
    loading,
    backendError,
    dataMode,
    sseState,
    users,
    currentUserId,
    currentUser,
    currentRole,
    permissions,
    elders,
    selectedElderId,
    switchingScene,
    walkers,
    walkersSummary,
    workerDuty,
    totalHospitalCount,
    refreshWalkers,
    refreshWalkersSummary,
    controlGroup,
    focusPerson,
    showAll,
    chooseScene,
    overview,
    sampleLine,
    tracks,
    mapLayers,
    alerts,
    selectedAlertId,
    alertHistory,
    activeAlert,
    tasks,
    acceptedTaskWithGuidance,
    concurrentDemoResult,
    accessList,
    healthEvents,
    simState,
    rescue,
    nearbyWorkers,
    nearbyRadiusM,
    nearbyComputedAt,
    nearbySecondsLeft,
    nearbyElderAnchor,
    nearbyLoading,
    refreshNearbyWorkers,
    hospitals,
    hospitalLoading,
    fetchHospitals,
    activeModal,
    demoPanelOpen,
    modalPickingHint,
    openModal,
    closeModal,
    tracksDeniedReason,
    healthDeniedReason,
    accessDeniedReason,
    alertsDeniedReason,
    activeMapPopover,
    focusElderSeq,
    fitCoreSeq,
    basemap,
    referenceView,
    layers,
    toggleMapPopover,
    closeMapPopover,
    requestFocusElder,
    requestFitCore,
    pickPlaceMode,
    pickedCoord,
    toasts,
    liveAnnouncement,
    canSeeElderLocation,
    effectiveLatestState,
    bootstrap,
    switchUser,
    refreshDynamicData,
    selectAlert,
    controlSim,
    injectEvent,
    confirmSafe,
    requestAssist,
    acceptTask,
    runConcurrentAcceptDemo,
    submitTaskFeedback,
    toggleAutoAssist,
    grantAccess,
    revokeAccess,
    createFamiliarPlace,
    removeFamiliarPlace,
    triggerElderDeviceEvent,
    notify,
    dismissToast,
    cleanup
  }
})
