import type { AlertLevel, CircularFence, QualityFlag, RescuePhase, UserRole } from '@/types/api'

export const ROLE_META: Record<
  UserRole,
  { label: string; shortTag: string; badgeClass: string; avatarClass: string }
> = {
  elder: {
    label: '老人',
    shortTag: '老人',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-200',
    avatarClass: 'bg-sky-700 text-white'
  },
  family: {
    label: '家属',
    shortTag: '家属',
    badgeClass: 'bg-zju-50 text-zju-800 border-zju-200',
    avatarClass: 'bg-zju-800 text-white'
  },
  worker: {
    label: '网格员',
    shortTag: '网格员',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    avatarClass: 'bg-amber-600 text-white'
  },
  admin: {
    label: '管理员',
    shortTag: '管理员',
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
    avatarClass: 'bg-slate-800 text-white'
  }
}

export const RESCUE_PHASE_META: Record<
  RescuePhase,
  { label: string; badgeClass: string; dotClass: string }
> = {
  none: { label: '日常监测', badgeClass: 'bg-slate-100 text-slate-600', dotClass: 'bg-slate-400' },
  waiting_worker: {
    label: '网格员赶往中',
    badgeClass: 'bg-amber-100 text-amber-900 border-amber-200',
    dotClass: 'bg-amber-500'
  },
  escorting_home: {
    label: '正在护送回家',
    badgeClass: 'bg-zju-100 text-zju-900 border-zju-200',
    dotClass: 'bg-zju-600'
  },
  taxi_to_hospital: {
    label: '打车送医中',
    badgeClass: 'bg-rose-100 text-rose-900 border-rose-200',
    dotClass: 'bg-rose-500'
  },
  completed_home: {
    label: '已护送回家',
    badgeClass: 'bg-zju-50 text-zju-800 border-zju-200',
    dotClass: 'bg-zju-800'
  },
  arrived_hospital: {
    label: '已抵达医院',
    badgeClass: 'bg-sky-100 text-sky-900 border-sky-200',
    dotClass: 'bg-sky-600'
  }
}

export const ALERT_LEVEL_META: Record<
  AlertLevel,
  {
    code: string
    label: string
    shortLabel: string
    chipClass: string
    panelClass: string
    borderClass: string
    accentHex: string
  }
> = {
  1: {
    code: 'L1',
    label: '偏离日常路线',
    shortLabel: '一级偏离',
    chipClass: 'bg-amber-50 text-amber-800 border-amber-200',
    panelClass: 'bg-amber-50/75 border-amber-200/90 text-amber-950',
    borderClass: 'border-l-amber-500',
    accentHex: '#D97706'
  },
  2: {
    code: 'L2',
    label: '异常滞留或徘徊',
    shortLabel: '二级警示',
    chipClass: 'bg-orange-50 text-orange-800 border-orange-200',
    panelClass: 'bg-orange-50/80 border-orange-200/90 text-orange-950',
    borderClass: 'border-l-orange-500',
    accentHex: '#EA580C'
  },
  3: {
    code: 'L3',
    label: '紧急求助告警',
    shortLabel: '三级紧急',
    chipClass: 'bg-red-50 text-red-700 border-red-200',
    panelClass: 'bg-red-50/80 border-red-200/90 text-red-950',
    borderClass: 'border-l-red-600',
    accentHex: '#DC2626'
  }
}

export const QUALITY_META: Record<QualityFlag, { label: string; color: string; badgeClass: string }> = {
  valid: { label: '有效', color: '#003F88', badgeClass: 'bg-zju-50 text-zju-800 border-zju-200' },
  pending: { label: '待核', color: '#D97706', badgeClass: 'bg-amber-50 text-amber-800 border-amber-200' },
  drift: { label: '漂移', color: '#7C3AED', badgeClass: 'bg-violet-50 text-violet-800 border-violet-200' }
}

const REASON_LABELS: Record<string, string> = {
  deviation: '偏离日常路线',
  continuous_deviation: '持续偏离路线',
  stay_stranger: '陌生区域停留超过 5 分钟',
  loitering: '陌生区域停留',
  dwelling: '陌生区域停留',
  wandering: '沿路折返徘徊',
  near_danger: '靠近风险区域',
  forbidden_zone: '进入禁入区域',
  enter_forbidden: '进入禁入区域',
  in_forbidden: '进入禁入区域',
  assist: '发起普通求助',
  sos: 'SOS 紧急求助',
  fall: '检测到疑似跌倒',
  offline: '设备断联'
}

const ACTION_LABELS: Record<string, string> = {
  triggered: '触发告警',
  trigger: '触发告警',
  created: '发起告警',
  escalated: '告警升级',
  upgrade: '告警升级',
  updated: '状态更新',
  auto_assist: '已通知附近网格员',
  assist_dispatched: '已通知附近网格员',
  assist_requested: '发起社区协助',
  task_created: '派发协助工单',
  accepted: '网格员接单',
  task_accepted: '网格员接单',
  feedback: '现场反馈',
  confirmed_safe: '确认平安',
  closed: '已关闭',
  auto_resolved: '回到路线，已解除',
  resolved: '已解除'
}

const SCOPE_LABELS: Record<string, string> = {
  location: '实时位置',
  tracks: '历史轨迹',
  track: '历史轨迹',
  health: '心率与健康',
  assist: '社区协助',
  alert: '告警提醒',
  alerts: '告警提醒',
  confirm_safe: '确认平安',
  full: '全部权限'
}

const PLACE_TYPE_LABELS: Record<string, string> = {
  destination: '目的地',
  home: '住址',
  market: '菜场',
  park: '公园',
  hospital: '医院',
  shop: '商店',
  other: '其他'
}

export function formatReason(raw: string): string {
  return REASON_LABELS[raw] ?? raw
}

export function formatAction(raw: string): string {
  return ACTION_LABELS[raw] ?? raw
}

export function formatScope(raw: string): string {
  return SCOPE_LABELS[raw] ?? raw
}

export function formatPlaceType(raw: string): string {
  return PLACE_TYPE_LABELS[raw] ?? raw
}

export function formatDayType(raw: string): string {
  if (raw === 'daily') return '每日'
  if (raw === 'weekday') return '工作日'
  if (raw === 'weekend') return '周末'
  return raw
}

export function formatTimeShort(iso: string | null | undefined): string {
  if (!iso) return '--:--:--'
  if (/^\d{2}:\d{2}(:\d{2})?$/.test(iso)) {
    return iso.length === 5 ? `${iso}:00` : iso
  }
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) {
    const m = iso.match(/(\d{2}:\d{2}:\d{2})/)
    return m ? m[1] : iso
  }
  return d.toLocaleTimeString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}

export function formatDateTimeCompact(iso: string | null | undefined): string {
  if (!iso) return '--'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const day = d.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }).slice(5)
  return day + ' ' + formatTimeShort(iso)
}

export function formatMeters(m: number | null | undefined): string {
  if (m === null || m === undefined || !Number.isFinite(m)) return '--'
  if (m >= 1000) return `${(m / 1000).toFixed(2)} km`
  return `${Math.round(m)} m`
}

export function formatEta(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return '--'
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} 秒`
  const mins = Math.floor(seconds / 60)
  const rem = Math.round(seconds % 60)
  return rem > 0 ? `${mins} 分 ${rem} 秒` : `${mins} 分钟`
}

export function formatAreaWan(m2: number | null | undefined): string {
  if (m2 === null || m2 === undefined || !Number.isFinite(m2)) return '--'
  if (m2 >= 10000) return `${(m2 / 10000).toFixed(2)} 万 m²`
  return `${Math.round(m2).toLocaleString('zh-CN')} m²`
}

export function formatCoord(lon: number | null | undefined, lat: number | null | undefined): string {
  if (lon === null || lon === undefined || lat === null || lat === undefined) return '--'
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return '--'
  return `${lon.toFixed(5)}, ${lat.toFixed(5)}`
}

export function parseFenceCenter(fence: CircularFence | null): [number, number] | null {
  if (!fence?.center) return null
  const c = fence.center
  if (Array.isArray(c) && c.length >= 2 && Number.isFinite(c[0]) && Number.isFinite(c[1])) {
    return [c[1], c[0]]
  }
  if (
    typeof c === 'object' &&
    'type' in c &&
    c.type === 'Point' &&
    Array.isArray(c.coordinates) &&
    c.coordinates.length >= 2 &&
    Number.isFinite(c.coordinates[0]) &&
    Number.isFinite(c.coordinates[1])
  ) {
    return [c.coordinates[1], c.coordinates[0]]
  }
  if (
    typeof c === 'object' &&
    'lon' in c &&
    'lat' in c &&
    Number.isFinite(c.lon) &&
    Number.isFinite(c.lat)
  ) {
    return [c.lat, c.lon]
  }
  return null
}

export function pointToLatLng(
  geom: { type: 'Point'; coordinates: [number, number] } | null | undefined
): [number, number] | null {
  if (
    !geom ||
    geom.type !== 'Point' ||
    !Array.isArray(geom.coordinates) ||
    geom.coordinates.length < 2 ||
    !Number.isFinite(geom.coordinates[0]) ||
    !Number.isFinite(geom.coordinates[1])
  ) {
    return null
  }
  return [geom.coordinates[1], geom.coordinates[0]]
}
