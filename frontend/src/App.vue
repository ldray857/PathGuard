<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { ShieldCheck, ChevronDown, MapPin, Radio, LogOut } from 'lucide-vue-next'
import { login, logout } from './api/client'
import ToastHost from './components/ToastHost.vue'
import { usePathGuardStore } from './stores/pathguard'
import { formatTimeShort, formatDayType } from './utils/format'
import type { UserRole } from './types/api'
import './styles/workspace.css'

const MapCanvas = defineAsyncComponent(() => import('./components/MapCanvas.vue'))
const HealthTab = defineAsyncComponent(() => import('./components/HealthTab.vue'))
const ManagementTab = defineAsyncComponent(() => import('./components/ManagementTab.vue'))
const AccessTab = defineAsyncComponent(() => import('./components/AccessTab.vue'))
const AlertsTab = defineAsyncComponent(() => import('./components/AlertsTab.vue'))
const TasksTab = defineAsyncComponent(() => import('./components/TasksTab.vue'))
const Comparison = defineAsyncComponent(() => import('./components/map/SpatialComparisonCard.vue'))
const DemoBar = defineAsyncComponent(() => import('./components/DemoBar.vue'))
const Records = defineAsyncComponent(() => import('./components/Records.vue'))
const SpatialEditor = defineAsyncComponent(() => import('./components/SpatialEditor.vue'))
const s = usePathGuardStore()
const roles: Record<UserRole, string> = {
  family: '家属',
  elder: '老人',
  worker: '网格员',
  doctor: '医生',
  admin: '管理员'
}
const pg = computed(() => s.dataMode === 'postgres')
const role = computed(() => s.currentRole)
const family = computed(() => role.value === 'family')
const elder = computed(() => role.value === 'elder')
const pages = computed(
  () =>
    ({
      family: [
        '实时守护',
        ...(pg.value && s.permissions.can_view_location ? ['行程与走廊'] : []),
        ...(s.permissions.can_view_location ? ['常去地点'] : [])
      ],
      elder: ['我的守护', '授权与走廊'],
      doctor: ['健康监测'],
      worker: pg.value ? ['协助任务', '值班位置'] : ['协助任务'],
      admin: pg.value ? ['空间设施', '设备与绑定', '账号管理'] : ['空间设施']
    })[role.value]
)
const page = ref(0)
const mobileView = ref(1)
const current = computed(() => pages.value[page.value] || pages.value[0])
const ready = ref(false),
  demo = ref(false),
  playingTools = ref(false),
  loading = ref(true)
const uid = ref<number>(),
  credential = ref(''),
  error = ref('')
const latest = computed(() => s.effectiveLatestState)
const person = computed(() => s.elders.find((e) => e.elder_id === s.selectedElderId))
const canPlay = computed(
  () =>
    demo.value &&
    s.simState?.playback_enabled &&
    (family.value || elder.value) &&
    s.permissions.can_view_location
)
const multi = computed(() => family.value && pg.value && demo.value && s.elders.length > 1)
const withMap = computed(
  () =>
    role.value === 'worker' ||
    (role.value === 'admin' && !page.value) ||
    (family.value && s.permissions.can_view_location)
)
const routeEditor = ref<{ load: () => Promise<void> }>()
const account = ref<HTMLDetailsElement>()
function resetLayers() {
  const spatial = role.value === 'admin' || role.value === 'worker'
  Object.assign(s.layers, {
    road: false,
    poi: false,
    boundary: false,
    water: false,
    waterway: false,
    corridor: !spatial,
    circularFence: false,
    familiarPlaces: current.value === '常去地点',
    dangerZones: true,
    walkways: spatial,
    tracks: !spatial,
    workers: spatial,
    guidance: role.value === 'worker'
  })
  mobileView.value = 1
  s.closeMapPopover()
  s.pickPlaceMode = false
  s.pickedCoord = null
  s.showAll = false
}
watch(
  () => s.currentUserId,
  () => {
    page.value = 0
    playingTools.value = false
  }
)
watch([current, role, () => s.selectedElderId], resetLayers, { immediate: true })
watch(
  () => s.activeMapPopover,
  (v, old) => {
    if (v === 'compare' || old === 'compare') s.layers.circularFence = v === 'compare'
  }
)
watch(
  () => multi.value && (s.showAll || playingTools.value),
  (active, _, stop) => {
    if (!active) return
    let pending = false
    async function poll() {
      if (pending || document.hidden) return
      pending = true
      try {
        await s.refreshWalkers()
      } finally {
        pending = false
      }
    }
    void poll()
    const id = setInterval(poll, 1500)
    stop(() => clearInterval(id))
  }
)
async function enter() {
  loading.value = true
  error.value = ''
  try {
    const mode = await fetch('/api/auth/mode')
    if (!mode.ok) throw Error('无法获取服务模式')
    demo.value = (await mode.json()).demo
    if (demo.value) uid.value = 201
    if (!uid.value || (!demo.value && !credential.value)) return
    await login(uid.value, credential.value)
    s.currentUserId = uid.value
    await s.bootstrap()
    if (s.backendError) throw Error(s.backendError)
    ready.value = true
  } catch (e) {
    error.value = e instanceof Error ? e.message : '登录失败'
  } finally {
    credential.value = ''
    loading.value = false
  }
}
function expire() {
  s.cleanup()
  ready.value = false
  error.value = '登录已过期，请重新登录'
}
async function leave() {
  s.cleanup()
  try {
    await logout()
  } finally {
    location.reload()
  }
}
function dismiss(e: Event) {
  if (account.value && !account.value.contains(e.target as Node)) account.value.open = false
}
onMounted(() => {
  window.addEventListener('pg-expired', expire)
  document.addEventListener('click', dismiss)
  void enter()
})
onUnmounted(() => {
  window.removeEventListener('pg-expired', expire)
  document.removeEventListener('click', dismiss)
  s.cleanup()
})
</script>
<template>
  <div class="work">
    <form v-if="!ready" class="login sheet" @submit.prevent="enter">
      <ShieldCheck :size="34" />
      <h1>知归 · {{ loading ? '连接中' : '登录' }}</h1>
      <template v-if="!demo && !loading"
        ><label>账号编号<input v-model.number="uid" type="number" min="1" required /></label>
        <label
          >登录凭据<input
            v-model="credential"
            type="password"
            autocomplete="current-password"
            required /></label
      ></template>
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="!loading" class="primary">{{ demo ? '重新连接' : '登录' }}</button>
    </form>
    <template v-else>
      <header class="mast">
        <strong><ShieldCheck :size="24" />知归</strong>
        <nav>
          <button
            v-for="(label, i) in pages"
            :key="label"
            :aria-current="current === label ? 'page' : undefined"
            @click="page = i"
          >
            {{ label }}
          </button>
        </nav>
        <span class="grow"></span>
        <button v-if="s.sseState !== 'open'" class="warn" @click="s.bootstrap()">重新连接</button>
        <button
          v-if="canPlay"
          class="tool"
          :aria-pressed="playingTools"
          @click="playingTools = !playingTools"
        >
          <Radio :size="15" />演示控制
        </button>
        <details ref="account" class="account" @keydown.esc="account!.open = false">
          <summary aria-label="切换演示账号与角色">
            <small v-if="demo">演示身份</small>{{ s.currentUser.name }}<ChevronDown :size="14" />
          </summary>
          <div class="menu">
            <b>{{ roles[role] }} · #{{ s.currentUserId }} · {{ pg ? 'PostGIS' : 'Mock' }}</b>
            <template v-if="demo"
              ><section v-for="(label, r) in roles" :key="r">
                <h4>{{ label }}</h4>
                <button
                  v-for="u in s.users.filter((u) => u.role === r)"
                  :key="u.user_id"
                  role="option"
                  :aria-selected="u.user_id === s.currentUserId"
                  :disabled="s.loading"
                  @click="
                    () => {
                      account!.open = false
                      s.switchUser(u.user_id)
                    }
                  "
                >
                  {{ u.name }} <small>{{ u.community }} #{{ u.user_id }}</small>
                </button>
              </section></template
            >
            <button v-else @click="leave"><LogOut :size="16" />退出登录</button>
          </div>
        </details>
      </header>
      <ToastHost />
      <p v-if="s.backendError" role="alert">{{ s.backendError }}</p>
      <main
        :data-view="mobileView"
        :class="{
          split: withMap,
          doctor: role === 'doctor',
          worker: role === 'worker' && !page,
          senior: elder
        }"
        :key="s.currentUserId"
      >
        <div v-if="withMap" class="canvas">
          <MapCanvas :demo="demo" :key="s.selectedElderId" @reset="resetLayers" />
        </div>
        <aside v-if="role === 'doctor'">
          <h2>已授权老人 · {{ s.elders.length }}</h2>
          <button
            v-for="e in s.elders"
            :key="e.elder_id"
            :aria-pressed="e.elder_id === s.selectedElderId"
            @click="s.focusPerson(e.elder_id)"
          >
            {{ e.name }} <small>{{ e.community }}</small>
          </button>
        </aside>
        <div v-if="withMap" class="mobile-view">
          <button
            v-for="(v, i) in ['地图', '分屏', '详情']"
            :key="v"
            :aria-pressed="mobileView === i"
            @click="mobileView = i"
          >
            {{ v }}
          </button>
        </div>
        <article class="panel" aria-label="运行与权限操作面板" :key="current + '-' + s.selectedElderId">
          <template v-if="role === 'doctor'">
            <h1>{{ person ? person.name + ' · 健康档案' : '暂无健康授权' }}</h1>
            <HealthTab v-if="person" />
          </template>
          <template v-else-if="role === 'admin'">
            <SpatialEditor v-if="!page && pg" />
            <p v-else-if="!pg">模拟模式仅展示公共地图，维护功能需要连接 PostgreSQL。</p>
            <template v-else
              ><ManagementTab v-if="page === 1" devices-only /><Records
                :mode="page === 1 ? 'bindings' : 'users'"
            /></template>
          </template>
          <template v-else-if="role === 'worker'">
            <h1>{{ current }}</h1>
            <TasksTab v-if="!page" /><ManagementTab v-else />
          </template>
          <template v-else-if="!s.elders.length"
            ><h2>暂无可查看的老人</h2>
            <p>请核对账号和授权范围。</p></template
          >
          <template v-else>
            <section class="subject">
              <div>
                <select
                  v-if="family"
                  aria-label="选择老人"
                  :value="s.selectedElderId"
                  :disabled="s.switchingScene"
                  @change="s.focusPerson(Number(($event.target as HTMLSelectElement).value))"
                >
                  <option v-for="e in s.elders" :key="e.elder_id" :value="e.elder_id">{{ e.name }}</option>
                </select>
                <b v-else>{{ person?.name }}</b
                ><small><MapPin :size="13" />{{ person?.community }}</small>
                <button
                  v-if="multi && !page && s.permissions.can_view_location"
                  class="tool ml-auto"
                  @click="s.showAll = !s.showAll"
                >
                  {{ s.showAll ? '返回单人' : '多人总览' }}
                </button>
              </div>
              <div v-if="s.permissions.can_view_location && !s.showAll" class="telemetry">
                <span :class="{ warn: latest?.offline }">{{
                  latest?.offline ? '手表离线' : latest?.last_reported_at ? '手表在线' : '等待上报'
                }}</span>
                <span
                  >有效定位 {{ latest?.last_valid_at ? formatTimeShort(latest.last_valid_at) : '暂无' }}</span
                >
                <span v-if="latest?.battery != null">电量 {{ latest.battery }}%</span>
              </div>
            </section>
            <template v-if="s.showAll"
              ><button
                class="fleet"
                v-for="w in s.walkers"
                :key="w.elder_id"
                @click="s.focusPerson(w.elder_id)"
              >
                {{ s.elders.find((e) => e.elder_id === w.elder_id)?.name }}
                <span
                  >{{ w.offline ? '离线' : w.level ? 'L' + w.level : '无告警' }} ·
                  {{ Math.round((100 * w.current_index) / Math.max(1, w.total_points - 1)) }}%</span
                >
              </button></template
            >
            <template v-else-if="!page">
              <AlertsTab />
              <section
                v-if="
                  family &&
                  s.permissions.can_view_location &&
                  !s.activeAlert &&
                  s.overview?.habit_corridors.features.length
                "
                class="routes"
              >
                <h2>常走路线</h2>
                <div v-for="r in s.overview.habit_corridors.features" :key="r.properties.corridor_id">
                  <span>{{ r.properties.route_name }}</span>
                  <small
                    >{{ formatDayType(r.properties.day_type) }} {{ r.properties.start_time?.slice(0, 5) }}–{{
                      r.properties.end_time?.slice(0, 5)
                    }}</small
                  >
                </div>
              </section>
              <template v-if="family && s.permissions.can_view_location">
                <button
                  class="fleet"
                  aria-label="展开习惯走廊与圆形围栏对比"
                  @click="s.toggleMapPopover('compare')"
                >
                  围栏对比 <ChevronDown :size="16" />
                </button>
                <Comparison v-if="s.activeMapPopover === 'compare'" />
              </template>
              <TasksTab v-if="s.tasks.length" :demo="playingTools && canPlay" />
              <template v-if="elder"
                ><HealthTab />
                <details v-if="s.canSeeElderLocation">
                  <summary>查看当前位置</summary>
                  <div class="h-72 relative isolate">
                    <MapCanvas :demo="demo" @reset="resetLayers" />
                  </div></details
              ></template>
            </template>
            <template v-else-if="current === '行程与走廊'"
              ><Records ref="routeEditor" mode="corridors" /><ManagementTab @review="routeEditor?.load()"
            /></template>
            <template v-else><AccessTab /><Records v-if="elder && pg" mode="corridors" /></template>
          </template>
        </article>
      </main>
      <DemoBar :group="page === 0" v-if="canPlay && playingTools" />
    </template>
  </div>
</template>
