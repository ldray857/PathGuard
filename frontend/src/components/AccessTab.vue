<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Crosshair,
  KeyRound,
  Lock,
  MapPin,
  Plus,
  ShieldCheck,
  Trash2,
  UserMinus
} from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatPlaceType, formatScope } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'

const store = usePathGuardStore()

const autoAssist = computed(() => Boolean(store.overview?.elder?.auto_assist_enabled))
const canManageAccess = computed(() => Boolean(store.permissions.can_manage_access))
const familiarPlaces = computed(() => store.overview?.familiar_places?.features ?? [])

const grantUserId = ref(201)
const grantScope = ref('location')
const scopeOptions = [
  { value: 'location', label: '实时位置 (location)' },
  { value: 'tracks', label: '历史轨迹 (tracks)' },
  { value: 'health', label: '健康事件 (health)' },
  { value: 'assist', label: '代为申请协助 (assist)' },
  { value: 'alert', label: '告警通知 (alert)' }
]

const grantableUsers = computed(() =>
  store.users.filter((u) => u.role !== 'elder' && u.role !== 'admin')
)

const placeName = ref('')
const placeType = ref('shop')
const start = store.overview?.familiar_places.features.find(f => f.properties.place_type === 'home')
const placeLon = ref(String(start?.geometry.coordinates[0] ?? ''))
const placeLat = ref(String(start?.geometry.coordinates[1] ?? ''))
const placeRadius = ref('25')

watch(
  () => store.pickedCoord,
  (coord) => {
    if (coord) {
      placeLon.value = coord.lon.toFixed(6)
      placeLat.value = coord.lat.toFixed(6)
    }
  }
)

async function submitGrant() {
  await store.grantAccess(Number(grantUserId.value), grantScope.value)
}

async function submitPlace() {
  const name = placeName.value.trim()
  const lon = Number(placeLon.value)
  const lat = Number(placeLat.value)
  const radius = Number(placeRadius.value)
  if (!name || !placeLon.value || !placeLat.value || Number.isNaN(lon) || Number.isNaN(lat) || Number.isNaN(radius)) {
    store.notify('请完整填写地点名称、有效经纬度与半径', 'warning')
    return
  }
  await store.createFamiliarPlace({ name, place_type: placeType.value, lon, lat, radius_m: radius })
  placeName.value = ''
}

function togglePickOnMap() {
  store.pickPlaceMode = !store.pickPlaceMode
  if (store.pickPlaceMode) {
    store.notify('请在左侧地图上点击以拾取新常去地点的坐标', 'info')
  }
}
</script>

<template>
  <div class="space-y-4">
    <!-- Auto-assist iOS Settings Card -->
    <section class="apple-card p-4 text-xs">
      <div class="flex items-start justify-between gap-3">
        <div>
          <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
            <ShieldCheck class="h-4 w-4 text-zju-800" aria-hidden="true" />
            <span>三级告警自动申请协助</span>
          </h3>
          <p class="mt-1.5 leading-relaxed text-pg-ink-muted">
            开启后，一旦触发临水禁入、SOS 或跌倒三级告警，系统自动向所在社区最近两名值班网格员派单。
          </p>
        </div>
        <AppleSwitch
          :model-value="autoAssist"
          label="开关自动申请社区协助"
          @update:model-value="(v) => store.toggleAutoAssist(v)"
        />
      </div>
      <div
        class="mt-3 rounded-xl px-3 py-1.5 text-[11px] font-semibold"
        :class="autoAssist ? 'bg-zju-50 text-zju-800' : 'bg-pg-muted text-pg-ink-subtle'"
      >
        当前状态：{{ autoAssist ? '已开启预授权自动派单' : '未开启（需家属人工申请协助）' }}
      </div>
    </section>

    <!-- Access Control (care_access) -->
    <section class="apple-card p-4 text-xs">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <KeyRound class="h-4 w-4 text-zju-800" aria-hidden="true" />
          <span>照护授权管理</span>
        </h3>
        <span class="tabular rounded-full bg-pg-muted px-2 py-0.5 text-[11px] font-semibold text-pg-ink-subtle">
          {{ store.accessList.length }} 条
        </span>
      </div>

      <div
        v-if="!canManageAccess"
        class="mb-3 flex items-start gap-2 rounded-2xl bg-zju-50/70 px-3 py-2.5 text-[11px] text-zju-900"
      >
        <Lock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-zju-800" aria-hidden="true" />
        <div class="flex-1 leading-relaxed">
          当前角色仅可查看授权；切换至「{{ store.overview?.elder.name }}」可增删授权并即时验证 RLS。
          <button
            type="button"
            class="ml-1 font-bold text-zju-800 underline underline-offset-2 hover:text-zju-950"
            @click="store.switchUser(100 + store.selectedElderId)"
          >
            立即切换
          </button>
        </div>
      </div>

      <div
        v-if="store.accessList.length === 0"
        class="rounded-2xl border border-dashed border-pg-border-strong bg-pg-canvas/60 px-3 py-4 text-center text-[11px] text-pg-ink-subtle"
      >
        {{ store.accessDeniedReason || '暂无授权记录' }}
      </div>

      <ul v-else class="space-y-2">
        <li
          v-for="item in store.accessList"
          :key="`${item.user_id}-${item.scope}`"
          class="flex items-center justify-between gap-2.5 rounded-2xl border border-pg-border/80 bg-pg-canvas/65 px-3 py-2.5"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 font-bold text-pg-ink">
              <span>{{ item.user_name || `账号 ${item.user_id}` }}</span>
              <span class="tabular font-mono text-[10px] font-medium text-pg-ink-subtle">#{{ item.user_id }}</span>
            </div>
            <p class="mt-0.5 text-[11px] text-pg-ink-muted">
              {{ formatScope(item.scope) }}
              <span class="font-mono text-[10px] text-pg-ink-subtle">({{ item.scope }})</span>
            </p>
          </div>
          <AppleButton
            v-if="canManageAccess"
            size="xs"
            variant="secondary"
            class="!text-red-600 hover:!border-red-200 hover:!bg-red-50"
            @click="store.revokeAccess(item.user_id, item.scope)"
          >
            <UserMinus class="h-3 w-3" aria-hidden="true" />
            <span>撤销</span>
          </AppleButton>
        </li>
      </ul>

      <form
        v-if="canManageAccess"
        class="mt-3.5 space-y-2.5 border-t border-pg-border/80 pt-3.5"
        @submit.prevent="submitGrant"
      >
        <div class="text-xs font-bold text-pg-ink">新增授权</div>
        <div class="grid grid-cols-2 gap-2">
          <label class="block">
            <span class="sr-only">选择被授权账号</span>
            <select v-model.number="grantUserId" class="apple-input h-9 w-full">
              <option v-for="u in grantableUsers" :key="u.user_id" :value="u.user_id">
                {{ u.name }} (#{{ u.user_id }})
              </option>
            </select>
          </label>
          <label class="block">
            <span class="sr-only">选择授权范围</span>
            <select v-model="grantScope" class="apple-input h-9 w-full">
              <option v-for="sc in scopeOptions" :key="sc.value" :value="sc.value">
                {{ sc.label }}
              </option>
            </select>
          </label>
        </div>
        <AppleButton type="submit" variant="primary" size="md" block>
          <Plus class="h-4 w-4" aria-hidden="true" />
          <span>授予访问权限</span>
        </AppleButton>
      </form>
    </section>

    <!-- Familiar Places -->
    <section class="apple-card p-4 text-xs">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <MapPin class="h-4 w-4 text-emerald-600" aria-hidden="true" />
          <span>常去地点管理</span>
        </h3>
        <span class="tabular rounded-full bg-pg-muted px-2 py-0.5 text-[11px] font-semibold text-pg-ink-subtle">
          {{ familiarPlaces.length }} 处
        </span>
      </div>

      <ul v-if="familiarPlaces.length > 0" class="space-y-2">
        <li
          v-for="f in familiarPlaces"
          :key="f.properties.place_id"
          class="flex items-center justify-between gap-2.5 rounded-2xl border border-pg-border/80 bg-pg-canvas/65 px-3 py-2.5"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 font-bold text-pg-ink">
              <span>{{ f.properties.name }}</span>
              <span class="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                {{ formatPlaceType(f.properties.place_type) }}
              </span>
            </div>
            <p class="tabular mt-0.5 font-mono text-[10px] text-pg-ink-subtle">
              半径 {{ f.properties.radius_m }}m · {{ f.geometry.coordinates[0].toFixed(5) }},
              {{ f.geometry.coordinates[1].toFixed(5) }}
            </p>
          </div>
          <button
            v-if="store.currentRole === 'family' || store.currentRole === 'elder'"
            type="button"
            class="apple-press flex h-8 w-8 items-center justify-center rounded-full text-pg-ink-subtle hover:bg-red-50 hover:text-red-600"
            :aria-label="`删除常去地点 ${f.properties.name}`"
            @click="store.removeFamiliarPlace(f.properties.place_id)"
          >
            <Trash2 class="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </li>
      </ul>

      <form
        v-if="store.currentRole === 'family' || store.currentRole === 'elder'"
        class="mt-3.5 space-y-2.5 border-t border-pg-border/80 pt-3.5"
        @submit.prevent="submitPlace"
      >
        <div class="flex items-center justify-between">
          <span class="text-xs font-bold text-pg-ink">新增常去地点</span>
          <AppleButton
            size="xs"
            :variant="store.pickPlaceMode ? 'primary' : 'soft'"
            @click="togglePickOnMap"
          >
            <Crosshair class="h-3 w-3" aria-hidden="true" />
            <span>{{ store.pickPlaceMode ? '点击地图中...' : '地图拾取坐标' }}</span>
          </AppleButton>
        </div>

        <div class="grid grid-cols-2 gap-2">
          <input
            v-model="placeName"
            type="text"
            placeholder="名称（如：巷口药店）"
            class="apple-input h-9"
          />
          <select v-model="placeType" class="apple-input h-9">
            <option value="shop">常用商店</option>
            <option value="park">休闲公园</option>
            <option value="hospital">社区医院</option>
            <option value="market">常去菜场</option>
            <option value="other">其他常去点</option>
          </select>
        </div>

        <div class="grid grid-cols-3 gap-2">
          <input
            v-model="placeLon"
            type="text"
            aria-label="经度"
            placeholder="经度"
            class="apple-input tabular h-9 font-mono text-[11px]"
          />
          <input
            v-model="placeLat"
            type="text"
            aria-label="纬度"
            placeholder="纬度"
            class="apple-input tabular h-9 font-mono text-[11px]"
          />
          <input
            v-model="placeRadius"
            type="number"
            min="5"
            max="200"
            aria-label="半径米"
            placeholder="半径(m)"
            class="apple-input tabular h-9 font-mono text-[11px]"
          />
        </div>

        <AppleButton type="submit" variant="primary" size="md" block>
          <Plus class="h-4 w-4" aria-hidden="true" />
          <span>保存常去地点</span>
        </AppleButton>
      </form>
    </section>
  </div>
</template>
