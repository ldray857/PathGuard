<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { ChevronDown, Crosshair, Plus, Trash2, UserMinus } from 'lucide-vue-next'
import { CollapsibleContent, CollapsibleRoot, CollapsibleTrigger } from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatPlaceType, formatScope } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

const props = withDefaults(defineProps<{ mode?: 'all' | 'access' | 'places' }>(), {
  mode: 'all'
})

const store = usePathGuardStore()

const autoAssist = computed(() => Boolean(store.overview?.elder?.auto_assist_enabled))
const canManageAccess = computed(() => Boolean(store.permissions.can_manage_access))
const familiarPlaces = computed(() => store.overview?.familiar_places?.features ?? [])

const grantFormOpen = ref(false)
const placeFormOpen = ref(false)

const grantUserId = ref(0)
const grantScope = ref('location')

const scopeOptions = [
  { value: 'location', label: '实时位置' },
  { value: 'health', label: '心率与健康' },
  { value: 'assist', label: '社区协助' },
  { value: 'alert', label: '告警提醒' }
]

const grantableUsers = computed(() => store.users.filter((u) => u.role === 'family'))

watch(
  grantableUsers,
  (rows) => {
    if (!rows.some((u) => u.user_id === grantUserId.value)) {
      grantUserId.value = rows[0]?.user_id ?? 0
    }
  },
  { immediate: true }
)

const placeName = ref('')
const placeType = ref('shop')
const start = computed(() =>
  store.overview?.familiar_places.features.find((f) => f.properties.place_type === 'home')
)
const placeLon = ref('')
const placeLat = ref('')
const placeRadius = ref('25')

watch(
  start,
  (home) => {
    if (home && !placeLon.value && !placeLat.value) {
      placeLon.value = String(home.geometry.coordinates[0] ?? '')
      placeLat.value = String(home.geometry.coordinates[1] ?? '')
    }
  },
  { immediate: true }
)

onUnmounted(() => {
  if (store.pickPlaceMode) {
    store.pickPlaceMode = false
    store.modalPickingHint = ''
  }
})

watch(
  () => store.pickedCoord,
  (coord) => {
    if (coord) {
      placeLon.value = coord.lon.toFixed(6)
      placeLat.value = coord.lat.toFixed(6)
      placeFormOpen.value = true
      store.pickPlaceMode = false
      store.modalPickingHint = ''
    }
  }
)

async function submitGrant() {
  if (!grantableUsers.value.some((u) => u.user_id === grantUserId.value)) return
  await store.grantAccess(Number(grantUserId.value), grantScope.value)
}

async function submitPlace() {
  const name = placeName.value.trim()
  const lon = Number(placeLon.value)
  const lat = Number(placeLat.value)
  const radius = Number(placeRadius.value)
  if (
    !name ||
    !placeLon.value ||
    !placeLat.value ||
    !Number.isFinite(lon) ||
    !Number.isFinite(lat) ||
    !Number.isFinite(radius) ||
    radius < 5 ||
    radius > 200
  ) {
    store.notify('请填写有效地点名称、坐标和半径（5–200m）', 'warning')
    return
  }
  await store.createFamiliarPlace({ name, place_type: placeType.value, lon, lat, radius_m: radius })
  placeName.value = ''
}

function togglePickOnMap() {
  store.pickPlaceMode = !store.pickPlaceMode
  store.modalPickingHint = store.pickPlaceMode ? '点击地图选择常去地点坐标' : ''
}
</script>

<template>
  <div class="space-y-5 text-[13px]">
    <!-- Auto-assist toggle -->
    <section
      v-if="props.mode !== 'places' && canManageAccess"
      class="pg-group-list flex items-center justify-between gap-4 px-4 py-3.5"
    >
      <div class="min-w-0">
        <div class="font-medium text-pg-ink">紧急告警自动呼叫协助</div>
        <p class="mt-0.5 text-[12px] text-pg-ink-muted">
          触发三级告警时，自动通知附近在岗网格员前往
        </p>
      </div>
      <AppleSwitch
        :model-value="autoAssist"
        label="紧急告警自动呼叫协助"
        @update:model-value="(v) => store.toggleAutoAssist(v)"
      />
    </section>

    <!-- Access Grants -->
    <section v-if="props.mode !== 'places' && canManageAccess" class="space-y-2.5">
      <div class="flex items-center justify-between">
        <h3 class="text-[13px] font-semibold text-pg-ink">授权记录</h3>
        <span class="tabular text-[12px] text-pg-ink-muted">{{ store.accessList.length }} 项</span>
      </div>

      <div
        v-if="!store.accessList.length"
        class="pg-group-list px-4 py-6 text-center text-[12px] text-pg-ink-muted"
      >
        {{ store.accessDeniedReason || '暂无对外授权' }}
      </div>

      <ul v-else class="pg-group-list overflow-hidden">
        <li
          v-for="item in store.accessList"
          :key="`${item.user_id}-${item.scope}`"
          class="flex items-center justify-between gap-3 px-4 py-3"
        >
          <div class="min-w-0">
            <div class="font-medium text-pg-ink">
              {{ item.user_name || `#${item.user_id}` }}
              <span class="ml-1 tabular font-mono text-[11px] font-normal text-pg-ink-muted">#{{ item.user_id }}</span>
            </div>
            <div class="mt-0.5 text-[12px] text-pg-ink-muted">{{ formatScope(item.scope) }}</div>
          </div>

          <ConfirmDialog
            title="撤销这项授权？"
            :description="`撤销后，${item.user_name || `#${item.user_id}`} 将不再能查看「${formatScope(item.scope)}」。`"
            confirm-text="撤销"
            tone="danger"
            @confirm="store.revokeAccess(item.user_id, item.scope)"
          >
            <template #trigger>
              <AppleButton size="xs" variant="ghost" :pill="false" class="!text-red-600 hover:!bg-red-50">
                <UserMinus class="h-3.5 w-3.5" />
                <span>撤销</span>
              </AppleButton>
            </template>
          </ConfirmDialog>
        </li>
      </ul>

      <CollapsibleRoot v-model:open="grantFormOpen">
        <CollapsibleTrigger class="flex items-center gap-1 py-1 text-[12px] font-medium text-zju-800 hover:text-zju-hover">
          <Plus class="h-3.5 w-3.5" aria-hidden="true" />
          <span>新增授权</span>
          <ChevronDown class="h-3.5 w-3.5 transition-transform" :class="grantFormOpen ? 'rotate-180' : ''" aria-hidden="true" />
        </CollapsibleTrigger>
        <CollapsibleContent>
          <form class="pg-group-list mt-2 space-y-2.5 bg-pg-subtle p-3.5" @submit.prevent="submitGrant">
            <div class="grid grid-cols-2 gap-2">
              <select v-model.number="grantUserId" aria-label="选择家属" class="apple-input h-9">
                <option v-for="u in grantableUsers" :key="u.user_id" :value="u.user_id">
                  {{ u.name }} #{{ u.user_id }}
                </option>
              </select>
              <select v-model="grantScope" aria-label="选择权限" class="apple-input h-9">
                <option v-for="sc in scopeOptions" :key="sc.value" :value="sc.value">{{ sc.label }}</option>
              </select>
            </div>
            <AppleButton type="submit" variant="primary" size="sm" :pill="false" block>确认授权</AppleButton>
          </form>
        </CollapsibleContent>
      </CollapsibleRoot>
    </section>

    <!-- Familiar Places -->
    <section
      v-if="props.mode !== 'access' && store.currentRole === 'family' && store.permissions.can_view_location"
      class="space-y-2.5"
    >
      <div class="flex items-center justify-between">
        <div>
          <h3 class="text-[13px] font-semibold text-pg-ink">常去地点</h3>
          <p class="mt-0.5 text-[12px] text-pg-ink-muted">在常去地点附近停留不会触发陌生滞留告警</p>
        </div>
        <span class="tabular text-[12px] text-pg-ink-muted">{{ familiarPlaces.length }} 处</span>
      </div>

      <ul v-if="familiarPlaces.length" class="pg-group-list overflow-hidden">
        <li
          v-for="f in familiarPlaces"
          :key="f.properties.place_id"
          class="flex items-center justify-between gap-3 px-4 py-3"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-2 font-medium text-pg-ink">
              <span class="truncate">{{ f.properties.name }}</span>
              <span class="rounded-md border border-zju-200 bg-zju-50 px-1.5 py-0.5 text-[10px] font-medium text-zju-800">
                {{ formatPlaceType(f.properties.place_type) }}
              </span>
            </div>
            <p class="mt-0.5 tabular font-mono text-[11px] text-pg-ink-muted">
              半径 {{ f.properties.radius_m }} m · {{ f.geometry.coordinates[0].toFixed(4) }},
              {{ f.geometry.coordinates[1].toFixed(4) }}
            </p>
          </div>
          <ConfirmDialog
            v-if="f.properties.created_by === store.currentUserId"
            title="删除这个常去地点？"
            :description="`删除「${f.properties.name}」后，该处长时间停留将按陌生区域判断。`"
            confirm-text="删除"
            tone="danger"
            @confirm="store.removeFamiliarPlace(f.properties.place_id)"
          >
            <template #trigger>
              <button
                type="button"
                class="flex h-7 w-7 items-center justify-center rounded-lg text-pg-ink-muted hover:bg-red-50 hover:text-red-600"
                :aria-label="`删除 ${f.properties.name}`"
              >
                <Trash2 class="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </template>
          </ConfirmDialog>
        </li>
      </ul>

      <CollapsibleRoot v-model:open="placeFormOpen">
        <CollapsibleTrigger class="flex items-center gap-1 py-1 text-[12px] font-medium text-zju-800 hover:text-zju-hover">
          <Plus class="h-3.5 w-3.5" aria-hidden="true" />
          <span>添加常去地点</span>
          <ChevronDown class="h-3.5 w-3.5 transition-transform" :class="placeFormOpen ? 'rotate-180' : ''" aria-hidden="true" />
        </CollapsibleTrigger>
        <CollapsibleContent>
          <form class="pg-group-list mt-2 space-y-2.5 bg-pg-subtle p-3.5" @submit.prevent="submitPlace">
            <div class="flex items-center justify-between">
              <span class="text-[12px] text-pg-ink-muted">点击地图可直接拾取坐标</span>
              <AppleButton
                size="xs"
                :pill="false"
                :variant="store.pickPlaceMode ? 'primary' : 'secondary'"
                @click="togglePickOnMap"
              >
                <Crosshair class="h-3 w-3" aria-hidden="true" />
                <span>{{ store.pickPlaceMode ? '取消选点' : '地图选点' }}</span>
              </AppleButton>
            </div>
            <div class="grid grid-cols-2 gap-2">
              <input v-model="placeName" type="text" placeholder="地点名称" class="apple-input h-9" />
              <select v-model="placeType" class="apple-input h-9">
                <option value="shop">商店</option>
                <option value="park">公园</option>
                <option value="hospital">医院</option>
                <option value="market">菜场</option>
                <option value="other">其他</option>
              </select>
            </div>
            <div class="grid grid-cols-3 gap-2">
              <input v-model="placeLon" type="text" placeholder="经度" aria-label="经度" class="apple-input tabular h-9 font-mono text-[12px]" />
              <input v-model="placeLat" type="text" placeholder="纬度" aria-label="纬度" class="apple-input tabular h-9 font-mono text-[12px]" />
              <input v-model="placeRadius" type="number" min="5" max="200" placeholder="半径(m)" aria-label="半径" class="apple-input tabular h-9 font-mono text-[12px]" />
            </div>
            <AppleButton type="submit" variant="primary" size="sm" :pill="false" block>保存</AppleButton>
          </form>
        </CollapsibleContent>
      </CollapsibleRoot>
    </section>
  </div>
</template>
