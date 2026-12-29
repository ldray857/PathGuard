<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Check,
  ChevronDown,
  Eye,
  EyeOff,
  HelpCircle,
  LayoutPanelLeft,
  LogOut,
  Map as MapIcon,
  RotateCcw,
  Settings,
  Users,
  Watch
} from 'lucide-vue-next'
import {
  CollapsibleContent,
  CollapsibleRoot,
  CollapsibleTrigger,
  PopoverContent,
  PopoverPortal,
  PopoverRoot,
  PopoverTrigger
} from 'reka-ui'
import { usePathGuardStore } from '@/stores/pathguard'
import { usePreferencesStore } from '@/stores/preferences'
import { ROLE_META } from '@/utils/format'
import type { AppUser } from '@/types/api'

const emit = defineEmits<{ walks: [] }>()

const store = usePathGuardStore()
const prefs = usePreferencesStore()

const open = ref(false)
const showAllAccounts = ref(false)

const roleMeta = computed(() => ROLE_META[store.currentRole])

const currentElderCommunity = computed(() => {
  return store.users.find((u) => u.role === 'elder' && u.elder_id === store.selectedElderId)?.community
})

const loggedInUsers = computed<AppUser[]>(() => {
  const byId = new Map(store.users.map((u) => [u.user_id, u]))
  const list: AppUser[] = []
  const seen = new Set<number>()
  const push = (u?: AppUser) => {
    if (!u || seen.has(u.user_id)) return
    seen.add(u.user_id)
    list.push(u)
  }

  for (const id of prefs.loggedInUserIds) {
    push(byId.get(id))
  }
  push(store.currentUser)

  // Always surface the currently viewed elder and workers from the same community for quick switching
  const selectedElderUser = store.users.find(
    (u) => u.role === 'elder' && u.elder_id === store.selectedElderId
  )
  push(selectedElderUser)
  if (currentElderCommunity.value) {
    for (const u of store.users) {
      if (u.role === 'worker' && u.community === currentElderCommunity.value) {
        push(u)
      }
    }
  }
  return list
})

const otherUsers = computed<AppUser[]>(() => {
  const activeIds = new Set(loggedInUsers.value.map((u) => u.user_id))
  return store.users.filter((u) => {
    if (activeIds.has(u.user_id)) return false
    if (u.role === 'worker' && currentElderCommunity.value) {
      return u.community === currentElderCommunity.value
    }
    return true
  })
})

function initials(name: string): string {
  return name.slice(0, 1) || 'U'
}

function selectUser(userId: number) {
  open.value = false
  showAllAccounts.value = false
  prefs.ensureLoggedIn(userId)
  void store.switchUser(userId)
}

function handleSignOut() {
  const nextId = prefs.signOutUser(store.currentUserId)
  open.value = false
  if (nextId !== null) {
    void store.switchUser(nextId)
  } else {
    prefs.restoreDefaultAccounts()
    void store.switchUser(201)
  }
}

function openWalks() {
  open.value = false
  emit('walks')
}

function openSettingsTab(tab: 'display' | 'shortcuts') {
  open.value = false
  prefs.openSettings(tab)
}

function toggleInspector() {
  open.value = false
  store.inspectorOpen = !store.inspectorOpen
}

function resetLayout() {
  open.value = false
  prefs.resetLayout()
  store.notify('窗口布局已恢复默认', 'info')
}
</script>

<template>
  <div class="pointer-events-auto fixed bottom-4 left-4 z-[470] flex items-center gap-1.5">
    <PopoverRoot v-model:open="open">
      <PopoverTrigger as-child>
        <button
          type="button"
          class="apple-glass-strong apple-press group flex h-10 items-center gap-2.5 rounded-xl pl-2 pr-3 text-left transition-colors hover:border-slate-300"
          :class="open ? 'border-zju-600 ring-2 ring-zju-500/15' : ''"
          aria-label="切换演示账号与角色"
        >
          <span
            class="relative flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-xs font-bold"
            :class="roleMeta.avatarClass"
            aria-hidden="true"
          >
            {{ initials(store.currentUser?.name ?? '') }}
            <Watch
              v-if="store.currentRole === 'elder'"
              class="absolute -bottom-1 -right-1 h-3 w-3 rounded-full bg-white p-0.5 text-zju-800 shadow"
            />
          </span>
          <div class="flex min-w-0 flex-col leading-tight">
            <span class="max-w-[96px] truncate text-xs font-semibold text-slate-900">
              {{ store.currentUser?.name }}
            </span>
            <span class="text-[10px] text-slate-500">
              {{ roleMeta.shortTag }}
            </span>
          </div>
        </button>
      </PopoverTrigger>

      <PopoverPortal>
        <PopoverContent
          side="top"
          align="start"
          :side-offset="10"
          :collision-padding="12"
          class="pg-popover-anim apple-glass-strong z-[600] w-[268px] rounded-2xl p-2 text-xs text-slate-900 outline-none"
        >
          <!-- Current Account Header -->
          <div class="flex items-center gap-2.5 px-2.5 py-2">
            <span
              class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-sm font-bold"
              :class="roleMeta.avatarClass"
              aria-hidden="true"
            >
              {{ initials(store.currentUser?.name ?? '') }}
            </span>
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <span class="truncate text-[13px] font-semibold text-slate-900">
                  {{ store.currentUser?.name }}
                </span>
                <span class="tabular font-mono text-[10px] text-slate-400">
                  #{{ store.currentUserId }}
                </span>
              </div>
              <div class="text-[11px] text-slate-500">
                {{ roleMeta.label }}
              </div>
            </div>
          </div>

          <div class="my-1 h-px bg-slate-200/80" />

          <!-- Signed-in Accounts Quick Switch -->
          <div class="px-2.5 pb-1 pt-1 text-[11px] font-medium text-slate-400">
            常用账号
          </div>
          <ul
            role="listbox"
            aria-label="已登录账号列表"
            class="pg-scroll max-h-[248px] space-y-0.5 overflow-y-auto"
          >
            <li v-for="u in loggedInUsers" :key="u.user_id">
              <button
                type="button"
                role="option"
                :aria-selected="u.user_id === store.currentUserId"
                class="apple-press flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left transition-colors"
                :class="
                  u.user_id === store.currentUserId
                    ? 'bg-zju-50 text-zju-950'
                    : 'text-slate-800 hover:bg-slate-100/80'
                "
                @click="selectUser(u.user_id)"
              >
                <span
                  class="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[10px] font-bold"
                  :class="ROLE_META[u.role]?.avatarClass"
                  aria-hidden="true"
                >
                  {{ initials(u.name) }}
                </span>
                <div class="min-w-0 flex-1 leading-tight">
                  <div class="flex items-center gap-1">
                    <span class="truncate text-xs font-medium">{{ u.name }}</span>
                    <span class="tabular font-mono text-[10px] text-slate-400">#{{ u.user_id }}</span>
                  </div>
                  <div class="text-[10px] text-slate-500">
                    {{ ROLE_META[u.role]?.label }}
                  </div>
                </div>
                <Check
                  v-if="u.user_id === store.currentUserId"
                  class="h-3.5 w-3.5 shrink-0 text-zju-800"
                  aria-hidden="true"
                />
              </button>
            </li>
          </ul>

          <!-- Collapsible Other Accounts -->
          <CollapsibleRoot v-if="otherUsers.length > 0" v-model:open="showAllAccounts" class="mt-0.5">
            <CollapsibleTrigger
              class="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[11px] font-medium text-slate-500 hover:bg-slate-100/80 hover:text-slate-900"
            >
              <span class="inline-flex items-center gap-2">
                <Users class="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                <span>其他账号（{{ otherUsers.length }}）</span>
              </span>
              <ChevronDown
                class="h-3.5 w-3.5 text-slate-400 transition-transform duration-150"
                :class="showAllAccounts ? 'rotate-180' : ''"
                aria-hidden="true"
              />
            </CollapsibleTrigger>
            <CollapsibleContent class="pg-scroll mt-0.5 max-h-[140px] space-y-0.5 overflow-y-auto pl-1">
              <button
                v-for="u in otherUsers"
                :key="u.user_id"
                type="button"
                role="option"
                :aria-selected="false"
                class="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left hover:bg-slate-100/80"
                @click="selectUser(u.user_id)"
              >
                <div class="min-w-0 leading-tight">
                  <div class="flex items-center gap-1">
                    <span class="truncate text-[11px] font-medium text-slate-900">{{ u.name }}</span>
                    <span class="tabular font-mono text-[10px] text-slate-400">#{{ u.user_id }}</span>
                  </div>
                  <div class="text-[10px] text-slate-500">
                    {{ ROLE_META[u.role]?.label }}<span v-if="u.community">，{{ u.community }}</span>
                  </div>
                </div>
              </button>
            </CollapsibleContent>
          </CollapsibleRoot>

          <div class="my-1.5 h-px bg-slate-200/80" />

          <!-- Utility Menu -->
          <div class="space-y-0.5">
            <button
              type="button"
              class="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-slate-100/80"
              @click="toggleInspector"
            >
              <span class="inline-flex items-center gap-2 font-medium">
                <LayoutPanelLeft class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                <span>{{ store.inspectorOpen ? '收起右侧边栏' : '展开右侧边栏' }}</span>
              </span>
              <span class="font-mono text-[10px] text-slate-400">Ctrl+I</span>
            </button>

            <button
              type="button"
              class="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-slate-100/80"
              @click="openWalks"
            >
              <span class="inline-flex items-center gap-2 font-medium">
                <MapIcon class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                <span>四区离线轨迹</span>
              </span>
            </button>

            <button
              type="button"
              class="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-slate-100/80"
              @click="resetLayout"
            >
              <span class="inline-flex items-center gap-2 font-medium">
                <RotateCcw class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                <span>恢复默认布局</span>
              </span>
            </button>

            <button
              type="button"
              class="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-slate-100/80"
              @click="openSettingsTab('display')"
            >
              <span class="inline-flex items-center gap-2 font-medium">
                <Settings class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                <span>系统设置</span>
              </span>
              <span class="font-mono text-[10px] text-slate-400">Ctrl+,</span>
            </button>
          </div>

          <div class="my-1.5 h-px bg-slate-200/80" />

          <div class="space-y-0.5">
            <button
              type="button"
              class="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-slate-100/80"
              @click="openSettingsTab('shortcuts')"
            >
              <span class="inline-flex items-center gap-2 font-medium">
                <HelpCircle class="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                <span>键盘快捷键</span>
              </span>
            </button>

            <button
              type="button"
              class="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-slate-700 hover:bg-red-50 hover:text-red-700"
              @click="handleSignOut"
            >
              <LogOut class="h-3.5 w-3.5 opacity-80" aria-hidden="true" />
              <span>退出当前账号</span>
            </button>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>

    <!-- Toggle Map Overlays -->
    <button
      type="button"
      class="apple-glass-strong apple-press flex h-10 w-10 items-center justify-center rounded-xl text-slate-600 transition-colors hover:border-slate-300 hover:text-zju-800"
      :class="prefs.zenMode ? '!border-zju-500 !bg-zju-50 !text-zju-800' : ''"
      :title="prefs.zenMode ? '显示地图浮层' : '隐藏地图浮层'"
      :aria-label="prefs.zenMode ? '显示地图浮层' : '隐藏地图浮层'"
      @click="prefs.zenMode = !prefs.zenMode"
    >
      <Eye v-if="prefs.zenMode" class="h-4 w-4" aria-hidden="true" />
      <EyeOff v-else class="h-4 w-4" aria-hidden="true" />
    </button>

    <!-- Quick Settings -->
    <button
      type="button"
      class="apple-glass-strong apple-press flex h-10 w-10 items-center justify-center rounded-xl text-slate-600 transition-colors hover:border-slate-300 hover:text-zju-800"
      title="系统设置 (Ctrl+,)"
      aria-label="打开设置"
      @click="prefs.openSettings('display')"
    >
      <Settings class="h-4 w-4" aria-hidden="true" />
    </button>
  </div>
</template>
