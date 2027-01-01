export type DataMode = 'mock' | 'postgres'
export type UserRole = 'elder' | 'family' | 'worker' | 'admin'
export type QualityFlag = 'valid' | 'pending' | 'drift'
export type AlertLevel = 1 | 2 | 3
export type AlertStatus = 'open' | 'active' | 'closed' | string
export type SimulationStatus = 'idle' | 'running' | 'playing' | 'paused' | 'finished' | 'completed' | string
export type InjectionType = 'drift' | 'disconnect' | 'reconnect' | 'assist' | 'sos' | 'fall' | 'return_corridor'
export type AccessScope = 'location' | 'tracks' | 'health' | 'assist' | 'alert' | string

export type RescuePhase =
  | 'none'
  | 'waiting_worker'
  | 'escorting_home'
  | 'taxi_to_hospital'
  | 'completed_home'
  | 'arrived_hospital'

export type RescueAssistType = 'none' | 'normal' | 'sos'

export interface RescueState {
  phase: RescuePhase
  assist_type: RescueAssistType
  worker_id: number | null
  worker_name: string | null
  worker_lon: number | null
  worker_lat: number | null
  destination_type: 'home' | 'hospital' | null
  destination_name: string | null
  destination_lon: number | null
  destination_lat: number | null
  transport: 'walk' | 'taxi' | null
  eta_seconds: number | null
  remaining_m: number | null
  route_coords: [number, number][]
  completed_at: string | null
  message: string | null
}

export interface NearbyWorker {
  user_id: number
  name: string
  community?: string | null
  on_duty: boolean
  lon: number
  lat: number
  distance_m: number
  recorded_at?: string | null
  heading_deg?: number | null
  assigned?: boolean
}

export interface NearbyWorkersResponse {
  elder_id: number
  elder_lon: number | null
  elder_lat: number | null
  radius_m: number
  computed_at: string
  next_refresh_at?: string | null
  next_refresh_seconds?: number
  refresh_interval_seconds: number
  workers: NearbyWorker[]
}

export interface HospitalPoi {
  id: string
  osm_type?: string
  osm_id?: number
  name: string
  district?: string | null
  address?: string | null
  category?: string
  kind?: string | null
  lon: number
  lat: number
  source?: string
  distance_m?: number | null
}

export interface NearestHospitalsResponse {
  origin_lon: number
  origin_lat: number
  hospitals: HospitalPoi[]
}

export interface GeoPoint {
  type: 'Point'
  coordinates: [number, number]
}

export interface GeoLineString {
  type: 'LineString'
  coordinates: [number, number][]
}

export interface GeoPolygon {
  type: 'Polygon'
  coordinates: [number, number][][]
}

export interface GeoMultiPolygon {
  type: 'MultiPolygon'
  coordinates: [number, number][][][]
}

export type GeoGeometry = GeoPoint | GeoLineString | GeoPolygon | GeoMultiPolygon

export interface GeoFeature<G extends GeoGeometry = GeoGeometry, P = Record<string, unknown>> {
  type: 'Feature'
  geometry: G
  properties: P
}

export interface GeoFeatureCollection<G extends GeoGeometry = GeoGeometry, P = Record<string, unknown>> {
  type: 'FeatureCollection'
  features: GeoFeature<G, P>[]
}

export interface HealthResponse {
  status: string
  data_mode: DataMode
}

export interface AppUser {
  user_id: number
  name: string
  role: UserRole
  community?: string | null
  elder_id?: number | null
  description?: string
  switchable?: boolean
}

export interface WalkerSummaryItem {
  elder_id: number
  name: string
  community?: string | null
  device_id?: number
  device_status?: string
  bound?: boolean
  auto_assist_enabled?: boolean
  status: SimulationStatus
  scenario: number
  current_index: number
  total_points: number
  sim_time: string | null
  active_alert_level: AlertLevel | null
  offline: boolean
  rescue?: RescueState | null
  point?: GeoPoint | null
}

export interface WorkerDutyState {
  registered: boolean
  on_duty: boolean
  lon?: number | null
  lat?: number | null
  recorded_at?: string | null
}

export interface UserPermissions {
  can_view_location: boolean
  can_view_tracks: boolean
  can_view_health: boolean
  can_confirm_safe: boolean
  can_manage_access: boolean
  can_request_assist: boolean
  can_manage_map?: boolean
  can_accept_task?: boolean
}

export interface MeResponse {
  user: AppUser
  permissions?: string[] | Partial<UserPermissions>
  data_mode: DataMode
}

export interface ElderInfo {
  elder_id: number
  user_id?: number
  name: string
  community?: string | null
  auto_assist_enabled: boolean
  device_id?: number | null
  device_status?: string | null
}

export interface LatestState {
  elder_id?: number
  last_reported_at: string | null
  last_valid_at: string | null
  geom: GeoPoint | null
  battery: number | null
  quality_flag: QualityFlag | null
  offline: boolean
}

export interface HabitCorridorProps {
  corridor_id: number
  route_name: string
  day_type: string
  start_time: string
  end_time: string
  area_m2: number
}

export interface CircularFence {
  center: GeoPoint | [number, number] | { lon: number; lat: number }
  radius_m: number
  area_m2: number
}

export interface FamiliarPlaceProps {
  place_id: number
  name: string
  place_type: string
  radius_m: number
  created_by: number
  created_by_name?: string
}

export interface AlertItem {
  alert_id: number
  elder_id: number
  elder_name?: string
  level: AlertLevel
  reason: string[]
  status: AlertStatus
  geom?: GeoPoint | null
  created_at: string
  updated_at: string
  task_id?: number | null
  active_task_id?: number | null
}

export interface AlertHistoryItem {
  history_id: number
  alert_id: number
  changed_at: string
  level: AlertLevel
  reason: string[]
  action: string
  actor_id: number | null
  actor_name?: string | null
  note?: string | null
}

export interface TaskGuidance {
  azimuth_deg: number
  direction_zh: string
  distance_m: number
  nearest_walkway_name: string | null
  nearest_walkway_point: GeoPoint | null
  walk_path?: GeoLineString | null
  walk_path_m?: number | null
  distance_to_walkway_m: number | null
  summary_text: string
}

export interface AssistTask {
  task_id: number
  alert_id: number
  elder_id?: number
  elder_name?: string | null
  community: string
  alert_level?: AlertLevel
  alert_reason?: string[]
  level?: AlertLevel
  event_type?: string
  reasons?: string[]
  requested_by: number | null
  requested_by_name?: string | null
  assignee_id: number | null
  assignee_name?: string | null
  candidate_ids?: number[]
  is_candidate?: boolean
  is_assignee?: boolean
  accepted_at: string | null
  end_time: string | null
  result: string | null
  status?: string
  created_at?: string
  elder_latest?: LatestState | null
  guidance?: TaskGuidance | null
}

export interface ElderOverview {
  elder: ElderInfo
  latest_state: LatestState | null
  habit_corridors: GeoFeatureCollection<GeoMultiPolygon | GeoPolygon, HabitCorridorProps>
  corridor_area_m2?: number
  in_corridor?: boolean | null
  in_circular_fence?: boolean | null
  distance_to_corridor_m?: number | null
  distance_to_danger_m?: number | null
  distance_to_home_m?: number | null
  circular_fence: CircularFence | null
  familiar_places: GeoFeatureCollection<GeoPoint, FamiliarPlaceProps>
  active_alert: AlertItem | null
  active_task: AssistTask | null
  rescue?: RescueState | null
  permissions: UserPermissions
}

export interface TrackPointProps {
  recorded_at: string
  received_at?: string
  quality_flag: QualityFlag
  battery: number | null
  distance_to_corridor_m: number | null
  in_corridor: boolean | null
  in_circular_fence: boolean | null
  distance_to_danger_m: number | null
  speed_mps: number | null
  trip_id?: number | null
}

export interface TrackSummary {
  total_points: number
  valid_points?: number
  pending_points?: number
  drift_points?: number
  max_distance_to_corridor_m?: number | null
  min_distance_to_danger_m?: number | null
  outside_corridor_points?: number
  outside_circular_fence_points?: number
  outside_corridor_count?: number
  outside_circle_count?: number
  corridor_area_m2?: number
  circular_fence_area_m2?: number
}

export interface TracksResponse {
  points: GeoFeatureCollection<GeoPoint, TrackPointProps>
  line: GeoFeature<GeoLineString, Record<string, unknown>> | null
  summary?: TrackSummary | null
}

export interface DangerZoneProps {
  zone_id: number
  name?: string
  zone_type: string
  is_forbidden: boolean
  area_m2?: number
}

export interface WalkwayProps {
  path_id: number
  name: string
  length_m?: number
}

export interface WorkerProps {
  user_id: number
  name: string
  community?: string
  on_duty: boolean
  recorded_at?: string
}

export interface MapLayersResponse {
  danger_zones: GeoFeatureCollection<GeoPolygon | GeoMultiPolygon, DangerZoneProps>
  walkways: GeoFeatureCollection<GeoLineString, WalkwayProps>
  workers: GeoFeatureCollection<GeoPoint, WorkerProps>
}

export interface CareAccessRecord {
  elder_id: number
  user_id: number
  user_name?: string
  user_role?: UserRole
  scope: AccessScope
  valid_from?: string | null
  valid_until?: string | null
}

export interface HealthEvent {
  event_id: number
  elder_id?: number
  binding_id?: number
  recorded_at: string
  event_type: 'heart_rate' | 'fall' | 'sos' | string
  value?: number | string | null
  note?: string | null
  geom?: GeoPoint | null
}

export interface SimulationState {
  elder_id?: number
  scenario?: number
  first_deviation?: number | null
  playback_enabled: boolean
  status: SimulationStatus
  speed: number
  current_index: number
  total_points: number
  sim_time: string | null
  offline: boolean
  last_reported_at: string | null
  in_corridor: boolean | null
  in_circular_fence: boolean | null
  distance_to_corridor_m: number | null
  distance_to_danger_m: number | null
  distance_to_home_m: number | null
  circular_fence_area_m2: number | null
  corridor_area_m2: number | null
  active_alert_level: AlertLevel | null
  rescue?: RescueState | null
}

export interface ConcurrentAcceptOutcome {
  user_id: number
  name?: string
  status_code?: number
  accepted?: boolean
  success?: boolean
  message?: string
  detail?: string
}

export interface ConcurrentAcceptDemoResponse {
  task_id: number
  winner_id?: number | null
  winner_name?: string | null
  results: ConcurrentAcceptOutcome[]
  summary?: string
}

export interface ActionMessageResponse<T = Record<string, unknown>> {
  ok: boolean
  message: string
  data?: T
}

export interface SseEventEnvelope {
  type: 'tick' | 'alert' | 'task' | 'status' | string
  data: unknown
}
