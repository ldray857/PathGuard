<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRightLeft, ChevronDown, Lock } from 'lucide-vue-next'
import { CollapsibleContent, CollapsibleRoot, CollapsibleTrigger } from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import { ROLE_META, formatAreaWan } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

const store = usePathGuardStore()

const dangerZones = computed(() => store.mapLayers?.danger_zones?.features ?? [])
const walkways = computed(() => store.mapLayers?.walkways?.features ?? [])
const workers = computed(() => store.mapLayers?.workers?.features ?? [])

const zonesOpen = ref(true)
const walkwaysOpen = ref(false)
const workersOpen = ref(true)
const usersOpen = ref(false)
</script>

<template>
  <div class="space-y-4 text-xs">
    <div class="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-[11px] leading-relaxed text-slate-600">
      <Lock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
      <span>公共设施维护视图：不显示个人定位和健康数据，仅管理风险区、参考步道与值班人员。</span>
    </div>

    <!-- Danger Zones -->
    <CollapsibleRoot v-model:open="zonesOpen" class="border-b border-slate-200 pb-3">
      <CollapsibleTrigger class="flex w-full items-center justify-between py-1 font-semibold text-slate-900">
        <span>
          风险与禁入区域
          <span class="ml-1 tabular font-normal text-slate-400">{{ dangerZones.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="zonesOpen ? 'rotate-180' : ''"
        />
      </CollapsibleTrigger>
      <CollapsibleContent class="mt-1.5 divide-y divide-slate-100">
        <div
          v-for="dz in dangerZones"
          :key="dz.properties.zone_id"
          class="flex items-center justify-between gap-2 py-2"
        >
          <span class="truncate font-medium text-slate-900">
            {{ dz.properties.name || `#${dz.properties.zone_id}` }}
          </span>
          <div class="flex shrink-0 items-center gap-2">
            <span v-if="dz.properties.area_m2" class="tabular font-mono text-[11px] text-slate-400">
              {{ formatAreaWan(dz.properties.area_m2) }}
            </span>
            <StatusPill :tone="dz.properties.is_forbidden ? 'danger' : 'warning'">
              {{ dz.properties.is_forbidden ? '禁入' : '警示' }}
            </StatusPill>
          </div>
        </div>
      </CollapsibleContent>
    </CollapsibleRoot>

    <!-- Walkways -->
    <CollapsibleRoot v-model:open="walkwaysOpen" class="border-b border-slate-200 pb-3">
      <CollapsibleTrigger class="flex w-full items-center justify-between py-1 font-semibold text-slate-900">
        <span>
          参考步行道路
          <span class="ml-1 tabular font-normal text-slate-400">{{ walkways.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="walkwaysOpen ? 'rotate-180' : ''"
        />
      </CollapsibleTrigger>
      <CollapsibleContent class="mt-1.5 divide-y divide-slate-100">
        <div
          v-for="w in walkways"
          :key="w.properties.path_id"
          class="flex items-center justify-between py-2"
        >
          <span class="truncate text-slate-800">{{ w.properties.name }}</span>
          <span class="tabular font-mono text-[11px] text-slate-400">
            {{ w.properties.length_m ? `${w.properties.length_m.toFixed(0)} m` : `#${w.properties.path_id}` }}
          </span>
        </div>
      </CollapsibleContent>
    </CollapsibleRoot>

    <!-- Workers -->
    <CollapsibleRoot v-model:open="workersOpen" class="border-b border-slate-200 pb-3">
      <CollapsibleTrigger class="flex w-full items-center justify-between py-1 font-semibold text-slate-900">
        <span>
          值班网格员
          <span class="ml-1 tabular font-normal text-slate-400">{{ workers.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="workersOpen ? 'rotate-180' : ''"
        />
      </CollapsibleTrigger>
      <CollapsibleContent class="mt-1.5 divide-y divide-slate-100">
        <div
          v-for="wk in workers"
          :key="wk.properties.user_id"
          class="flex items-center justify-between py-2"
        >
          <div>
            <span class="font-medium text-slate-900">{{ wk.properties.name }}</span>
            <span class="ml-1.5 font-mono text-[11px] text-slate-400">#{{ wk.properties.user_id }}</span>
          </div>
          <StatusPill :tone="wk.properties.on_duty ? 'safe' : 'neutral'" dot>
            {{ wk.properties.on_duty ? '在岗' : '离岗' }}
          </StatusPill>
        </div>
      </CollapsibleContent>
    </CollapsibleRoot>

    <!-- Account Roster -->
    <CollapsibleRoot v-model:open="usersOpen">
      <CollapsibleTrigger class="flex w-full items-center justify-between py-1 font-semibold text-slate-900">
        <span>
          系统账号列表
          <span class="ml-1 tabular font-normal text-slate-400">{{ store.users.length }}</span>
        </span>
        <ChevronDown
          class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
          :class="usersOpen ? 'rotate-180' : ''"
        />
      </CollapsibleTrigger>
      <CollapsibleContent class="mt-1.5 divide-y divide-slate-100">
        <div
          v-for="u in store.users"
          :key="u.user_id"
          class="flex items-center justify-between gap-2 py-2"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 font-medium text-slate-900">
              <span class="truncate">{{ u.name }}</span>
              <span class="font-mono text-[10px] text-slate-400">#{{ u.user_id }}</span>
            </div>
            <div class="text-[11px] text-slate-500">{{ ROLE_META[u.role]?.label }}</div>
          </div>
          <AppleButton
            v-if="u.user_id !== store.currentUserId"
            size="xs"
            variant="secondary"
            :pill="false"
            @click="store.switchUser(u.user_id)"
          >
            <ArrowRightLeft class="h-3 w-3" aria-hidden="true" />
            <span>切换</span>
          </AppleButton>
          <span v-else class="text-[11px] font-semibold text-zju-800">当前账号</span>
        </div>
      </CollapsibleContent>
    </CollapsibleRoot>
  </div>
</template>
