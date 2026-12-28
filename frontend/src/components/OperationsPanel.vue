<script setup lang="ts">
import { computed, type Component } from 'vue'
import { Bell, Database, HeartPulse, KeyRound, Users, X } from 'lucide-vue-next'
import { type PanelTab, usePathGuardStore } from '@/stores/pathguard'
import { ROLE_META } from '@/utils/format'
import AlertsTab from './AlertsTab.vue'
import TasksTab from './TasksTab.vue'
import AccessTab from './AccessTab.vue'
import HealthTab from './HealthTab.vue'
import ManagementTab from './ManagementTab.vue'
import AdminTab from './AdminTab.vue'

const store = usePathGuardStore()

const TAB_DEFS: Record<PanelTab, { label: string; icon: Component }> = {
  alerts: { label: '告警', icon: Bell },
  tasks: { label: '派单', icon: Users },
  access: { label: '授权', icon: KeyRound },
  health: { label: '健康', icon: HeartPulse },
  manage: { label: '管理', icon: Database },
  admin: { label: '空间', icon: Database }
}

const visibleTabs = computed(() =>
  store.allowedTabs.map((key) => ({
    key,
    ...TAB_DEFS[key],
    label: key === 'manage' ? ({family:'行程',worker:'值班',admin:'管理'} as Record<string,string>)[store.currentRole] : TAB_DEFS[key].label
  }))
)

const openTaskCount = computed(() => store.tasks.filter((t) => !t.end_time).length)
const roleMeta = computed(() => ROLE_META[store.currentRole])
</script>

<template>
  <aside
    class="apple-glass-strong flex h-full w-full flex-col overflow-hidden rounded-3xl lg:w-[404px] xl:w-[432px]"
    aria-label="运行与权限操作面板"
  >
    <!-- Panel Header -->
    <div class="flex shrink-0 items-center justify-between gap-2 px-5 pt-4 pb-3">
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h2 class="text-sm font-bold text-pg-ink">守护工作台</h2>
          <span
            class="rounded-full border px-2 py-0.5 text-[10px] font-semibold"
            :class="roleMeta.badgeClass"
          >
            {{ roleMeta.label }}
          </span>
        </div>
        <p class="mt-0.5 truncate text-[11px] text-pg-ink-subtle">
          {{ store.currentUser?.name }} · 按当前角色权限动态渲染
        </p>
      </div>

      <button
        type="button"
        class="apple-press flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-pg-muted/80 text-pg-ink-muted hover:bg-zju-50 hover:text-zju-800"
        aria-label="收起守护工作台"
        @click="store.inspectorOpen = false"
      >
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>

    <!-- Apple Segmented Pill Navigation -->
    <div class="shrink-0 px-4 pb-3">
      <nav
        class="flex items-center gap-1 rounded-2xl bg-pg-muted/90 p-1 border border-pg-border/70"
        role="tablist"
        aria-label="功能分区"
      >
        <button
          v-for="tab in visibleTabs"
          :key="tab.key"
          type="button"
          role="tab"
          :aria-selected="store.activeTab === tab.key"
          class="apple-press relative flex h-9 min-w-0 flex-1 items-center justify-center gap-1.5 rounded-xl px-2 text-xs font-semibold transition-all"
          :class="
            store.activeTab === tab.key
              ? 'bg-white text-zju-800 shadow-apple-sm ring-1 ring-zju-800/10'
              : 'text-pg-ink-muted hover:text-pg-ink'
          "
          @click="store.activeTab = tab.key"
        >
          <component :is="tab.icon" class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span class="truncate">{{ tab.label }}</span>
          <span
            v-if="tab.key === 'alerts' && store.activeAlert"
            class="h-2 w-2 shrink-0 rounded-full"
            :class="
              store.activeAlert.level === 3
                ? 'bg-red-600 animate-pulse'
                : store.activeAlert.level === 2
                  ? 'bg-orange-500'
                  : 'bg-amber-500'
            "
            aria-hidden="true"
          />
          <span
            v-if="tab.key === 'tasks' && openTaskCount > 0"
            class="tabular inline-flex h-4 min-w-[16px] items-center justify-center rounded-full bg-zju-800 px-1 text-[10px] font-bold text-white"
          >
            {{ openTaskCount }}
          </span>
        </button>
      </nav>
    </div>

    <!-- Scrollable Tab Body -->
    <div class="pg-scroll min-h-0 flex-1 overflow-y-auto px-4 pb-5 pt-1">
      <AlertsTab v-if="store.activeTab === 'alerts'" />
      <TasksTab v-else-if="store.activeTab === 'tasks'" />
      <AccessTab v-else-if="store.activeTab === 'access'" />
      <HealthTab v-else-if="store.activeTab === 'health'" />
      <ManagementTab v-else-if="store.activeTab === 'manage'" :key="store.currentUserId" />
      <AdminTab v-else-if="store.activeTab === 'admin'" />
    </div>
  </aside>
</template>
