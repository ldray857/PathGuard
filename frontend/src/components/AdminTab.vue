<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRightLeft, Lock, Route, ShieldAlert, Users } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { ROLE_META, formatAreaWan, formatDateTimeCompact } from '@/utils/format'
import AppleButton from '@/components/ui/AppleButton.vue'
import StatusPill from '@/components/ui/StatusPill.vue'

const store = usePathGuardStore()

const dangerZones = computed(() => store.mapLayers?.danger_zones?.features ?? [])
const walkways = computed(() => store.mapLayers?.walkways?.features ?? [])
const workers = computed(() => store.mapLayers?.workers?.features ?? [])
</script>

<template>
  <div class="space-y-4">
    <!-- RLS Notice -->
    <section class="flex items-start gap-2.5 rounded-2xl border border-zju-100 bg-zju-50/70 p-3.5 text-xs text-zju-950">
      <Lock class="mt-0.5 h-4 w-4 shrink-0 text-zju-800" aria-hidden="true" />
      <p class="leading-relaxed">
        最小权限原则：系统管理员维护公共空间要素与账号绑定，RLS 行级安全禁止访问任何老人个人实时位置、历史轨迹与健康记录。
      </p>
    </section>

    <!-- Danger Zones -->
    <section class="apple-card p-4">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <ShieldAlert class="h-4 w-4 text-red-600" aria-hidden="true" />
          <span>公共风险区 / 禁入区</span>
        </h3>
        <span class="tabular rounded-full bg-pg-muted px-2 py-0.5 text-[11px] font-semibold text-pg-ink-subtle">
          {{ dangerZones.length }} 处
        </span>
      </div>
      <div v-if="dangerZones.length === 0" class="text-xs text-pg-ink-subtle">暂无风险区图层</div>
      <ul v-else class="space-y-2 text-xs">
        <li
          v-for="dz in dangerZones"
          :key="dz.properties.zone_id"
          class="flex items-center justify-between rounded-2xl border border-pg-border/80 bg-pg-canvas/65 px-3 py-2.5"
        >
          <div>
            <div class="font-bold text-pg-ink">
              {{ dz.properties.name || `风险区 #${dz.properties.zone_id}` }}
            </div>
            <div class="mt-0.5 text-[11px] text-pg-ink-subtle">类型：{{ dz.properties.zone_type }}</div>
          </div>
          <div class="flex flex-col items-end gap-1">
            <StatusPill :tone="dz.properties.is_forbidden ? 'danger' : 'warning'">
              {{ dz.properties.is_forbidden ? '禁入区' : '警示区' }}
            </StatusPill>
            <div v-if="dz.properties.area_m2" class="tabular font-mono text-[10px] text-pg-ink-subtle">
              {{ formatAreaWan(dz.properties.area_m2) }}
            </div>
          </div>
        </li>
      </ul>
    </section>

    <!-- Walkways -->
    <section class="apple-card p-4">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <Route class="h-4 w-4 text-sky-600" aria-hidden="true" />
          <span>参考步道网络</span>
        </h3>
        <span class="tabular rounded-full bg-pg-muted px-2 py-0.5 text-[11px] font-semibold text-pg-ink-subtle">
          {{ walkways.length }} 条
        </span>
      </div>
      <div v-if="walkways.length === 0" class="text-xs text-pg-ink-subtle">暂无步道要素</div>
      <ul v-else class="space-y-2 text-xs">
        <li
          v-for="w in walkways"
          :key="w.properties.path_id"
          class="flex items-center justify-between rounded-2xl border border-pg-border/80 bg-pg-canvas/65 px-3 py-2.5"
        >
          <span class="font-semibold text-pg-ink">{{ w.properties.name }}</span>
          <span class="tabular font-mono text-[11px] text-pg-ink-subtle">
            #{{ w.properties.path_id }}
            <span v-if="w.properties.length_m"> · {{ w.properties.length_m.toFixed(0) }}m</span>
          </span>
        </li>
      </ul>
    </section>

    <!-- Workers Duty Roster -->
    <section class="apple-card p-4">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="flex items-center gap-2 text-sm font-bold text-pg-ink">
          <Users class="h-4 w-4 text-zju-800" aria-hidden="true" />
          <span>值班网格员状态</span>
        </h3>
        <span class="tabular rounded-full bg-pg-muted px-2 py-0.5 text-[11px] font-semibold text-pg-ink-subtle">
          {{ workers.length }} 人
        </span>
      </div>
      <ul class="space-y-2 text-xs">
        <li
          v-for="wk in workers"
          :key="wk.properties.user_id"
          class="flex items-center justify-between rounded-2xl border border-pg-border/80 bg-pg-canvas/65 px-3 py-2.5"
        >
          <div>
            <span class="font-bold text-pg-ink">{{ wk.properties.name }}</span>
            <span class="tabular ml-1.5 font-mono text-[10px] text-pg-ink-subtle">#{{ wk.properties.user_id }}</span>
            <div class="mt-0.5 text-[10px] text-pg-ink-subtle">
              {{ wk.properties.community || '小河社区' }}
              <span v-if="wk.properties.recorded_at"> · {{ formatDateTimeCompact(wk.properties.recorded_at) }}</span>
            </div>
          </div>
          <StatusPill :tone="wk.properties.on_duty ? 'safe' : 'neutral'" dot>
            {{ wk.properties.on_duty ? '值班中' : '离线' }}
          </StatusPill>
        </li>
      </ul>
    </section>

    <!-- Demo User Roster with One-Click Role Switch Buttons -->
    <section class="apple-card p-4">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="text-sm font-bold text-pg-ink">演示账号清单</h3>
        <span class="tabular rounded-full bg-pg-muted px-2 py-0.5 text-[11px] font-semibold text-pg-ink-subtle">
          {{ store.users.length }} 个
        </span>
      </div>
      <ul class="space-y-2">
        <li
          v-for="u in store.users"
          :key="u.user_id"
          class="flex items-center justify-between gap-2 rounded-2xl border border-pg-border/80 bg-pg-canvas/65 px-3 py-2 text-xs"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-1.5">
              <span class="font-bold text-pg-ink">{{ u.name }}</span>
              <span class="tabular font-mono text-[10px] text-pg-ink-subtle">#{{ u.user_id }}</span>
            </div>
            <span
              class="mt-1 inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold"
              :class="ROLE_META[u.role]?.badgeClass"
            >
              {{ ROLE_META[u.role]?.label }}
            </span>
          </div>
          <AppleButton
            v-if="u.user_id !== store.currentUserId"
            size="xs"
            variant="soft"
            @click="store.switchUser(u.user_id)"
          >
            <ArrowRightLeft class="h-3 w-3" aria-hidden="true" />
            <span>切换</span>
          </AppleButton>
          <StatusPill v-else tone="zju">当前</StatusPill>
        </li>
      </ul>
    </section>
  </div>
</template>
