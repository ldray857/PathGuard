import type { AlertLevel, CircularFence, QualityFlag, UserRole } from '@/types/api'

export const ROLE_META: Record<
  UserRole,
  { label: string; shortTag: string; badgeClass: string; avatarClass: string }
> = {
  elder: {
    label: '老人本人',
    shortTag: '老人端',
    badgeClass: 'bg-zju-50 text-zju-800 border-zju-200',
    avatarClass: 'bg-zju-800 text-white'
  },
  family: {
    label: '家属监护',
    shortTag: '家属',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-200',
    avatarClass: 'bg-sky-700 text-white'
  },
  worker: {
    label: '社区网格员',
    shortTag: '网格员',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    avatarClass: 'bg-amber-600 text-white'
  },
  doctor: {
    label: '社区医生',
    shortTag: '医生',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    avatarClass: 'bg-emerald-700 text-white'
  },
  admin: {
    label: '社区管理员',
    shortTag: '管理员',
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
    avatarClass: 'bg-slate-800 text-white'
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
    label: '一级提醒：偏离日常路线',
    shortLabel: '一级偏离',
    chipClass: 'bg-amber-50 text-amber-800 border-amber-200',
    panelClass: 'bg-amber-50/70 border-amber-200/90 text-amber-950',
    borderClass: 'border-l-amber-500',
    accentHex: '#D97706'
  },
  2: {
    code: 'L2',
    label: '二级警示',
    shortLabel: '二级警示',
    chipClass: 'bg-orange-50 text-orange-800 border-orange-200',
    panelClass: 'bg-orange-50/75 border-orange-200/90 text-orange-950',
    borderClass: 'border-l-orange-500',
    accentHex: '#EA580C'
  },
  3: {
    code: 'L3',
    label: '三级紧急告警',
    shortLabel: '三级紧急',
    chipClass: 'bg-red-50 text-red-700 border-red-200',
    panelClass: 'bg-red-50/75 border-red-200/90 text-red-950',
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
  continuous_deviation: '持续偏离日常路线',
  stay_stranger: '在陌生区域停留超过 5 分钟',
  loitering: '在陌生区域停留',
  dwelling: '在陌生区域停留',
  wandering: '疑似徘徊',
  near_danger: '临近公共风险区',
  forbidden_zone: '进入禁入区域',
  enter_forbidden: '进入禁入区域',
  in_forbidden: '进入禁入区域',
  sos: '手表 SOS 求助',
  fall: '手表检测到疑似跌倒',
  offline: '手表定位中断'
}

const ACTION_LABELS: Record<string, string> = {
  triggered: '触发告警',
  trigger: '触发告警',
  created: '产生告警',
  escalated: '告警升级',
  upgrade: '告警升级',
  updated: '状态更新',
  auto_assist: '自动呼叫社区协助',
  assist_dispatched: '自动呼叫社区协助',
  assist_requested: '发起社区协助',
  task_created: '已通知附近网格员',
  accepted: '网格员已接单',
  task_accepted: '网格员已接单',
  feedback: '到场核实反馈',
  confirmed_safe: '家属确认平安',
  closed: '告警已关闭',
  auto_resolved: '回到日常路线，自动解除',
  resolved: '告警已解除'
}

const SCOPE_LABELS: Record<string, string> = {
  location: '实时位置',
  tracks: '历史轨迹',
  track: '历史轨迹',
  health: '健康记录',
  assist: '社区协助',
  alert: '告警提醒',
  alerts: '告警提醒',
  confirm_safe: '确认平安',
  full: '全部照护权限'
}

const PLACE_TYPE_LABELS: Record<string, string> = {
  destination:'目的地',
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
  if (m === null || m === undefined || Number.isNaN(m)) return '--'
  if (m >= 1000) return `${(m / 1000).toFixed(2)} km`
  return `${m.toFixed(1)} m`
}

export function formatAreaWan(m2: number | null | undefined): string {
  if (m2 === null || m2 === undefined || Number.isNaN(m2)) return '--'
  if (m2 >= 10000) return `${(m2 / 10000).toFixed(2)} 万 m²`
  return `${Math.round(m2).toLocaleString('zh-CN')} m²`
}

export function formatCoord(lon: number, lat: number): string {
  return `${lon.toFixed(5)}, ${lat.toFixed(5)}`
}

export function parseFenceCenter(fence: CircularFence | null): [number, number] | null {
  if (!fence?.center) return null
  const c = fence.center
  if (Array.isArray(c) && c.length >= 2) {
    return [c[1], c[0]]
  }
  if (typeof c === 'object' && 'type' in c && c.type === 'Point' && Array.isArray(c.coordinates)) {
    return [c.coordinates[1], c.coordinates[0]]
  }
  if (typeof c === 'object' && 'lon' in c && 'lat' in c) {
    return [c.lat, c.lon]
  }
  return null
}

export function pointToLatLng(geom: { type: 'Point'; coordinates: [number, number] } | null | undefined): [number, number] | null {
  if (!geom || geom.type !== 'Point' || !Array.isArray(geom.coordinates)) return null
  return [geom.coordinates[1], geom.coordinates[0]]
}
