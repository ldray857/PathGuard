import type {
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
  GeoPoint,
  TracksResponse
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

let activeUserId = 201

export function setApiUserId(userId: number) {
  activeUserId = userId
}

export function getApiUserId(): number {
  return activeUserId
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('X-User-Id', String(activeUserId))
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const res = await fetch(path, {
    ...options,
    headers
  })

  if (!res.ok) {
    let detail = `请求失败 (${res.status})`
    try {
      const data = await res.json()
      if (typeof data?.detail === 'string') {
        detail = data.detail
      } else if (typeof data?.message === 'string') {
        detail = data.message
      } else if (data?.detail) {
        detail = JSON.stringify(data.detail)
      }
    } catch {
      const text = await res.text().catch(() => '')
      if (text) detail = text.slice(0, 200)
    }
    throw new ApiError(res.status, detail)
  }

  if (res.status === 204) {
    return undefined as T
  }
  return (await res.json()) as T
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
export interface DeviceRow { device_id: number; status: string }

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
  osm: (layer: string, bounds: string, signal: AbortSignal) =>
    request<GeoJSON.FeatureCollection & {truncated:boolean}>('/api/manage/osm/' + layer + '?' + bounds, {signal}),
  samples: (elder: number) => request<SampleTrip[]>('/api/manage/trips/' + elder),
  devices: () => request<DeviceRow[]>('/api/manage/devices'),
  manage: (path: string, method: 'POST' | 'PUT' | 'DELETE', body?: object) =>
    request('/api/manage/' + path, {method, body: body ? JSON.stringify(body) : undefined}),
  health: () => request<HealthResponse>('/api/health'),
  users: () => request<AppUser[]>('/api/users'),
  me: (person=1) => request<MeResponse>('/api/me?elder_id='+person),
  elders: () => request<ElderInfo[]>('/api/elders'),
  // The dashboard already requests alerts and tasks separately.
  elderOverview: (elderId: number) => request<ElderOverview>(`/api/elders/${elderId}/overview?include_activity=false`),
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
    const qs = elderId ? `?elder_id=${elderId}` : ''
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
  simulationState: (person=1) => request<SimulationState>('/api/simulation/state?elder_id='+person),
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
  simulationInject: (type: InjectionType, elder_id: number) =>
    request<{ message: string; data: SimulationState }>('/api/simulation/inject', {
      method: 'POST',
      body: JSON.stringify({ type, elder_id })
    })
}
