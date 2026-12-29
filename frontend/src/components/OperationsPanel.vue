<script setup lang="ts">
import { computed } from 'vue'
import {
  BatteryCharging,
  GripVertical,
  MapPin,
  Move,
  PanelRight,
  WifiOff,
  X
} from 'lucide-vue-next'
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'
import { type PanelTab, usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import { ALERT_LEVEL_META, ROLE_META, formatTimeShort } from '@/utils/format'
import AlertsTab from './AlertsTab.vue'
import TasksTab from './TasksTab.vue'
import AccessTab from './AccessTab.vue'
import HealthTab from './HealthTab.vue'
import ManagementTab from './ManagementTab.vue'
import AdminTab from './AdminTab.vue'

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const TAB_LABELS: Record<PanelTab, string> = {
  alerts: '告警',
  tasks: '协助',
  access: '授权',
  health: '健康',
  manage: '管理',
  admin: '设施'
}

const visibleTabs = computed(() =>
  store.allowedTabs.map((key) => ({
    key,
    label:
      key === 'manage'
        ? ({ family: '行程', worker: '值班', admin: '维护' } as Record<string, string>)[
            store.currentRole
          ] ?? '管理'
        : TAB_LABELS[key]
  }))
)

const openTaskCount = computed(() => store.tasks.filter((t) => !t.end_time).length)
const roleMeta = computed(() => ROLE_META[store.currentRole])

const elderName = computed(() => store.overview?.elder?.name ?? '受护老人')
const elderCommunity = computed(
  () => store.overview?.elder?.community ?? store.currentUser?.community ?? '小河社区'
)

const isOffline = computed(() =>
  Boolean(store.simState?.offline || store.effectiveLatestState?.offline)
)

const lastSeenText = computed(() => {
  const raw =
    store.effectiveLatestState?.last_valid_at ??
    store.effectiveLatestState?.last_reported_at ??
    store.simState?.sim_time
  return raw ? formatTimeShort(raw) : '--:--:--'
})

const batteryText = computed(() => {
  const b = store.effectiveLatestState?.battery
  return typeof b === 'number' ? `${b}%` : null
})

const workerSelf = computed(() =>
  store.mapLayers?.workers?.features?.find((f) => f.properties.user_id === store.currentUserId)
)

const headerInfo = computed(() => {
  const role = store.currentRole
  if (role === 'worker') {
    const onDuty = workerSelf.value?.properties?.on_duty ?? true
    return {
      title: store.currentUser?.name ?? '社区网格员',
      subtitle: `${store.currentUser?.community ?? '小河社区'}，${onDuty ? '当前在岗' : '当前离岗'}`,
      initial: (store.currentUser?.name ?? '网').slice(0, 1)
    }
  }
  if (role === 'doctor') {
    return {
      title: `${elderName.value}的健康档案`,
      subtitle: `${elderCommunity.value}，仅展示体征与异常上报`,
      initial: elderName.value.slice(0, 1)
    }
  }
  if (role === 'admin') {
    const zoneCount = store.mapLayers?.danger_zones?.features?.length ?? 0
    const workerCount = store.mapLayers?.workers?.features?.length ?? 0
    return {
      title: '社区空间与设备',
      subtitle: `${zoneCount} 处风险区域，${workerCount} 名值班网格员`,
      initial: '管'
    }
  }
  return {
    title: elderName.value,
    subtitle: elderCommunity.value,
    initial: elderName.value.slice(0, 1)
  }
})
</script>

<template>
  <aside
    class="flex h-full w-full flex-col overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-[0_14px_38px_rgba(15,23,42,0.12)]"
    aria-label="运行与权限操作面板"
  >
    <!-- Contextual Subject Header -->
    <div
      data-panel-drag
      class="shrink-0 border-b border-slate-100 bg-slate-50/70 px-4 pb-3 pt-3.5"
      :class="prefs.inspectorFloating ? 'cursor-grab active:cursor-grabbing' : ''"
    >
      <div class="flex items-start justify-between gap-2">
        <div class="flex min-w-0 items-center gap-2.5">
          <GripVertical
            v-if="prefs.inspectorFloating"
            class="h-4 w-4 shrink-0 text-slate-400"
            aria-hidden="true"
          />
          <span
            class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-sm font-bold"
            :class="roleMeta.avatarClass"
            aria-hidden="true"
          >
            {{ headerInfo.initial }}
          </span>
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <h2 class="truncate text-[15px] font-bold leading-tight text-slate-900">
                {{ headerInfo.title }}
              </h2>
              <span
                class="shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-medium"
                :class="roleMeta.badgeClass"
              >
                {{ roleMeta.shortTag }}
              </span>
            </div>
            <p class="mt-0.5 truncate text-xs text-slate-500">
              {{ headerInfo.subtitle }}
            </p>
          </div>
        </div>

        <div class="flex shrink-0 items-center gap-1">
          <button
            type="button"
            class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
            :title="prefs.inspectorFloating ? '贴靠右侧' : '转为悬浮窗口'"
            :aria-label="prefs.inspectorFloating ? '贴靠右侧' : '转为悬浮窗口'"
            @click="prefs.inspectorFloating = !prefs.inspectorFloating"
          >
            <PanelRight v-if="prefs.inspectorFloating" class="h-3.5 w-3.5" aria-hidden="true" />
            <Move v-else class="h-3.5 w-3.5" aria-hidden="true" />
          </button>

          <button
            type="button"
            class="apple-press flex h-7 w-7 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
            aria-label="收起守护工作台"
            @click="store.inspectorOpen = false"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>

      <!-- Compact Real-World Telemetry Strip for Elder / Family -->
      <div
        v-if="store.currentRole === 'family' || store.currentRole === 'elder'"
        class="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/70 pt-2.5 text-[11px]"
      >
        <div class="flex items-center gap-2">
          <span
            v-if="store.activeAlert"
            class="inline-flex items-center gap-1.5 font-semibold"
            :class="
              store.activeAlert.level === 3
                ? 'text-red-700'
                : store.activeAlert.level === 2
                  ? 'text-orange-700'
                  : 'text-amber-700'
            "
          >
            <span
              class="h-2 w-2 rounded-full"
              :class="
                store.activeAlert.level === 3
                  ? 'bg-red-600 animate-pulse'
                  : store.activeAlert.level === 2
                    ? 'bg-orange-500'
                    : 'bg-amber-500'
              "
            />
            {{ ALERT_LEVEL_META[store.activeAlert.level].shortLabel }}
          </span>
          <span v-else-if="isOffline" class="inline-flex items-center gap-1 font-medium text-red-700">
            <WifiOff class="h-3.5 w-3.5" aria-hidden="true" />
            手表离线
          </span>
          <span v-else class="inline-flex items-center gap-1.5 font-medium text-emerald-700">
            <span class="h-2 w-2 rounded-full bg-emerald-500" />
            出行正常
          </span>
        </div>

        <div class="flex items-center gap-3 text-slate-500">
          <span v-if="store.canSeeElderLocation" class="inline-flex items-center gap-1 tabular">
            <MapPin class="h-3 w-3 text-slate-400" aria-hidden="true" />
            {{ lastSeenText }}
          </span>
          <span v-if="store.canSeeElderLocation && batteryText" class="inline-flex items-center gap-1 tabular">
            <BatteryCharging class="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            {{ batteryText }}
          </span>
        </div>
      </div>
    </div>

    <!-- Clean Underline Navigation Tabs -->
    <TabsRoot
      :model-value="store.activeTab"
      class="flex min-h-0 flex-1 flex-col"
      @update:model-value="(v) => (store.activeTab = v as PanelTab)"
    >
      <div class="shrink-0 border-b border-slate-200 px-3">
        <TabsList class="flex items-center gap-1" aria-label="功能分区">
          <TabsTrigger
            v-for="tab in visibleTabs"
            :key="tab.key"
            :value="tab.key"
            class="relative flex h-10 flex-1 items-center justify-center gap-1.5 border-b-2 border-transparent px-1 text-xs font-medium text-slate-500 transition-colors hover:text-slate-900 data-[state=active]:border-zju-800 data-[state=active]:font-semibold data-[state=active]:text-zju-800"
          >
            <span class="truncate">{{ tab.label }}</span>
            <span
              v-if="tab.key === 'alerts' && store.activeAlert"
              class="h-1.5 w-1.5 shrink-0 rounded-full"
              :class="
                store.activeAlert.level === 3
                  ? 'bg-red-600'
                  : store.activeAlert.level === 2
                    ? 'bg-orange-500'
                    : 'bg-amber-500'
              "
              aria-hidden="true"
            />
            <span
              v-if="tab.key === 'tasks' && openTaskCount > 0"
              class="tabular inline-flex h-4 min-w-[16px] items-center justify-center rounded-full bg-zju-800 px-1 text-[10px] font-semibold text-white"
            >
              {{ openTaskCount }}
            </span>
          </TabsTrigger>
        </TabsList>
      </div>

      <!-- Scrollable Tab Body -->
      <div class="pg-scroll min-h-0 flex-1 overflow-y-auto px-4 py-4">
        <TabsContent value="alerts" class="outline-none">
          <AlertsTab />
        </TabsContent>
        <TabsContent value="tasks" class="outline-none">
          <TasksTab />
        </TabsContent>
        <TabsContent value="access" class="outline-none">
          <AccessTab />
        </TabsContent>
        <TabsContent value="health" class="outline-none">
          <HealthTab />
        </TabsContent>
        <TabsContent value="manage" class="outline-none">
          <ManagementTab :key="store.currentUserId" />
        </TabsContent>
        <TabsContent value="admin" class="outline-none">
          <AdminTab />
        </TabsContent>
      </div>
    </TabsRoot>
  </aside>
</template>
