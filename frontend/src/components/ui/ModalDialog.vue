<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle
} from 'reka-ui'
import { Search, X } from 'lucide-vue-next'

export interface ModalNavItem {
  key: string
  label: string
  group: string
  icon: unknown
  badge?: string | number | null
  badgeTone?: 'danger' | 'warn' | 'neutral'
}

const props = withDefaults(
  defineProps<{
    open: boolean
    minimized?: boolean
    title: string
    subtitle?: string
    activeKey?: string
    navItems?: ModalNavItem[]
    showSearch?: boolean
    widthClass?: string
  }>(),
  {
    minimized: false,
    subtitle: '',
    activeKey: '',
    navItems: () => [],
    showSearch: true,
    widthClass: 'w-[min(94vw,960px)]'
  }
)

const emit = defineEmits<{
  'update:open': [value: boolean]
  select: [key: string]
}>()

const query = ref('')

const groupedNav = computed(() => {
  const q = query.value.trim().toLowerCase()
  const filtered = q
    ? props.navItems.filter(
        (item) => item.label.toLowerCase().includes(q) || item.group.toLowerCase().includes(q)
      )
    : props.navItems
  const map = new Map<string, ModalNavItem[]>()
  for (const item of filtered) {
    const list = map.get(item.group) ?? []
    list.push(item)
    map.set(item.group, list)
  }
  return Array.from(map.entries()).map(([group, items]) => ({ group, items }))
})
</script>

<template>
  <DialogRoot :open="open" :modal="!minimized" @update:open="(v) => emit('update:open', v)">
    <DialogPortal>
      <DialogOverlay
        v-show="!minimized"
        class="pg-frosted-backdrop pg-overlay-anim fixed inset-0 z-[720]"
      />
      <DialogContent
        v-show="!minimized"
        class="pg-modal-card pg-dialog-anim fixed left-1/2 top-1/2 z-[730] -translate-x-1/2 -translate-y-1/2 overflow-hidden bg-white focus:outline-none"
        :class="[
          widthClass,
          navItems.length > 0 ? 'grid h-[min(86vh,680px)] grid-cols-1 md:grid-cols-[224px_1fr]' : 'max-h-[86vh]'
        ]"
        @escape-key-down="emit('update:open', false)"
        @interact-outside="(e) => { if (minimized) e.preventDefault() }"
        @pointer-down-outside="(e) => { if (minimized) e.preventDefault() }"
      >
        <!-- Left Sidebar (matches translucent grey frosted settings reference) -->
        <aside
          v-if="navItems.length > 0"
          class="hidden flex-col border-r border-slate-200/80 bg-[#f5f6f8] md:flex min-h-0"
        >
          <div v-if="showSearch" class="px-3.5 pt-4 pb-2">
            <label
              class="flex h-8 items-center gap-2 rounded-full bg-[#e9ebee]/90 px-3 text-slate-500 transition-colors focus-within:bg-white focus-within:ring-1 focus-within:ring-slate-300"
            >
              <Search class="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
              <input
                v-model="query"
                type="text"
                placeholder="筛选功能"
                class="w-full min-w-0 bg-transparent text-[12px] text-slate-800 placeholder:text-slate-400 focus:outline-none"
              />
            </label>
          </div>

          <nav class="pg-scroll flex-1 overflow-y-auto px-2.5 py-2 space-y-4" aria-label="面板导航">
            <div v-for="section in groupedNav" :key="section.group">
              <div class="mb-1 px-2.5 text-[11px] font-medium text-slate-400">
                {{ section.group }}
              </div>
              <div class="space-y-0.5">
                <button
                  v-for="item in section.items"
                  :key="item.key"
                  type="button"
                  class="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left text-[13px] transition-colors"
                  :class="
                    item.key === activeKey
                      ? 'bg-[#e6e8ec] font-medium text-zinc-900'
                      : 'text-zinc-600 hover:bg-[#eceef1] hover:text-zinc-900'
                  "
                  @click="emit('select', item.key)"
                >
                  <component
                    :is="item.icon"
                    class="h-4 w-4 shrink-0"
                    :class="item.key === activeKey ? 'text-zinc-900' : 'text-zinc-500'"
                    aria-hidden="true"
                  />
                  <span class="min-w-0 flex-1 truncate">{{ item.label }}</span>
                  <span
                    v-if="item.badge !== undefined && item.badge !== null && item.badge !== '' && item.badge !== 0"
                    class="tabular shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none"
                    :class="
                      item.badgeTone === 'danger'
                        ? 'bg-red-100 text-red-700'
                        : item.badgeTone === 'warn'
                          ? 'bg-amber-100 text-amber-800'
                          : 'bg-slate-200/80 text-slate-600'
                    "
                  >
                    {{ item.badge }}
                  </span>
                </button>
              </div>
            </div>
            <p v-if="!groupedNav.length" class="px-2.5 py-4 text-center text-xs text-slate-400">
              无匹配项
            </p>
          </nav>

          <div v-if="$slots.sidebarFooter" class="border-t border-slate-200/70 p-2.5">
            <slot name="sidebarFooter" />
          </div>
        </aside>

        <!-- Right Main Content Area -->
        <div class="relative flex min-h-0 flex-col bg-white">
          <div class="flex shrink-0 items-start justify-between gap-4 px-6 pt-6 pb-3 md:px-9 md:pt-7">
            <div class="min-w-0">
              <DialogTitle class="text-[20px] font-semibold tracking-tight text-zinc-900 leading-snug">
                {{ title }}
              </DialogTitle>
              <DialogDescription v-if="subtitle" class="mt-1 text-[13px] text-zinc-500">
                {{ subtitle }}
              </DialogDescription>
              <DialogDescription v-else class="sr-only">{{ title }}</DialogDescription>
            </div>
            <DialogClose
              class="apple-press -mr-1.5 -mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700"
              aria-label="关闭窗口"
            >
              <X class="h-[18px] w-[18px]" aria-hidden="true" />
            </DialogClose>
          </div>

          <!-- Compact horizontal nav on mobile -->
          <div
            v-if="navItems.length > 0"
            class="flex shrink-0 gap-1 overflow-x-auto border-b border-slate-100 px-5 pb-2.5 md:hidden"
          >
            <button
              v-for="item in navItems"
              :key="item.key"
              type="button"
              class="shrink-0 rounded-full px-3 py-1 text-xs font-medium transition-colors"
              :class="
                item.key === activeKey
                  ? 'bg-zinc-900 text-white'
                  : 'bg-zinc-100 text-zinc-600 hover:bg-zinc-200'
              "
              @click="emit('select', item.key)"
            >
              {{ item.label }}
            </button>
          </div>

          <div class="pg-scroll min-h-0 flex-1 overflow-y-auto px-6 pb-7 pt-2 md:px-9 md:pb-8">
            <slot />
          </div>
        </div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
