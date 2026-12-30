<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, ChevronDown, LogOut, UserCheck } from 'lucide-vue-next'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import { ROLE_META } from '@/utils/format'
import type { UserRole } from '@/types/api'

const props = withDefaults(
  defineProps<{
    demo?: boolean
    side?: 'bottom' | 'top' | 'right'
    compact?: boolean
  }>(),
  {
    demo: true,
    side: 'bottom',
    compact: false
  }
)

const emit = defineEmits<{ logout: [] }>()
const store = usePathGuardStore()
const menuOpen = ref(false)

function selectAccount(userId: number) {
  menuOpen.value = false
  void store.switchUser(userId)
}

// Switchable demo accounts exclude worker dispatch units and removed doctor role.
const switchableRoles: UserRole[] = ['family', 'elder', 'admin']

const roleMeta = computed(() => ROLE_META[store.currentRole])
const grouped = computed(() =>
  switchableRoles
    .map((role) => ({
      role,
      label: ROLE_META[role].label,
      users: store.users.filter(
        (u) =>
          u.role === role &&
          u.user_id !== 201 &&
          (u as { switchable?: boolean }).switchable !== false
      )
    }))
    .filter((g) => g.users.length > 0)
)
</script>

<template>
  <PopoverRoot v-model:open="menuOpen">
    <PopoverTrigger as-child>
      <button
        type="button"
        class="apple-press flex items-center gap-2 text-left transition-colors"
        :class="
          compact
            ? 'w-full rounded-lg px-2 py-1.5 hover:bg-pg-muted'
            : 'h-9 rounded-full border border-pg-border-strong bg-white pl-1.5 pr-3 text-[12px] hover:border-zju-200 hover:bg-zju-50/50'
        "
        aria-label="切换演示账号与角色"
      >
        <span
          class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-white"
          :class="roleMeta.avatarClass"
        >
          <UserCheck class="h-3.5 w-3.5" />
        </span>
        <span class="min-w-0 flex-1 truncate">
          <span class="block truncate text-[12px] font-medium text-pg-ink leading-tight">
            {{ store.currentUser?.name }}
          </span>
          <span class="block truncate text-[10px] text-pg-ink-muted leading-tight">
            {{ roleMeta.label }} · #{{ store.currentUserId }}
          </span>
        </span>
        <ChevronDown class="h-3.5 w-3.5 shrink-0 text-pg-ink-muted" />
      </button>
    </PopoverTrigger>

    <PopoverPortal>
      <PopoverContent
        :side="props.side"
        :align="compact ? 'start' : 'end'"
        :side-offset="8"
        class="pg-popover-anim z-[820] max-h-[68vh] w-[min(90vw,270px)] overflow-y-auto pg-scroll rounded-xl border border-pg-border-strong bg-white p-2 shadow-apple-lg focus:outline-none"
      >
        <div class="border-b border-pg-border px-2.5 py-2 text-[11px] font-medium text-pg-ink-muted">
          {{ roleMeta.label }} · #{{ store.currentUserId }} ·
          {{ store.dataMode === 'postgres' ? 'PostGIS' : '模拟' }}
        </div>

        <template v-if="props.demo">
          <div v-for="group in grouped" :key="group.role" class="mt-2 first:mt-1.5">
            <div class="px-2.5 py-1 text-[10px] font-medium text-pg-ink-muted">{{ group.label }}</div>
            <div class="space-y-0.5">
              <button
                v-for="u in group.users"
                :key="u.user_id"
                type="button"
                role="option"
                :aria-selected="u.user_id === store.currentUserId"
                :disabled="store.loading"
                class="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] transition-colors"
                :class="
                  u.user_id === store.currentUserId
                    ? 'bg-zju-50 font-semibold text-zju-800'
                    : 'text-pg-ink-secondary hover:bg-pg-muted hover:text-pg-ink'
                "
                @click="selectAccount(u.user_id)"
              >
                <span class="min-w-0 truncate">
                  {{ u.name }}
                  <span
                    class="ml-1 text-[11px]"
                    :class="u.user_id === store.currentUserId ? 'text-zju-600' : 'text-pg-ink-muted'"
                  >
                    {{ u.community }} #{{ u.user_id }}
                  </span>
                </span>
                <Check v-if="u.user_id === store.currentUserId" class="h-3.5 w-3.5 shrink-0 text-zju-800" />
              </button>
            </div>
          </div>
        </template>

        <button
          v-else
          type="button"
          class="mt-1 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[12px] text-pg-ink-secondary hover:bg-pg-muted hover:text-pg-ink"
          @click="emit('logout')"
        >
          <LogOut class="h-3.5 w-3.5" />
          退出登录
        </button>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
