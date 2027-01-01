import type {
  ActionMessageResponse,
  AlertHistoryItem,
  AlertItem,
  AppUser,
  AssistTask,
  CareAccessRecord,
  ConcurrentAcceptDemoResponse,
  ElderInfo,
  ElderOverview,
  HealthEvent,
  HealthResponse,
  InjectionType,
  MapLayersResponse,
  MeResponse,
  SimulationState,
  GeoFeatureCollection,
  GeoPoint,
  HospitalPoi,
  NearestHospitalsResponse,
  NearbyWorkersResponse,
  TracksResponse,
  WalkerSummaryItem,
  WorkerDutyState
} from '@/types/api'

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

let activeUserId = 202
let demo = false
let authVersion = 0
let session: { uid: number; token: string; until: number } | null = null
let pending: { uid: number; version: number; login: Promise<string> } | null = null

export async function login(uid: number, credential?: string) {
  const version = authVersion
  const response = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user_id: uid, credential })
  })
  if (!response.ok) {
    let msg = '登录失败，请核对账号和凭据'
    try {
      const raw = await response.text()
      if (raw) {
        const errData = JSON.parse(raw)
        if (typeof errData?.detail === 'string' && errData.detail) msg = errData.detail
      }
    } catch {
      // keep default message
    }
    throw new ApiError(response.status, msg)
  }
  const data = await response.json()
  const expiresIn = Number.isFinite(data?.expires_in) ? Number(data.expires_in) : 3600
  if (version === authVersion && (!data.demo || uid === activeUserId)) {
    demo = Boolean(data.demo)
    session = { uid, token: data.access_token, until: Date.now() + expiresIn * 1000 - 5000 }
  }
  return data.access_token as string
}

async function authorization(uid: number) {
  if (session?.uid === uid && session.until > Date.now()) return session.token
  if (!demo) {
    window.dispatchEvent(new Event('pg-expired'))
    throw new Error('请登录')
  }
  if (pending?.uid === uid && pending.version === authVersion) return pending.login
  const version = authVersion
  const promise = login(uid)
  pending = { uid, version, login: promise }
  try {
    return await promise
  } finally {
    if (pending?.login === promise) pending = null
  }
}

export async function logout() {
  authVersion += 1
  const current = session
  session = null
  pending = null
  if (!current) return
  try {
    await fetch('/api/auth/logout', {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + current.token }
    })
  } catch {
    // 忽略登出请求网络异常，本地会话状态已清理
  }
}

export async function setupStream(uid: number) {
  const token = await authorization(uid)
  const r = await fetch('/api/auth/stream', { method: 'POST', headers: { Authorization: 'Bearer ' + token } })
  if (!r.ok) throw new Error('订阅认证失败')
}

export function setApiUserId(userId: number) {
  activeUserId = userId
}

export function getApiUserId(): number {
  return activeUserId
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (path !== '/api/health' && path !== '/api/auth/mode') {
    headers.set('Authorization', 'Bearer ' + (await authorization(activeUserId)))
  }
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const res = await fetch(path, {
    ...options,
    headers
  })

  if (!res.ok) {
    if (res.status === 401 && headers.get('Authorization') === 'Bearer ' + session?.token) {
      session = null
      if (!demo) window.dispatchEvent(new Event('pg-expired'))
    }
    let detail = `请求失败 (${res.status})`
    const raw = await res.text().catch(() => '')
    if (raw) {
      try {
        const data = JSON.parse(raw)
        if (typeof data?.detail === 'string') {
          detail = data.detail
        } else if (typeof data?.message === 'string') {
          detail = data.message
        } else if (Array.isArray(data?.detail)) {
          detail = data.detail
            .map((issue: { loc?: string[]; msg?: string }) =>
              [issue.loc?.slice(1).join('.'), issue.msg].filter(Boolean).join(' · ')
            )
            .join('，')
        } else if (data?.detail) {
          detail = JSON.stringify(data.detail)
        }
      } catch {
        detail = raw.slice(0, 200)
      }
    }
    throw new ApiError(res.status, detail)
  }

  if (res.status === 204) {
    return undefined as T
  }
  const raw = await res.text()
  if (!raw.trim()) {
    return undefined as T
  }
  return JSON.parse(raw) as T
}

export interface SampleTrip {
  line: GeoJSON.LineString
  binding_id: number
  trip_id: number
  route_name: string
  started_at: string
  is_habit_sample: boolean
  points: number
  meters: number
}
export interface DeviceRow {
  device_id: number
  status: string
}

export interface WalkerState {
  elder_id: number
  scenario: number
  status: string
  offline: boolean
  level: number | null
  point: GeoPoint | null
  current_index: number
  total_points: number
}
export const api = {
  walkers: () => request<WalkerState[]>('/api/manage/walkers'),
  walkersSummary: () => request<WalkerSummaryItem[]>('/api/demo/walkers-summary'),
  adminEldersOverview: () => request<WalkerSummaryItem[]>('/api/manage/elders-overview'),
  workerDuty: () => request<WorkerDutyState>('/api/manage/duty'),
  simulationDemoAll: (payload: { action: 'start' | 'pause' | 'reset'; speed?: number; mixed?: boolean }) =>
    request<ActionMessageResponse<{ walkers?: Partial<WalkerSummaryItem>[] }>>('/api/simulation/demo-all', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  osm: (layer: string, bounds: string, signal: AbortSignal) =>
    request<GeoJSON.FeatureCollection & { truncated: boolean }>('/api/manage/osm/' + layer + '?' + bounds, {
      signal
    }),
  samples: (elder: number) => request<SampleTrip[]>('/api/manage/trips/' + elder),
  devices: () => request<DeviceRow[]>('/api/manage/devices'),
  manage: (path: string, method: 'POST' | 'PUT' | 'DELETE', body?: object) =>
    request('/api/manage/' + path, { method, body: body ? JSON.stringify(body) : undefined }),
  health: () => request<HealthResponse>('/api/health'),
  users: () => request<AppUser[]>('/api/users'),
  me: (person = 2) => request<MeResponse>(`/api/me?elder_id=${encodeURIComponent(String(person))}`),
  elders: () => request<ElderInfo[]>('/api/elders'),
  // The dashboard already requests alerts and tasks separately.
  elderOverview: (elderId: number) =>
    request<ElderOverview>(`/api/elders/${elderId}/overview?include_activity=false`),
  tracks: (elderId: number, tripId?: number | null, limit = 500) => {
    const qs = new URLSearchParams()
    if (tripId !== undefined && tripId !== null) qs.set('trip_id', String(tripId))
    qs.set('limit', String(limit))
    return request<TracksResponse>(`/api/elders/${elderId}/tracks?${qs.toString()}`)
  },
  mapLayers: () => request<MapLayersResponse>('/api/map/layers'),
  addFamiliarPlace: (
    elderId: number,
    payload: { name: string; place_type: string; lon: number; lat: number; radius_m: number }
  ) =>
    request<unknown>(`/api/elders/${elderId}/familiar-places`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  deleteFamiliarPlace: (placeId: number) =>
    request<unknown>(`/api/familiar-places/${placeId}`, {
      method: 'DELETE'
    }),
  updateElderSettings: (elderId: number, payload: { auto_assist_enabled: boolean }) =>
    request<unknown>(`/api/elders/${elderId}/settings`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    }),
  listAccess: (elderId: number) => request<CareAccessRecord[]>(`/api/elders/${elderId}/access`),
  grantAccess: (elderId: number, payload: { user_id: number; scope: string }) =>
    request<unknown>(`/api/elders/${elderId}/access`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  revokeAccess: (elderId: number, userId: number, scope: string) =>
    request<unknown>(`/api/elders/${elderId}/access/${userId}/${encodeURIComponent(scope)}`, {
      method: 'DELETE'
    }),
  alerts: (elderId?: number | null) => {
    const qs =
      elderId !== undefined && elderId !== null
        ? `?elder_id=${encodeURIComponent(String(elderId))}`
        : ''
    return request<AlertItem[]>(`/api/alerts${qs}`)
  },
  alertHistory: (alertId: number) => request<AlertHistoryItem[]>(`/api/alerts/${alertId}/history`),
  confirmSafe: (alertId: number) =>
    request<unknown>(`/api/alerts/${alertId}/confirm-safe`, {
      method: 'POST'
    }),
  healthEvents: (elderId: number) => request<HealthEvent[]>(`/api/elders/${elderId}/health-events`),
  triggerSos: (elderId: number) =>
    request<unknown>(`/api/elders/${elderId}/sos`, {
      method: 'POST'
    }),
  triggerFall: (elderId: number) =>
    request<unknown>(`/api/elders/${elderId}/fall`, {
      method: 'POST'
    }),
  tasks: () => request<AssistTask[]>('/api/tasks'),
  requestAssist: (alertId: number) =>
    request<AssistTask>(`/api/alerts/${alertId}/request-assist`, {
      method: 'POST'
    }),
  acceptTask: (taskId: number) =>
    request<AssistTask>(`/api/tasks/${taskId}/accept`, {
      method: 'POST'
    }),
  concurrentAcceptDemo: (taskId: number) =>
    request<ConcurrentAcceptDemoResponse>(`/api/tasks/${taskId}/concurrent-accept-demo`, {
      method: 'POST'
    }),
  submitFeedback: (taskId: number, result: string) =>
    request<unknown>(`/api/tasks/${taskId}/feedback`, {
      method: 'POST',
      body: JSON.stringify({ result })
    }),
  simulationState: (person = 2) =>
    request<SimulationState>(`/api/simulation/state?elder_id=${encodeURIComponent(String(person))}`),
  simulationControl: (payload: {
    action: 'start' | 'pause' | 'resume' | 'reset' | 'step' | 'seek' | 'scene'
    elder_id?: number
    scenario?: number
    speed?: number
    index?: number
  }) =>
    request<SimulationState>('/api/simulation/control', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  nearbyWorkers: (elderId: number, radiusM = 5000, force = false) =>
    request<NearbyWorkersResponse>(
      `/api/elders/${elderId}/nearby-workers?radius_m=${radiusM}&force=${force ? 'true' : 'false'}`
    ),
  hospitals: (bbox: string, zoom: number, signal?: AbortSignal) =>
    request<GeoFeatureCollection<GeoPoint, Omit<HospitalPoi, 'lon' | 'lat'>>>(
      `/api/hospitals?bbox=${encodeURIComponent(bbox)}&zoom=${encodeURIComponent(String(zoom))}`,
      signal ? { signal } : undefined
    ),
  nearestHospitals: (params: { elder_id?: number; lon?: number; lat?: number; limit?: number }) => {
    const qs = new URLSearchParams()
    if (params.elder_id !== undefined && params.elder_id !== null) qs.set('elder_id', String(params.elder_id))
    if (params.lon !== undefined && params.lon !== null) qs.set('lon', String(params.lon))
    if (params.lat !== undefined && params.lat !== null) qs.set('lat', String(params.lat))
    if (params.limit !== undefined && params.limit !== null) qs.set('limit', String(params.limit))
    return request<NearestHospitalsResponse>(`/api/hospitals/nearest?${qs.toString()}`)
  },
  simulationInject: (type: InjectionType, elder_id: number) =>
    request<{ message: string; data: SimulationState }>('/api/simulation/inject', {
      method: 'POST',
      body: JSON.stringify({ type, elder_id })
    })
}
