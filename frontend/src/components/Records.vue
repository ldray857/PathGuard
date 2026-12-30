<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { api, request } from '@/api/client'
import { usePathGuardStore } from '@/stores/pathguard'
import type { AppUser, UserRole } from '@/types/api'
import { formatDateTimeCompact } from '@/utils/format'
interface Binding {
  binding_id: number
  elder_id: number
  device_id: number
  bind_time: string
  unbind_time: string | null
}
interface Corridor {
  corridor_id: number
  route_name: string
  day_type: string
  start_time: string
  end_time: string
  area_m2: number | null
}
const props = defineProps<{ mode: 'users' | 'bindings' | 'corridors' }>()
const s = usePathGuardStore()
const actor = s.currentUserId,
  elder = s.selectedElderId
const bindings = ref<Binding[]>([]),
  routes = ref<Corridor[]>([])
const users = ref<AppUser[]>([])
const days: Record<string, string> = { daily: '每日', weekday: '工作日', weekend: '周末' }
const roles: Record<UserRole, string> = {
  family: '家属',
  elder: '老人',
  worker: '网格员',
  admin: '管理员'
}
const editing = ref<number>(),
  busy = ref(false),
  error = ref(''),
  filter = ref('')
const uid = ref<number>(),
  eid = ref<number>(),
  device = ref<number>(),
  time = ref('')
const role = ref<UserRole>('elder'),
  name = ref(''),
  community = ref(''),
  day = ref('daily'),
  start = ref('07:00'),
  end = ref('09:00')
const path = '/api/elders/' + elder + '/corridors'
let alive = true
onUnmounted(() => {
  alive = false
  s.highlightedCorridor = null
})
async function load() {
  if (props.mode === 'corridors') {
    routes.value = await request<Corridor[]>(path)
    return
  }
  users.value = await api.users()
  if (!alive || actor !== s.currentUserId) return
  s.users = users.value
  if (props.mode === 'bindings') bindings.value = await request<Binding[]>('/api/manage/bindings')
}
defineExpose({ load })
onMounted(() => load().catch((e) => (error.value = e.message)))
function reset() {
  editing.value = uid.value = eid.value = device.value = undefined
  name.value = community.value = time.value = error.value = ''
}
async function write(url: string, method: string, data?: object) {
  if (busy.value || !alive || actor !== s.currentUserId) return
  busy.value = true
  error.value = ''
  try {
    await request(url, { method, body: data ? JSON.stringify(data) : undefined })
    if (!alive || actor !== s.currentUserId) return
    reset()
    s.notify('已保存', 'success')
    await Promise.all([load(), s.refreshDynamicData(true)])
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败'
  } finally {
    busy.value = false
  }
}
function save() {
  const id = editing.value
  if (props.mode === 'users') {
    const profile = { name: name.value, community: community.value }
    return id
      ? write('/api/manage/users/' + id, 'PUT', profile)
      : write('/api/manage/users', 'POST', {
          ...profile,
          role: role.value,
          user_id: uid.value,
          elder_id: role.value === 'elder' ? eid.value : undefined
        })
  }
  if (props.mode === 'bindings') {
    const raw = time.value.trim()
    if (!raw) {
      error.value = '请选择时间'
      return
    }
    const t = raw.length === 16 ? raw + ':00+08:00' : /[zZ]|[+-]\d{2}:\d{2}$/.test(raw) ? raw : raw + '+08:00'
    return id
      ? write('/api/manage/bindings/' + id, 'PATCH', { unbind_time: t })
      : write('/api/manage/bindings', 'POST', { device_id: device.value, elder_id: eid.value, bind_time: t })
  }
  if (start.value && end.value && start.value >= end.value) {
    error.value = '结束时间必须晚于开始时间'
    return
  }
  return write(id ? path + '/' + id : path, id ? 'PATCH' : 'POST', {
    route_name: name.value,
    day_type: day.value,
    start_time: start.value,
    end_time: end.value
  })
}
function remove(c: Corridor) {
  if (confirm('删除走廊「' + c.route_name + '」的这个时段？'))
    void write(path + '/' + c.corridor_id, 'DELETE')
}
const visible = computed(() => users.value.filter((u) => !filter.value || u.role === filter.value))
</script>
<template>
  <section class="records">
    <h2>{{ mode === 'users' ? '账号管理' : mode === 'bindings' ? '设备绑定' : '习惯走廊' }}</h2>
    <form class="sheet" @submit.prevent="save">
      <template v-if="mode === 'users'">
        <label
          >账号编号<input type="number" min="1" required v-model.number="uid" :disabled="!!editing"
        /></label>
        <label
          >角色<select v-model="role" :disabled="!!editing">
            <option v-for="(label, r) in roles" :key="r" :value="r">{{ label }}</option>
          </select></label
        >
        <label v-if="role === 'elder' && !editing"
          >老人编号<input required type="number" min="1" v-model.number="eid"
        /></label>
        <label>姓名<input v-model.trim="name" required /></label
        ><label>社区<input v-model.trim="community" required /></label>
        <small>新增账号后需在服务端配置登录凭据。</small>
      </template>
      <template v-else-if="mode === 'bindings'">
        <template v-if="!editing"
          ><label
            >老人<select required v-model="eid">
              <option v-for="u in users.filter((u) => u.elder_id)" :key="u.user_id" :value="u.elder_id">
                {{ u.name }} #{{ u.elder_id }}
              </option>
            </select></label
          >
          <label>设备编号<input v-model.number="device" type="number" min="1" required /></label
        ></template>
        <label
          >{{ editing ? '解绑 #' + editing : '绑定' }}时间（北京时间）<input
            type="datetime-local"
            v-model="time"
            required
        /></label>
      </template>
      <template v-else>
        <label>路线名称<input v-model.trim="name" required placeholder="与历史样本路线名一致" /></label>
        <label
          >适用日期<select v-model="day">
            <option v-for="(text, k) in days" :value="k" :key="k">{{ text }}</option>
          </select></label
        >
        <label>开始<input type="time" v-model="start" required /></label
        ><label>结束<input type="time" v-model="end" required /></label>
      </template>
      <div>
        <button class="primary" :disabled="busy">
          {{
            editing
              ? mode === 'bindings'
                ? '确认解绑'
                : '保存修改'
              : mode === 'users'
                ? '新建账号'
                : mode === 'bindings'
                  ? '新建绑定'
                  : '新增走廊'
          }}
        </button>
        <button v-if="editing" class="tool" type="button" @click="reset">取消</button>
      </div>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="mode === 'users'">
      <select aria-label="按角色筛选" v-model="filter">
        <option value="">全部角色</option>
        <option v-for="(label, r) in roles" :key="r" :value="r">{{ label }}</option>
      </select>
      <div class="entry" v-for="u in visible" :key="u.user_id">
        <b>#{{ u.user_id }}　{{ u.name }}</b
        ><span>{{ roles[u.role] }} · {{ u.community }}</span>
        <button
          class="tool"
          @click="
            () => {
              error = ''
              editing = uid = u.user_id
              role = u.role
              name = u.name
              community = u.community || ''
              $el.scrollIntoView({ block: 'start' })
            }
          "
        >
          编辑
        </button>
      </div>
    </template>
    <template v-else-if="mode === 'bindings'">
      <div class="entry" v-for="b in bindings" :key="b.binding_id">
        <b
          >#{{ b.binding_id }}　{{ users.find((u) => u.elder_id === b.elder_id)?.name || b.elder_id }} · 设备
          {{ b.device_id }}</b
        >
        <span
          >{{ formatDateTimeCompact(b.bind_time) }} 至
          {{ b.unbind_time ? formatDateTimeCompact(b.unbind_time) : '未设结束时间' }}</span
        >
        <button
          v-if="!b.unbind_time"
          class="tool"
          @click="
            () => {
              error = ''
              editing = b.binding_id
              time = ''
              $el.scrollIntoView({ block: 'start' })
            }
          "
        >
          解绑
        </button>
      </div>
    </template>
    <template v-else>
      <div class="entry" v-for="c in routes" :key="c.corridor_id">
        <button
          v-if="s.currentRole === 'family' && c.area_m2"
          class="tool"
          :aria-pressed="s.highlightedCorridor === c.corridor_id"
          @click="
            () => {
              s.layers.corridor = true
              s.highlightedCorridor = s.highlightedCorridor === c.corridor_id ? null : c.corridor_id
            }
          "
        >
          {{ c.route_name }} · {{ days[c.day_type] }}
        </button>
        <b v-else>{{ c.route_name }} · {{ days[c.day_type] }}</b>
        <span
          >{{ c.start_time.slice(0, 5) }}–{{ c.end_time.slice(0, 5) }} ·
          {{ c.area_m2 == null ? '尚未生成' : Math.round(c.area_m2) + ' m²' }}</span
        >
        <div>
          <button
            class="tool"
            @click="
              () => {
                error = ''
                editing = c.corridor_id
                name = c.route_name
                start = c.start_time.slice(0, 5)
                end = c.end_time.slice(0, 5)
                day = c.day_type
                $el.scrollIntoView({ block: 'start' })
              }
            "
          >
            编辑
          </button>
          <button class="tool" @click="write('/api/corridors/' + c.corridor_id + '/rebuild', 'POST')">
            重算
          </button>
          <button class="tool" @click="remove(c)">删除</button>
        </div>
      </div></template
    >
  </section>
</template>
