<script setup lang="ts">
import { ArrowRightLeft, Lock } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import AppleButton from '@/components/ui/AppleButton.vue'

const store = usePathGuardStore()
</script>

<template>
  <div
    v-if="store.rlsMaskBanner"
    class="apple-glass-strong pointer-events-auto flex w-[min(90vw,440px)] items-center justify-between gap-3 rounded-xl px-3.5 py-2.5"
    role="status"
    aria-label="行级安全访问限制说明"
  >
    <div class="flex min-w-0 items-center gap-2.5">
      <div class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
        <Lock class="h-4 w-4" aria-hidden="true" />
      </div>
      <div class="min-w-0 text-xs">
        <div class="truncate font-semibold text-slate-900">{{ store.rlsMaskBanner.title }}</div>
        <div class="truncate text-[11px] text-slate-500">{{ store.rlsMaskBanner.detail }}</div>
      </div>
    </div>

    <div class="flex shrink-0 items-center gap-1.5">
      <AppleButton
        v-if="store.currentRole === 'worker'"
        size="xs"
        variant="primary"
        :pill="false"
        @click="
          store.inspectorOpen = true;
          store.activeTab = 'tasks'
        "
      >
        去接单
      </AppleButton>
      <AppleButton size="xs" variant="secondary" :pill="false" @click="store.switchUser(201)">
        <ArrowRightLeft class="h-3 w-3" aria-hidden="true" />
        <span>切至家属</span>
      </AppleButton>
    </div>
  </div>
</template>
