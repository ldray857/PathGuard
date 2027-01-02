<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import {
  Circle,
  Crosshair,
  Pencil,
  Pentagon,
  Plus,
  Route,
  ShieldAlert,
  Trash2,
  Undo2,
  Users
} from 'lucide-vue-next'
import {
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle
} from 'reka-ui'
import { api } from '@/api/client'
import { usePathGuardStore } from '@/stores/pathguard'

const emit = defineEmits<{
  'pick-start': []
  'pick-end': []
}>()

const s = usePathGuardStore()
const actor = s.currentUserId

type EditorTab = '风险区' | '参考步道' | '值班人员'
const mode = ref<EditorTab>('风险区')
const shape = ref<'圆形' | '多边形'>('圆形')
const name = ref('')
const id = ref<number>()
const radius = ref(15)
const forbidden = ref(false)
const error = ref('')
const busy = ref(false)
const pendingDeleteZone = ref<{ id: number; name: string } | null>(null)

const isLine = computed(() => mode.value === '参考步道')
const isCircle = computed(() => !isLine.value && shape.value === '圆形')
const minPoints = computed(() => (isLine.value ? 2 : isCircle.value ? 1 : 3))

function reset(keepPicking = false) {
  id.value = undefined
  name.value = ''
  error.value = ''
  forbidden.value = false
  s.drawing = []
  s.pickedCoord = null
  if (!keepPicking && s.pickPlaceMode) {
    s.pickPlaceMode = false
    emit('pick-end')
  }
}

watch(mode, () => reset())
watch(
  [mode, shape],
  () => {
    s.drawPolygon = mode.value === '风险区' && shape.value === '多边形'
  },
  { immediate: true }
)

onUnmounted(() => {
  s.drawPolygon = false
  s.drawing = []
  s.pickedCoord = null
  if (s.pickPlaceMode) {
    s.pickPlaceMode = false
    emit('pick-end')
  }
})

watch(
  () => s.pickedCoord,
  (p) => {
    if (!p || mode.value === '值班人员') return
    if (isCircle.value) {
      s.drawing = [[p.lon, p.lat]]
      s.pickPlaceMode = false
      emit('pick-end')
      return
    }
    const last = s.drawing[s.drawing.length - 1]
    if (last && Math.abs(last[0] - p.lon) < 1e-7 && Math.abs(last[1] - p.lat) < 1e-7) return
    s.drawing.push([p.lon, p.lat])
  }
)

function togglePick() {
  const next = !s.pickPlaceMode
  s.pickPlaceMode = next
  if (next) emit('pick-start')
  else emit('pick-end')
}

function undoPoint() {
  s.drawing.pop()
  s.pickedCoord = null
}

function editItem(key: number, title: string, points: number[][], restricted = false) {
  reset()
  id.value = key
  name.value = title
  forbidden.value = restricted
  shape.value = '多边形'
  s.drawing = points.map((p) => [p[0], p[1]])
  if (points.length) {
    s.referenceView = { point: [points[0][1], points[0][0]] }
  }
}

function askDelete(zoneId: number, zoneName: string) {
  error.value = ''
  pendingDeleteZone.value = { id: zoneId, name: zoneName }
}

async function save(removeId?: number) {
  if (busy.value || actor !== s.currentUserId) return
  const pts = s.drawing
  const key = removeId ?? id.value
  const url = (isLine.value ? 'walkways' : 'zones') + (key ? '/' + key : '')
  if (!removeId && !name.value.trim()) {
    error.value = '请填写名称'
    return
  }
  if (!removeId && pts.length < minPoints.value) {
    error.value = `请先在地图上选取至少 ${minPoints.value} 个点`
    return
  }
  const first = pts[0]
  const last = pts[pts.length - 1]
  const closedPts =
    first && last && Math.abs(first[0] - last[0]) < 1e-9 && Math.abs(first[1] - last[1]) < 1e-9
      ? pts
      : [...pts, first]
  const geometry = isLine.value
    ? { type: 'LineString', coordinates: pts }
    : { type: 'Polygon', coordinates: [closedPts] }
  const payload = removeId
    ? undefined
    : {
        name: name.value,
        ...(isLine.value ? {} : { forbidden: forbidden.value }),
        ...(isCircle.value
          ? { lon: pts[0][0], lat: pts[0][1], radius: radius.value }
          : { geometry })
      }
  busy.value = true
  error.value = ''
  try {
    await api.manage(url, removeId ? 'DELETE' : key ? 'PUT' : 'POST', payload)
    if (s.currentUserId !== actor) return
    pendingDeleteZone.value = null
    reset()
    await s.refreshDynamicData(true)
    s.notify(removeId ? '已删除风险区' : '空间设施已更新', 'success')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败'
  } finally {
    busy.value = false
  }
}

const tabs: { key: EditorTab; label: string }[] = [
  { key: '风险区', label: '风险区' },
  { key: '参考步道', label: '参考步道' },
  { key: '值班人员', label: '值班人员' }
]
</script>

<template>
  <div class="space-y-4">
    <!-- 分段切换 -->
    <div class="inline-flex w-full rounded-lg border border-pg-border bg-pg-muted p-0.5">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        class="apple-press flex flex-1 items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-[14px] font-semibold transition-colors"
        :class="
          mode === tab.key
            ? 'bg-white text-zju-800 shadow-apple-sm ring-1 ring-zju-200'
            : 'text-pg-ink-secondary hover:text-pg-ink'
        "
        :aria-pressed="mode === tab.key"
        @click="mode = tab.key"
      >
        <ShieldAlert v-if="tab.key === '风险区'" class="h-3.5 w-3.5" aria-hidden="true" />
        <Route v-else-if="tab.key === '参考步道'" class="h-3.5 w-3.5" aria-hidden="true" />
        <Users v-else class="h-3.5 w-3.5" aria-hidden="true" />
        {{ tab.label }}
      </button>
    </div>

    <template v-if="mode !== '值班人员'">
      <form
        class="space-y-3 rounded-xl border border-pg-border bg-pg-subtle p-3.5"
        @submit.prevent="save()"
      >
        <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <label class="space-y-1 text-[13px] font-medium text-pg-ink-secondary" :class="isLine ? 'sm:col-span-2' : ''">
            <span>名称</span>
            <input
              v-model.trim="name"
              required
              maxlength="48"
              placeholder="例如：施工围挡区"
              class="apple-input h-9 w-full"
            />
          </label>

          <label v-if="!isLine" class="space-y-1 text-[13px] font-medium text-pg-ink-secondary">
            <span>范围形状</span>
            <div class="flex gap-1.5">
              <button
                type="button"
                class="apple-press flex h-9 flex-1 items-center justify-center gap-1 rounded-lg border text-[14px] font-medium"
                :class="
                  shape === '圆形'
                    ? 'border-zju-800 bg-zju-50 text-zju-800 font-semibold'
                    : 'border-pg-border-strong bg-white text-pg-ink-secondary hover:bg-pg-muted'
                "
                @click="
                  () => {
                    shape = '圆形'
                    s.drawing = []
                    s.pickedCoord = null
                  }
                "
              >
                <Circle class="h-3.5 w-3.5" aria-hidden="true" />
                圆形
              </button>
              <button
                type="button"
                class="apple-press flex h-9 flex-1 items-center justify-center gap-1 rounded-lg border text-[14px] font-medium"
                :class="
                  shape === '多边形'
                    ? 'border-zju-800 bg-zju-50 text-zju-800 font-semibold'
                    : 'border-pg-border-strong bg-white text-pg-ink-secondary hover:bg-pg-muted'
                "
                @click="
                  () => {
                    shape = '多边形'
                    s.drawing = []
                    s.pickedCoord = null
                  }
                "
              >
                <Pentagon class="h-3.5 w-3.5" aria-hidden="true" />
                多边形
              </button>
            </div>
          </label>

          <label v-if="isCircle" class="space-y-1 text-[13px] font-medium text-pg-ink-secondary">
            <span>半径（米）</span>
            <input
              v-model.number="radius"
              type="number"
              required
              min="3"
              max="100"
              class="apple-input h-9 w-full tabular"
            />
          </label>

          <label
            v-if="!isLine"
            class="flex items-center gap-2 self-end rounded-lg border border-pg-border-strong bg-white px-3 py-2 text-[14px] font-medium text-pg-ink-secondary"
          >
            <input v-model="forbidden" type="checkbox" class="h-4 w-4 accent-red-600" />
            <span>设为禁入区（进入即 L3 告警）</span>
          </label>
        </div>

        <div class="flex flex-wrap items-center gap-2 pt-1">
          <button
            type="button"
            class="apple-press inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-[14px] font-semibold"
            :class="
              s.pickPlaceMode
                ? 'border-zju-800 bg-zju-800 text-white'
                : 'border-zju-200 bg-zju-50 text-zju-800 hover:bg-zju-100'
            "
            :aria-pressed="s.pickPlaceMode"
            @click="togglePick"
          >
            <Crosshair class="h-3.5 w-3.5" aria-hidden="true" />
            {{ s.pickPlaceMode ? '结束选点' : '地图选点' }}
            <span
              class="tabular rounded px-1.5 py-0.5 font-mono text-[13px]"
              :class="s.pickPlaceMode ? 'bg-white/20 text-white' : 'bg-zju-100 text-zju-800'"
            >
              {{ s.drawing.length }}/{{ minPoints }}+
            </span>
          </button>

          <button
            type="button"
            class="apple-press inline-flex h-8 items-center gap-1 rounded-lg border border-pg-border-strong bg-white px-2.5 text-[14px] font-medium text-pg-ink-secondary hover:bg-pg-muted disabled:opacity-45"
            :disabled="s.drawing.length === 0"
            @click="undoPoint"
          >
            <Undo2 class="h-3.5 w-3.5" aria-hidden="true" />
            撤销
          </button>

          <div class="ml-auto flex items-center gap-1.5">
            <button
              v-if="id || s.drawing.length > 0"
              type="button"
              class="apple-press h-8 rounded-lg border border-pg-border-strong bg-white px-3 text-[14px] font-medium text-pg-ink-secondary hover:bg-pg-muted"
              @click="reset()"
            >
              取消
            </button>
            <button
              type="submit"
              class="apple-press inline-flex h-8 items-center gap-1 rounded-lg bg-zju-800 px-3.5 text-[14px] font-semibold text-white hover:bg-zju-hover disabled:opacity-50"
              :disabled="busy"
            >
              <Plus v-if="!id" class="h-3.5 w-3.5" aria-hidden="true" />
              {{ id ? '保存修改' : '新增' + mode }}
            </button>
          </div>
        </div>
      </form>

      <p
        v-if="error"
        role="alert"
        class="rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-[13px] text-orange-800"
      >
        {{ error }}
      </p>

      <!-- 列表 -->
      <div class="space-y-1.5">
        <template v-if="isLine">
          <div
            v-for="w in s.mapLayers?.walkways.features ?? []"
            :key="w.properties.path_id"
            class="flex items-center justify-between gap-2 rounded-lg border border-pg-border bg-white px-3 py-2.5 text-[14px]"
          >
            <span class="min-w-0 truncate font-medium text-pg-ink">{{ w.properties.name }}</span>
            <button
              type="button"
              class="apple-press inline-flex shrink-0 items-center gap-1 rounded-lg border border-pg-border-strong bg-white px-2.5 py-1 text-[13px] font-medium text-pg-ink-secondary hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
              @click="editItem(w.properties.path_id, w.properties.name, w.geometry.coordinates)"
            >
              <Pencil class="h-3 w-3" aria-hidden="true" />
              编辑
            </button>
          </div>
          <p
            v-if="!(s.mapLayers?.walkways.features?.length)"
            class="py-6 text-center text-[13px] text-pg-ink-muted"
          >
            暂无参考步道记录
          </p>
        </template>

        <template v-else>
          <div
            v-for="z in s.mapLayers?.danger_zones.features ?? []"
            :key="z.properties.zone_id"
            class="flex items-center justify-between gap-2 rounded-lg border border-pg-border bg-white px-3 py-2.5 text-[14px]"
          >
            <div class="flex min-w-0 items-center gap-2">
              <span
                class="h-2 w-2 shrink-0 rounded-full"
                :class="z.properties.is_forbidden ? 'bg-red-600' : 'bg-orange-500'"
                aria-hidden="true"
              />
              <span class="truncate font-medium text-pg-ink">{{ z.properties.name || '未命名区域' }}</span>
              <span
                class="shrink-0 rounded px-1.5 py-0.5 text-[13px] font-semibold"
                :class="
                  z.properties.is_forbidden
                    ? 'bg-red-50 text-red-700'
                    : 'bg-orange-50 text-orange-700'
                "
              >
                {{ z.properties.is_forbidden ? '禁入' : '警示' }}
              </span>
            </div>

            <div class="flex shrink-0 items-center gap-1.5">
              <button
                v-if="z.geometry.type === 'Polygon' && z.geometry.coordinates.length === 1"
                type="button"
                class="apple-press inline-flex items-center gap-1 rounded-lg border border-pg-border-strong bg-white px-2.5 py-1 text-[13px] font-medium text-pg-ink-secondary hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800"
                @click="
                  editItem(
                    z.properties.zone_id,
                    z.properties.name || '',
                    z.geometry.coordinates[0].slice(0, -1),
                    z.properties.is_forbidden
                  )
                "
              >
                <Pencil class="h-3 w-3" aria-hidden="true" />
                编辑
              </button>
              <button
                type="button"
                class="apple-press inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50/70 px-2.5 py-1 text-[13px] font-medium text-red-700 hover:bg-red-100"
                @click="askDelete(z.properties.zone_id, z.properties.name || '未命名区域')"
              >
                <Trash2 class="h-3 w-3" aria-hidden="true" />
                删除
              </button>
            </div>
          </div>
          <p
            v-if="!(s.mapLayers?.danger_zones.features?.length)"
            class="py-6 text-center text-[13px] text-pg-ink-muted"
          >
            暂无风险区记录
          </p>
        </template>
      </div>
    </template>

    <template v-else>
      <div class="space-y-1.5">
        <div
          v-for="w in s.mapLayers?.workers.features ?? []"
          :key="w.properties.user_id"
          class="flex items-center justify-between gap-2 rounded-lg border border-pg-border bg-white px-3 py-2.5 text-[14px]"
        >
          <div class="flex min-w-0 items-center gap-2">
            <span class="truncate font-semibold text-pg-ink">{{ w.properties.name }}</span>
            <span class="text-[13px] text-pg-ink-muted">{{ w.properties.community || '社区未知' }}</span>
          </div>
          <span
            class="shrink-0 rounded-full border px-2 py-0.5 text-[13px] font-semibold"
            :class="
              w.properties.on_duty
                ? 'border-zju-200 bg-zju-50 text-zju-800'
                : 'border-pg-border bg-pg-muted text-pg-ink-muted'
            "
          >
            {{ w.properties.on_duty ? '在岗' : '离岗' }}
          </span>
        </div>
        <p
          v-if="!(s.mapLayers?.workers.features?.length)"
          class="py-6 text-center text-[13px] text-pg-ink-muted"
        >
          暂无网格员数据
        </p>
      </div>
    </template>

    <!-- 删除确认弹窗 (reka-ui AlertDialog) -->
    <AlertDialogRoot
      :open="Boolean(pendingDeleteZone)"
      @update:open="(v) => { if (!v) pendingDeleteZone = null }"
    >
      <AlertDialogPortal>
        <AlertDialogOverlay
          class="pg-overlay-anim fixed inset-0 z-[1300] bg-pg-ink/30 backdrop-blur-[2px]"
        />
        <AlertDialogContent
          class="pg-dialog-anim fixed left-1/2 top-1/2 z-[1310] w-[min(92vw,380px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-pg-border-strong bg-white p-5 shadow-apple-lg outline-none"
        >
          <AlertDialogTitle class="text-[15px] font-semibold text-pg-ink">
            确认删除风险区
          </AlertDialogTitle>
          <AlertDialogDescription class="mt-2 text-[14px] leading-relaxed text-pg-ink-muted">
            将删除「{{ pendingDeleteZone?.name }}」，删除后不再参与偏离与禁入判定。
          </AlertDialogDescription>
          <div class="mt-4 flex justify-end gap-2">
            <AlertDialogCancel
              class="apple-press rounded-lg border border-pg-border-strong bg-white px-3 py-1.5 text-[14px] font-medium text-pg-ink-secondary hover:bg-pg-muted"
            >
              取消
            </AlertDialogCancel>
            <AlertDialogAction
              class="apple-press rounded-lg bg-red-600 px-3 py-1.5 text-[14px] font-semibold text-white hover:bg-red-700"
              :disabled="busy"
              @click="pendingDeleteZone && save(pendingDeleteZone.id)"
            >
              确认删除
            </AlertDialogAction>
          </div>
        </AlertDialogContent>
      </AlertDialogPortal>
    </AlertDialogRoot>
  </div>
</template>
