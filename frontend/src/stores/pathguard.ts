import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { ApiError, api, setApiUserId, type WalkerState } from '@/api/client'
import { PathGuardSseClient } from '@/api/sse'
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
  InjectionType,
  MapLayersResponse,
  SimulationState,
  TracksResponse,
  UserPermissions
} from '@/types/api'

export type PanelTab = 'alerts' | 'tasks' | 'access' | 'health' | 'admin' | 'manage'
export type BasemapId = 'carto_light' | 'osm' | 'osm_hot' | 'esri_imagery'
export type MapPopoverKey = 'layers' | 'compare' | 'simulate' | 'legend' | null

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
}

export interface ToastMessage {
  id: number
  kind: 'info' | 'success' | 'warning' | 'error'
  text: string
}

const FALLBACK_USERS: AppUser[] = [
  { user_id: 101, name: '王奶奶', role: 'elder', community: '小河社区', elder_id: 1 },
  { user_id: 201, name: '王女士', role: 'family', community: '小河社区' },
  { user_id: 301, name: '网格员甲', role: 'worker', community: '小河社区' },
  { user_id: 302, name: '网格员乙', role: 'worker', community: '小河社区' },
  { user_id: 303, name: '网格员丙', role: 'worker', community: '小河社区' },
  { user_id: 401, name: '陈医生', role: 'doctor', community: '小河社区' },
  { user_id: 501, name: '系统管理员', role: 'admin', community: '小河社区' }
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
  const initialized = ref(false)
  const loading = ref(false)
  const backendError = ref<string | null>(null)
  const dataMode = ref<DataMode>('mock')
  const sseState = ref<'connecting' | 'open' | 'reconnecting' | 'closed'>('closed')

  const users = ref<AppUser[]>(FALLBACK_USERS)
  const currentUserId = ref(201)
  const currentUser = ref<AppUser>(FALLBACK_USERS[1])
  const permissions = ref<UserPermissions>({ ...EMPTY_PERMISSIONS })

  const elders = ref<ElderInfo[]>([])
  const selectedElderId = ref<number>(1)
  const walkers = shallowRef<WalkerState[]>([])
  const showAll = ref(false)
  let fleetVersion = 0
  async function refreshWalkers() {
    const version = ++fleetVersion
    if (currentRole.value !== 'family' || dataMode.value !== 'postgres') return
    try {
      const rows = await api.walkers()
      if (version===fleetVersion) walkers.value = rows
    } catch {
      if (version===fleetVersion) walkers.value = []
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

  // RLS status flags for explicit UI explanation
  const tracksDeniedReason = ref<string | null>(null)
  const healthDeniedReason = ref<string | null>(null)
  const accessDeniedReason = ref<string | null>(null)
  const alertsDeniedReason = ref<string | null>(null)

  // UI state
  const activeTab = ref<PanelTab>('alerts')
  const inspectorOpen = ref(true)
  const activeMapPopover = ref<MapPopoverKey>(null)
  const focusElderSeq = ref(0)
  const fitCoreSeq = ref(0)
  const basemap = ref<BasemapId>('carto_light')
  const referenceView = ref<{point:[number,number] | null} | null>(null)
  const layers = ref<LayerVisibility>({
    road:true, poi:true, boundary:false, water:true, waterway:true,
    corridor: true,
    circularFence: true,
    familiarPlaces: true,
    dangerZones: true,
    walkways: true,
    tracks: true,
    workers: true,
    guidance: true
  })

  function toggleMapPopover(key: Exclude<MapPopoverKey, null>) {
    activeMapPopover.value = activeMapPopover.value === key ? null : key
  }

  function closeMapPopover() {
    activeMapPopover.value = null
  }

  function requestFocusElder() {
    showAll.value=false
    focusElderSeq.value += 1
  }

  function requestFitCore() {
    showAll.value=false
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
  let refreshVersion = 0

  function invalidatePrivateData() {
    session++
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
  }

  let refreshTimer: number | null = null
  const sseClient = new PathGuardSseClient({
    onEvent: (eventName, payload) => handleSseEvent(eventName, payload),
    onStateChange: (state) => {
      sseState.value = state
    }
  })

  function notify(text: string, kind: ToastMessage['kind'] = 'info') {
    const id = nextToastId++
    toasts.value = [...toasts.value.slice(-3), { id, kind, text }]
    liveAnnouncement.value = text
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
    if (currentRole.value === 'doctor' || currentRole.value === 'admin') return false
    if (currentRole.value === 'worker') {
      return Boolean(acceptedTaskWithGuidance.value?.elder_latest?.geom)
    }
    return Boolean(overview.value?.permissions?.can_view_location && overview.value?.latest_state)
  })

  const effectiveLatestState = computed(() => {
    if (currentRole.value === 'worker') {
      return acceptedTaskWithGuidance.value?.elder_latest ?? null
    }
    if (currentRole.value === 'doctor' || currentRole.value === 'admin') {
      return null
    }
    return overview.value?.latest_state ?? null
  })

  const rlsMaskBanner = computed<{ title: string; detail: string } | null>(() => {
    const role = currentRole.value
    if (role === 'doctor') {
      return {
        title: '行级安全与列级授权已生效 (0 行位置数据)',
        detail: '当前身份为社区医生，仅授权读取心率与跌倒健康事件；个人轨迹与实时坐标已被数据库策略屏蔽。'
      }
    }
    if (role === 'admin') {
      return {
        title: '行级安全已生效 (管理员不可查个人轨迹)',
        detail: '系统管理员仅可维护公共风险区、步道与账号绑定，无法查看老人实时位置与历史定位。'
      }
    }
    if (role === 'worker') {
      if (acceptedTaskWithGuidance.value?.elder_latest?.geom) {
        return null
      }
      const hasCandidate = tasks.value.some((t) => !t.end_time && t.assignee_id === null)
      if (hasCandidate) {
        return {
          title: '接单前隐藏老人位置 (RLS 限制)',
          detail: '您是该协助任务的候选网格员，接单前仅可见社区与告警等级；接单后立即解锁最新位置与步道指引，仍无历史轨迹权限。'
        }
      }
      return {
        title: '当前无已接单协助任务 (0 行位置数据)',
        detail: '网格员仅在受邀并接单后方可查看老人最新位置，结单后权限立即收回。'
      }
    }
    if (overview.value && !overview.value.permissions?.can_view_location) {
      return {
        title: '位置访问权限未授予或已撤销 (RLS 0 行)',
        detail: '老人或授权策略已收回当前账号的位置查询权限，仅展示公共地理底图与空间参考要素。'
      }
    }
    return null
  })

  const allowedTabs = computed<PanelTab[]>(() => {
    const role = currentRole.value
    if (dataMode.value === 'postgres') {
      if (role === 'worker') return ['tasks', 'manage', 'alerts']
      if (role === 'admin') return ['admin', 'manage']
      if (role === 'family') return ['alerts', 'tasks', 'manage', 'access', 'health']
    }
    if (role === 'doctor') return ['health', 'alerts']
    if (role === 'admin') return ['admin', 'alerts']
    if (role === 'worker') return ['tasks', 'alerts']
    if (role === 'elder') return ['alerts', 'access', 'health', 'tasks']
    return ['alerts', 'tasks', 'access', 'health']
  })

  function ensureValidTab() {
    if (!allowedTabs.value.includes(activeTab.value)) {
      activeTab.value = allowedTabs.value[0]
    }
  }

  function scheduleRefresh(delayMs = 220) {
    if (refreshTimer !== null) return
    refreshTimer = window.setTimeout(() => {
      refreshTimer = null
      void refreshDynamicData()
    }, delayMs)
  }

  const switchingScene = ref(false)
  async function syncScene(state: SimulationState) {
    if (!state.elder_id) return
    invalidatePrivateData()
    mapLayers.value = null
    pickedCoord.value = null
    pickPlaceMode.value = false
    activeMapPopover.value = null
    selectedElderId.value = state.elder_id
    simState.value = state
    await loadAllForCurrentUser()
    await refreshWalkers()
    fitCoreSeq.value++
  }

  async function focusPerson(person: number) {
    if (switchingScene.value) return
    switchingScene.value = true
    const version = session
    try {
      const state = await api.simulationState(person)
      if (version === session) await syncScene(state)
    } catch {
      notify('读取老人回放状态失败','error')
    } finally {
      switchingScene.value = false
    }
  }

  async function controlGroup(action: 'start'|'pause') {
    switchingScene.value = true
    try {
      await refreshWalkers()
      const targets = walkers.value.filter(w => action==='start'
        ? !w.offline && w.status!=='running' && w.status!=='finished'
        : w.status==='running')
      if (!targets.length) {
        notify(action==='start'?'没有待播放的在线行程，已结束的行程可单独重播':'没有正在运行的行程','info')
        return
      }
      const results = await Promise.allSettled(targets.map(w =>
        api.simulationControl({action,elder_id:w.elder_id})))
      await refreshWalkers()
      if (results.some(r=>r.status==='rejected')) notify('部分行程控制失败，请检查授权和设备状态','error')
      if (action==='start' && currentRole.value==='family') showAll.value = true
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
      const state = await api.simulationControl({action:'scene', elder_id, scenario})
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
    const progress = (payload as {simulation?: SimulationState} | null)?.simulation
    if (progress?.elder_id && progress.elder_id !== selectedElderId.value) return
    if (progress?.elder_id && progress.scenario !== simState.value?.scenario && simState.value?.playback_enabled) {
      if (!switchingScene.value) void syncScene(progress)
      return
    }
    if (eventName === 'tick' && payload && typeof payload === 'object') {
      const p = payload as Record<string, unknown>
      if (p.simulation && typeof p.simulation === 'object') {
        simState.value = { ...(simState.value ?? ({} as SimulationState)), ...(p.simulation as SimulationState) }
      } else if ('current_index' in p || 'sim_time' in p) {
        simState.value = { ...(simState.value ?? ({} as SimulationState)), ...(p as unknown as SimulationState) }
      }
      scheduleRefresh(180)
      return
    }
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
      if (p.reason === 'access_revoked' || p.reason === 'confirm_safe') {
        invalidatePrivateData()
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
    invalidatePrivateData()
    mapLayers.value = null
    elders.value = []
    activeMapPopover.value = null
    const switching = session
    currentUserId.value = userId
    setApiUserId(userId)
    concurrentDemoResult.value = null
    pickPlaceMode.value = false
    pickedCoord.value = null
    const matched = users.value.find((u) => u.user_id === userId)
    if (matched) currentUser.value = matched
    activeTab.value = allowedTabs.value[0]

    loading.value = true
    try {
      await loadAllForCurrentUser()
      if (session !== switching) return
      ensureValidTab()
      sseClient.connect(userId)
      const label = currentUser.value ? `${currentUser.value.name} (${currentUser.value.user_id})` : String(userId)
      notify(`已切换至演示账号：${label}`, 'info')
    } finally {
      if (session === switching) loading.value = false
    }
  }

  async function loadAllForCurrentUser() {
    const loadingSession = session
    tracksDeniedReason.value = null
    healthDeniedReason.value = null
    accessDeniedReason.value = null
    alertsDeniedReason.value = null

    const [meRes, eldersRes, layersRes, simRes] = await Promise.all([
      api.me(selectedElderId.value).catch((e) => {
        if (e instanceof Error) backendError.value = e.message
        return null
      }),
      api.elders().catch(() => [] as ElderInfo[]),
      api.mapLayers().catch(() => null),
      api.simulationState(selectedElderId.value).catch(() => null)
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
      if (eldersRes.length > 0 && !eldersRes.some((e) => e.elder_id === selectedElderId.value)) {
        selectedElderId.value = eldersRes[0].elder_id
      }
    }
    if (layersRes) {
      mapLayers.value = layersRes
    }
    replayTrip = dataMode.value === 'postgres' && simRes?.playback_enabled ? 6 : undefined
    if (simRes) {
      if (simRes.elder_id) selectedElderId.value = simRes.elder_id
      simState.value = simRes
    }

    ensureValidTab()
    await refreshDynamicData(true)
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

    const requests: Promise<unknown>[] = [
      api
        .simulationState(elderId)
        .then((s) => {
          if (version !== refreshVersion) return
          simState.value = s
        })
        .catch(() => undefined),
      api
        .tasks()
        .then((t) => {
          if (version !== refreshVersion) return
          tasks.value = Array.isArray(t) ? t.filter(item=>!item.elder_id || item.elder_id===elderId) : []
        })
        .catch(() => {
          if (version !== refreshVersion) return
          tasks.value = []
        })
    ]

    if (includeStaticOverview || role === 'elder' || role === 'family' || role === 'admin' || role === 'doctor' || role === 'worker') {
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
            overview.value = null
          })
      )
    }

    // Alerts
    requests.push(
      api
        .alerts(elderId)
        .then((list) => {
          if (version !== refreshVersion) return
          alerts.value = Array.isArray(list) ? list : []
          alertsDeniedReason.value = null
          const active = alerts.value.find((a) => a.status !== 'closed')
          const chosen = active?.alert_id ?? alerts.value[0]?.alert_id ?? null
          if (chosen !== null) {
            selectedAlertId.value = chosen
            return api
              .alertHistory(chosen)
              .then((hist) => {
                if (version !== refreshVersion) return
                alertHistory.value = Array.isArray(hist) ? hist : []
              })
              .catch(() => {
                if (version !== refreshVersion) return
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

    // Tracks (strictly RLS filtered)
    requests.push(
      api
        .tracks(elderId, replayTrip, 500)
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

    // Map layers (keep worker duty positions fresh)
    requests.push(
      api
        .mapLayers()
        .then((res) => {
          if (version !== refreshVersion) return
          mapLayers.value = res
        })
        .catch(() => undefined)
    )

    // Health events (elder, family, doctor)
    if (role === 'elder' || role === 'family' || role === 'doctor') {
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
              healthDeniedReason.value = err.detail || '当前角色无健康记录访问权限'
            }
          })
      )
    } else {
      healthEvents.value = []
      healthDeniedReason.value = '该角色未授权访问健康事件'
    }

    // Access list (elder, family)
    if (role === 'elder' || role === 'family') {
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
    } else {
      accessList.value = []
    }

    await Promise.all(requests)
  }

  async function selectAlert(alertId: number) {
    selectedAlertId.value = alertId
    try {
      const requested = session
      const result = await api.alertHistory(alertId)
      if (requested === session && selectedAlertId.value === alertId) alertHistory.value = result
    } catch {
      alertHistory.value = []
    }
  }

  // Simulation actions
  async function controlSim(
    action: 'start' | 'pause' | 'resume' | 'reset' | 'step' | 'seek',
    extra?: { speed?: number; index?: number }
  ) {
    try {
      const requested = session
      const next = await api.simulationControl({ action, elder_id:selectedElderId.value, ...extra })
      if (requested !== session) return
      simState.value = next
      if (action === 'seek' || action === 'start') concurrentDemoResult.value = null
      if (action === 'reset') {
        concurrentDemoResult.value = null
        notify('已重置回放至 08:00:00 起点', 'info')
      }
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '回放控制失败', 'error')
    }
  }

  async function injectEvent(type: InjectionType) {
    const requested = session
    try {
      const result = await api.simulationInject(type,selectedElderId.value)
      if (requested !== session) return
      simState.value = result.data
      notify(result.message, type === 'sos' || type === 'fall' ? 'warning' : 'info')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '事件注入失败', 'error')
    }
  }

  // Alert & Task actions
  async function confirmSafe(alertId: number) {
    try {
      await api.confirmSafe(alertId)
      notify('已确认平安，告警及关联协助任务已关闭', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '确认平安失败', 'error')
    }
  }

  async function requestAssist(alertId: number) {
    try {
      await api.requestAssist(alertId)
      notify('已向同社区最近两名值班网格员发起协助邀请', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '发起协助失败', 'error')
    }
  }

  async function acceptTask(taskId: number) {
    try {
      await api.acceptTask(taskId)
      notify('接单成功，已解锁老人最新位置与步道指引', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        notify('接单冲突：该任务已被其他网格员抢先接单', 'warning')
      } else {
        notify(err instanceof Error ? err.message : '接单失败', 'error')
      }
      await refreshDynamicData(true)
    }
  }

  async function runConcurrentAcceptDemo(taskId: number) {
    try {
      const res = await api.concurrentAcceptDemo(taskId)
      concurrentDemoResult.value = res
      notify('并发抢单验证完成：同一任务仅允许一人成功', 'info')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '并发抢单演示失败', 'error')
    }
  }

  async function submitTaskFeedback(taskId: number, result: string) {
    try {
      await api.submitFeedback(taskId, result)
      notify('现场反馈已记录至任务与告警时间线', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '提交反馈失败', 'error')
    }
  }

  // Elder settings, access & familiar places
  async function toggleAutoAssist(enabled: boolean) {
    try {
      await api.updateElderSettings(selectedElderId.value, { auto_assist_enabled: enabled })
      notify(enabled ? '已开启三级告警自动申请社区协助' : '已关闭自动协助', 'success')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '更新设置失败', 'error')
    }
  }

  async function grantAccess(userId: number, scope: string) {
    try {
      await api.grantAccess(selectedElderId.value, { user_id: userId, scope })
      notify(`已授予账号 ${userId}「${scope}」权限`, 'success')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '授权失败', 'error')
    }
  }

  async function revokeAccess(userId: number, scope: string) {
    try {
      await api.revokeAccess(selectedElderId.value, userId, scope)
      notify(`已撤销账号 ${userId}「${scope}」权限，RLS 立即生效`, 'warning')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '撤销授权失败', 'error')
    }
  }

  async function createFamiliarPlace(payload: {
    name: string
    place_type: string
    lon: number
    lat: number
    radius_m: number
  }) {
    try {
      await api.addFamiliarPlace(selectedElderId.value, payload)
      pickPlaceMode.value = false
      pickedCoord.value = null
      notify(`已新增常去地点「${payload.name}」`, 'success')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '新增常去地点失败', 'error')
    }
  }

  async function removeFamiliarPlace(placeId: number) {
    try {
      await api.deleteFamiliarPlace(placeId)
      notify('已删除常去地点', 'info')
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '删除常去地点失败', 'error')
    }
  }

  async function triggerElderDeviceEvent(kind: 'sos' | 'fall') {
    try {
      if (kind === 'sos') {
        await api.triggerSos(selectedElderId.value)
        notify('已发送 SOS 求救事件', 'warning')
      } else {
        await api.triggerFall(selectedElderId.value)
        notify('已发送疑似跌倒事件', 'warning')
      }
      await refreshDynamicData(true)
    } catch (err) {
      notify(err instanceof Error ? err.message : '事件触发失败', 'error')
    }
  }

  function cleanup() {
    if (refreshTimer !== null) {
      window.clearTimeout(refreshTimer)
      refreshTimer = null
    }
    sseClient.disconnect()
  }

  return {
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
    walkers, refreshWalkers, controlGroup, focusPerson, showAll,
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
    tracksDeniedReason,
    healthDeniedReason,
    accessDeniedReason,
    alertsDeniedReason,
    activeTab,
    allowedTabs,
    inspectorOpen,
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
    rlsMaskBanner,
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
