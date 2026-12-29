<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ChevronDown,
  Crosshair,
  Lock,
  Plus,
  Trash2,
  UserMinus
} from 'lucide-vue-next'
import { CollapsibleContent, CollapsibleRoot, CollapsibleTrigger } from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import { formatPlaceType, formatScope } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import AppleSwitch from '@/components/ui/AppleSwitch.vue'
import ConfirmDialog from '@/components/ui/ConfirmDialog.vue'

const store = usePathGuardStore()

const autoAssist = computed(() => Boolean(store.overview?.elder?.auto_assist_enabled))
const canManageAccess = computed(() => Boolean(store.permissions.can_manage_access))
const familiarPlaces = computed(() => store.overview?.familiar_places?.features ?? [])

const grantFormOpen = ref(false)
const placeFormOpen = ref(false)

const grantUserId = ref(201)
const grantScope = ref('location')
const scopeOptions = [
  { value: 'location', label: '实时位置' },
  { value: 'tracks', label: '历史轨迹' },
  { value: 'health', label: '健康记录' },
  { value: 'assist', label: '社区协助' },
  { value: 'alert', label: '告警提醒' }
]

const grantableUsers = computed(() =>
  store.users.filter((u) => u.role !== 'elder' && u.role !== 'admin')
)

const placeName = ref('')
const placeType = ref('shop')
const start = store.overview?.familiar_places.features.find((f) => f.properties.place_type === 'home')
const placeLon = ref(String(start?.geometry.coordinates[0] ?? ''))
const placeLat = ref(String(start?.geometry.coordinates[1] ?? ''))
const placeRadius = ref('25')

watch(
  () => store.pickedCoord,
  (coord) => {
    if (coord) {
      placeLon.value = coord.lon.toFixed(6)
      placeLat.value = coord.lat.toFixed(6)
      placeFormOpen.value = true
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
  if (
    !name ||
    !placeLon.value ||
    !placeLat.value ||
    Number.isNaN(lon) ||
    Number.isNaN(lat) ||
    Number.isNaN(radius)
  ) {
    store.notify('请填写完整的地点名称、坐标和半径', 'warning')
    return
  }
  await store.createFamiliarPlace({ name, place_type: placeType.value, lon, lat, radius_m: radius })
  placeName.value = ''
}

function togglePickOnMap() {
  store.pickPlaceMode = !store.pickPlaceMode
  if (store.pickPlaceMode) {
    store.notify('请在地图上点击目标位置', 'info')
  }
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Auto-assist Switch -->
    <section class="flex items-start justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
      <div class="min-w-0">
        <div class="font-semibold text-slate-900">紧急告警自动呼叫社区协助</div>
        <p class="mt-0.5 text-[11px] leading-relaxed text-slate-500">
          {{
            autoAssist
              ? '已开启：触发三级告警时自动通知同社区附近值班网格员'
              : '未开启：发生告警时需由家属手动发起协助'
          }}
        </p>
      </div>
      <AppleSwitch
        :model-value="autoAssist"
        label="开关自动申请社区协助"
        @update:model-value="(v) => store.toggleAutoAssist(v)"
      />
    </section>

    <!-- Access Control -->
    <section class="space-y-2.5">
      <div class="flex items-center justify-between">
        <h3 class="font-semibold text-slate-900">隐私与照护授权</h3>
        <span class="tabular text-[11px] text-slate-400">{{ store.accessList.length }} 项</span>
      </div>

      <div
        v-if="!canManageAccess"
        class="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600"
      >
        <span class="inline-flex items-center gap-1.5">
          <Lock class="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
          <span>授权变更需由老人本人操作</span>
        </span>
        <button
          type="button"
          class="shrink-0 font-semibold text-zju-800 hover:underline"
          @click="store.switchUser(100 + store.selectedElderId)"
        >
          切至老人端
        </button>
      </div>

      <div
        v-if="store.accessList.length === 0"
        class="rounded-xl border border-dashed border-slate-200 px-3 py-4 text-center text-[11px] text-slate-400"
      >
        {{ store.accessDeniedReason || '当前没有对外授权记录' }}
      </div>

      <ul v-else class="divide-y divide-slate-100 border-y border-slate-200/80">
        <li
          v-for="item in store.accessList"
          :key="`${item.user_id}-${item.scope}`"
          class="flex items-center justify-between gap-2 py-2.5"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 font-medium text-slate-900">
              <span>{{ item.user_name || `#${item.user_id}` }}</span>
              <span class="tabular font-mono text-[10px] text-slate-400">#{{ item.user_id }}</span>
            </div>
            <div class="mt-0.5 text-[11px] text-slate-500">
              {{ formatScope(item.scope) }}
            </div>
          </div>

          <ConfirmDialog
            v-if="canManageAccess"
            title="撤销该项授权？"
            :description="`撤销后，${item.user_name || `#${item.user_id}`} 将立即失去「${formatScope(item.scope)}」的查看权限。`"
            confirm-text="撤销授权"
            tone="danger"
            @confirm="store.revokeAccess(item.user_id, item.scope)"
          >
            <template #trigger>
              <AppleButton
                size="xs"
                variant="ghost"
                :pill="false"
                class="!text-red-600 hover:!bg-red-50"
              >
                <UserMinus class="h-3.5 w-3.5" aria-hidden="true" />
                <span>撤销</span>
              </AppleButton>
            </template>
          </ConfirmDialog>
        </li>
      </ul>

      <CollapsibleRoot v-if="canManageAccess" v-model:open="grantFormOpen" class="pt-1">
        <CollapsibleTrigger class="flex w-full items-center justify-between py-1 text-xs font-semibold text-zju-800">
          <span class="inline-flex items-center gap-1">
            <Plus class="h-3.5 w-3.5" aria-hidden="true" />
            <span>添加授权对象</span>
          </span>
          <ChevronDown
            class="h-3.5 w-3.5 transition-transform duration-150"
            :class="grantFormOpen ? 'rotate-180' : ''"
            aria-hidden="true"
          />
        </CollapsibleTrigger>
        <CollapsibleContent>
          <form class="mt-2 space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3" @submit.prevent="submitGrant">
            <div class="grid grid-cols-2 gap-2">
              <select v-model.number="grantUserId" aria-label="选择账号" class="apple-input h-8 w-full">
                <option v-for="u in grantableUsers" :key="u.user_id" :value="u.user_id">
                  {{ u.name }} #{{ u.user_id }}
                </option>
              </select>
              <select v-model="grantScope" aria-label="选择范围" class="apple-input h-8 w-full">
                <option v-for="sc in scopeOptions" :key="sc.value" :value="sc.value">
                  {{ sc.label }}
                </option>
              </select>
            </div>
            <AppleButton type="submit" variant="primary" size="sm" :pill="false" block>
              确认授权
            </AppleButton>
          </form>
        </CollapsibleContent>
      </CollapsibleRoot>
    </section>

    <!-- Familiar Places -->
    <section class="space-y-2.5 border-t border-slate-200 pt-4">
      <div class="flex items-center justify-between">
        <div>
          <h3 class="font-semibold text-slate-900">常去地点</h3>
          <p class="mt-0.5 text-[11px] text-slate-500">在这些地点附近停留不会触发陌生滞留告警</p>
        </div>
        <span class="tabular text-[11px] text-slate-400">{{ familiarPlaces.length }} 处</span>
      </div>

      <ul v-if="familiarPlaces.length > 0" class="divide-y divide-slate-100 border-y border-slate-200/80">
        <li
          v-for="f in familiarPlaces"
          :key="f.properties.place_id"
          class="flex items-center justify-between gap-2 py-2.5"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 font-medium text-slate-900">
              <span class="truncate">{{ f.properties.name }}</span>
              <span class="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                {{ formatPlaceType(f.properties.place_type) }}
              </span>
            </div>
            <p class="mt-0.5 tabular font-mono text-[11px] text-slate-400">
              半径 {{ f.properties.radius_m }} m，{{ f.geometry.coordinates[0].toFixed(4) }}, {{ f.geometry.coordinates[1].toFixed(4) }}
            </p>
          </div>

          <ConfirmDialog
            v-if="store.currentRole === 'family' || store.currentRole === 'elder'"
            title="删除常去地点？"
            :description="`移除「${f.properties.name}」后，在该处长时间停留将按普通陌生区域判定。`"
            confirm-text="删除"
            tone="danger"
            @confirm="store.removeFamiliarPlace(f.properties.place_id)"
          >
            <template #trigger>
              <button
                type="button"
                class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-slate-400 hover:bg-red-50 hover:text-red-600"
                :aria-label="`删除常去地点 ${f.properties.name}`"
              >
                <Trash2 class="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </template>
          </ConfirmDialog>
        </li>
      </ul>

      <CollapsibleRoot
        v-if="store.currentRole === 'family' || store.currentRole === 'elder'"
        v-model:open="placeFormOpen"
        class="pt-1"
      >
        <CollapsibleTrigger class="flex w-full items-center justify-between py-1 text-xs font-semibold text-zju-800">
          <span class="inline-flex items-center gap-1">
            <Plus class="h-3.5 w-3.5" aria-hidden="true" />
            <span>添加常去地点</span>
          </span>
          <ChevronDown
            class="h-3.5 w-3.5 transition-transform duration-150"
            :class="placeFormOpen ? 'rotate-180' : ''"
            aria-hidden="true"
          />
        </CollapsibleTrigger>
        <CollapsibleContent>
          <form class="mt-2 space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3" @submit.prevent="submitPlace">
            <div class="flex items-center justify-between">
              <span class="text-[11px] text-slate-500">可直接在地图上点选坐标</span>
              <AppleButton
                size="xs"
                :pill="false"
                :variant="store.pickPlaceMode ? 'primary' : 'secondary'"
                @click="togglePickOnMap"
              >
                <Crosshair class="h-3 w-3" aria-hidden="true" />
                <span>{{ store.pickPlaceMode ? '正在选点...' : '地图选点' }}</span>
              </AppleButton>
            </div>
            <div class="grid grid-cols-2 gap-2">
              <input v-model="placeName" type="text" placeholder="地点名称" class="apple-input h-8" />
              <select v-model="placeType" class="apple-input h-8">
                <option value="shop">商店</option>
                <option value="park">公园</option>
                <option value="hospital">医院</option>
                <option value="market">菜场</option>
                <option value="other">其他</option>
              </select>
            </div>
            <div class="grid grid-cols-3 gap-1.5">
              <input v-model="placeLon" type="text" aria-label="经度" placeholder="经度" class="apple-input tabular h-8 font-mono text-[11px]" />
              <input v-model="placeLat" type="text" aria-label="纬度" placeholder="纬度" class="apple-input tabular h-8 font-mono text-[11px]" />
              <input v-model="placeRadius" type="number" min="5" max="200" aria-label="半径米" placeholder="半径(m)" class="apple-input tabular h-8 font-mono text-[11px]" />
            </div>
            <AppleButton type="submit" variant="primary" size="sm" :pill="false" block>
              保存地点
            </AppleButton>
          </form>
        </CollapsibleContent>
      </CollapsibleRoot>
    </section>
  </div>
</template>
