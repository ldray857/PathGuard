import type { AlertLevel, CircularFence, QualityFlag, UserRole } from '@/types/api'

export const ROLE_META: Record<
  UserRole,
  { label: string; badgeClass: string; summary: string }
> = {
  elder: {
    label: '老人本人',
    badgeClass: 'bg-zju-50 text-zju-800 border-zju-200',
    summary: '可查看本人位置、轨迹与健康事件，发起 SOS，管理授权与自动协助开关。'
  },
  family: {
    label: '授权家属',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-200',
    summary: '可查看已获授权的实时位置、轨迹和告警，维护自建常去地点并确认平安。'
  },
  worker: {
    label: '社区网格员',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    summary: '接单前仅见受邀任务摘要；接单后仅可查看最新位置与步道指引，无历史轨迹权限。'
  },
  doctor: {
    label: '社区医生',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    summary: '仅可读取获授权的心率与跌倒记录，数据库按列与 RLS 剥离一切空间坐标。'
  },
  admin: {
    label: '系统管理员',
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
    summary: '维护公共地图要素、账号与设备绑定；RLS 阻止访问个人轨迹与实时位置。'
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
    label: '一级提醒 · 偏离习惯走廊',
    shortLabel: '一级偏离',
    chipClass: 'bg-amber-50 text-amber-800 border-amber-200',
    panelClass: 'bg-gradient-to-br from-amber-50/95 to-white border-amber-200/90 text-amber-950',
    borderClass: 'border-l-amber-500',
    accentHex: '#D97706'
  },
  2: {
    code: 'L2',
    label: '二级警示 · 滞留或临近风险',
    shortLabel: '二级警示',
    chipClass: 'bg-orange-50 text-orange-800 border-orange-200',
    panelClass: 'bg-gradient-to-br from-orange-50/95 to-white border-orange-200/90 text-orange-950',
    borderClass: 'border-l-orange-500',
    accentHex: '#EA580C'
  },
  3: {
    code: 'L3',
    label: '三级紧急 · 临水或求救事件',
    shortLabel: '三级紧急',
    chipClass: 'bg-red-50 text-red-700 border-red-200',
    panelClass: 'bg-gradient-to-br from-red-50/95 to-white border-red-200/90 text-red-950',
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
  deviation: '持续偏离习惯走廊',
  continuous_deviation: '连续 3 点偏离走廊',
  stay_stranger: '陌生地点滞留超过 310 秒',
  loitering: '陌生地点滞留 (>= 310s)',
  dwelling: '陌生地点滞留',
  wandering: '疑似原地徘徊',
  near_danger: '临近无护栏临水区 (<= 15m)',
  forbidden_zone: '进入临水禁入区',
  enter_forbidden: '进入临水禁入区',
  in_forbidden: '进入临水禁入区',
  sos: '收到手表 SOS 求救信号',
  fall: '检测到疑似跌倒事件',
  offline: '手表超过 2 分钟未上报'
}

const ACTION_LABELS: Record<string, string> = {
  triggered: '首次触发',
  trigger: '首次触发',
  created: '创建告警',
  escalated: '等级升级',
  upgrade: '等级升级',
  updated: '状态更新',
  auto_assist: '自动发起社区协助',
  assist_dispatched: '已自动派单邀请',
  assist_requested: '申请社区协助',
  task_created: '已邀请值班网格员',
  accepted: '网格员接单',
  task_accepted: '网格员接单',
  feedback: '现场反馈',
  confirmed_safe: '确认平安',
  closed: '告警关闭',
  auto_resolved: '回归走廊自动关闭',
  resolved: '已解除'
}

const SCOPE_LABELS: Record<string, string> = {
  location: '实时位置',
  tracks: '历史轨迹',
  track: '历史轨迹',
  health: '健康事件',
  assist: '代为申请协助',
  alert: '告警通知',
  alerts: '告警通知',
  confirm_safe: '确认平安',
  full: '完整照护权限'
}

const PLACE_TYPE_LABELS: Record<string, string> = {
  home: '家庭住址',
  market: '常去菜场',
  park: '休闲公园',
  hospital: '社区医院',
  shop: '常用商店',
  other: '其他常去点'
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
  if (!iso) return '无记录'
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
  return `${lon.toFixed(6)}, ${lat.toFixed(6)}`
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
