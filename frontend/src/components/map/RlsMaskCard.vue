<script setup lang="ts">
import { Lock, ArrowRightLeft } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'
import AppleButton from '@/components/ui/AppleButton.vue'

const store = usePathGuardStore()
</script>

<template>
  <div
    v-if="store.rlsMaskBanner"
    class="apple-glass-strong pointer-events-auto w-[min(92vw,480px)] rounded-3xl p-4"
    role="status"
    aria-label="行级安全访问限制说明"
  >
    <div class="flex items-start gap-3">
      <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-zju-50 text-zju-800">
        <Lock class="h-5 w-5" aria-hidden="true" />
      </div>
      <div class="min-w-0 flex-1 text-xs">
        <h3 class="text-sm font-bold text-pg-ink">{{ store.rlsMaskBanner.title }}</h3>
        <p class="mt-1 leading-relaxed text-pg-ink-muted">{{ store.rlsMaskBanner.detail }}</p>
        <div class="mt-2.5 flex flex-wrap items-center gap-2">
          <AppleButton
            v-if="store.currentRole === 'worker'"
            size="xs"
            variant="primary"
            @click="
              store.inspectorOpen = true;
              store.activeTab = 'tasks'
            "
          >
            前往协助派单接单
          </AppleButton>
          <AppleButton
            size="xs"
            variant="soft"
            @click="store.switchUser(201)"
          >
            <ArrowRightLeft class="h-3 w-3" aria-hidden="true" />
            <span>切换家属视角 (201)</span>
          </AppleButton>
        </div>
      </div>
    </div>
  </div>
</template>
