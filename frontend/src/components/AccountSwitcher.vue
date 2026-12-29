<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Check, ChevronDown, Shield, UserCheck } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import { ROLE_META } from '@/utils/format'

const store = usePathGuardStore()
const menuOpen = ref(false)
const dropdownRef = ref<HTMLElement | null>(null)

const roleMeta = computed(() => ROLE_META[store.currentRole])

function toggleMenu() {
  const next = !menuOpen.value
  if (next) {
    store.closeMapPopover()
  }
  menuOpen.value = next
}

function handleSelectUser(userId: number) {
  menuOpen.value = false
  void store.switchUser(userId)
}

function onDocClick(e: MouseEvent) {
  if (!menuOpen.value || !dropdownRef.value) return
  if (!dropdownRef.value.contains(e.target as Node)) {
    menuOpen.value = false
  }
}

function onDocKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && menuOpen.value) {
    menuOpen.value = false
  }
}

onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onDocKeydown)
})

onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onDocKeydown)
})
</script>

<template>
  <div ref="dropdownRef" class="relative">
    <button
      type="button"
      class="apple-press flex h-10 items-center gap-2.5 rounded-full border bg-white pl-2 pr-3.5 text-left text-xs shadow-apple-sm transition-all"
      :class="
        menuOpen
          ? 'border-zju-600 ring-2 ring-zju-500/15'
          : 'border-pg-border hover:border-zju-200 hover:bg-zju-50/40'
      "
      aria-haspopup="listbox"
      :aria-expanded="menuOpen"
      aria-label="切换演示账号与角色"
      @click="toggleMenu"
    >
      <span
        class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zju-800 text-white"
        aria-hidden="true"
      >
        <UserCheck class="h-3.5 w-3.5" />
      </span>
      <div class="flex flex-col leading-tight">
        <span class="font-bold text-pg-ink">
          {{ store.currentUser?.name }}
          <span class="tabular font-mono text-[10px] font-medium text-pg-ink-subtle">
            #{{ store.currentUserId }}
          </span>
        </span>
        <span class="text-[10px] font-medium text-zju-700">{{ roleMeta.label }}</span>
      </div>
      <ChevronDown
        class="h-3.5 w-3.5 text-pg-ink-subtle transition-transform duration-200"
        :class="menuOpen ? 'rotate-180 text-zju-800' : ''"
        aria-hidden="true"
      />
    </button>

    <Transition
      enter-active-class="transition duration-200 ease-apple origin-top-right"
      enter-from-class="opacity-0 scale-95 -translate-y-1"
      enter-to-class="opacity-100 scale-100 translate-y-0"
      leave-active-class="transition duration-150 ease-in origin-top-right"
      leave-from-class="opacity-100 scale-100 translate-y-0"
      leave-to-class="opacity-0 scale-95 -translate-y-1"
    >
      <div
        v-if="menuOpen"
        role="listbox"
        aria-label="演示账号列表"
        class="absolute right-0 mt-2 w-80 rounded-3xl border border-pg-border bg-white p-2.5 shadow-apple-lg z-50"
      >
        <div class="flex items-center gap-2 px-2.5 py-2 border-b border-pg-border/80">
          <Shield class="h-4 w-4 text-zju-800 shrink-0" aria-hidden="true" />
          <div class="text-[11px] font-semibold text-pg-ink">
            切换演示身份 · 实时验证 RLS 权限隔离
          </div>
        </div>

        <ul class="mt-2 space-y-1">
          <li v-for="u in store.users.filter(x => x.role === 'worker' ? x.community === store.users.find(e => e.role==='elder' && e.elder_id===store.selectedElderId)?.community : x.role !== 'elder' || x.elder_id === store.selectedElderId)" :key="u.user_id">
            <button
              type="button"
              role="option"
              :aria-selected="u.user_id === store.currentUserId"
              class="apple-press flex w-full items-center justify-between gap-2.5 rounded-2xl px-3 py-2 text-left transition-colors"
              :class="
                u.user_id === store.currentUserId
                  ? 'bg-zju-50 text-zju-950 ring-1 ring-zju-200'
                  : 'hover:bg-pg-muted/70 text-pg-ink'
              "
              @click="handleSelectUser(u.user_id)"
            >
              <div class="min-w-0">
                <div class="flex items-center gap-1.5">
                  <span class="text-xs font-bold">{{ u.name }}</span>
                  <span class="tabular font-mono text-[10px] text-pg-ink-subtle">#{{ u.user_id }}</span>
                </div>
                <p class="mt-0.5 truncate text-[11px] text-pg-ink-muted">
                  {{ u.community }}
                  <span v-if="u.elder_id"> · 绑定老人 {{ u.elder_id }}</span>
                </p>
              </div>
              <div class="flex shrink-0 items-center gap-1.5">
                <span
                  class="rounded-full border px-2 py-0.5 text-[10px] font-semibold"
                  :class="ROLE_META[u.role]?.badgeClass"
                >
                  {{ ROLE_META[u.role]?.label }}
                </span>
                <Check
                  v-if="u.user_id === store.currentUserId"
                  class="h-3.5 w-3.5 text-zju-800"
                  aria-hidden="true"
                />
              </div>
            </button>
          </li>
        </ul>

        <div class="mt-2 rounded-2xl bg-pg-canvas px-3 py-2 text-[11px] leading-relaxed text-pg-ink-muted">
          {{ roleMeta.summary }}
        </div>
      </div>
    </Transition>
  </div>
</template>
