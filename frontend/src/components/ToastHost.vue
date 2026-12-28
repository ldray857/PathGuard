<script setup lang="ts">
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from 'lucide-vue-next'
import { usePathGuardStore } from '@/stores/pathguard'

const store = usePathGuardStore()
</script>

<template>
  <!-- Single atomic ARIA live region for screen reader announcements -->
  <div class="sr-only" role="status" aria-live="polite" aria-atomic="true">
    {{ store.liveAnnouncement }}
  </div>

  <!-- Apple Dynamic Pill Toast Stack -->
  <div
    class="pointer-events-none fixed left-1/2 top-[72px] z-50 flex w-full max-w-md -translate-x-1/2 flex-col items-center gap-2 px-4"
    aria-label="系统提示"
  >
    <TransitionGroup
      enter-active-class="transition duration-200 ease-apple"
      enter-from-class="opacity-0 -translate-y-2 scale-95"
      enter-to-class="opacity-100 translate-y-0 scale-100"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="opacity-100 translate-y-0 scale-100"
      leave-to-class="opacity-0 -translate-y-2 scale-95"
    >
      <div
        v-for="t in store.toasts"
        :key="t.id"
        class="apple-glass-strong pointer-events-auto flex items-center gap-2.5 rounded-full px-4 py-2.5 text-xs font-semibold"
        :class="
          t.kind === 'success'
            ? 'border-emerald-200 text-emerald-900'
            : t.kind === 'warning'
              ? 'border-amber-200 text-amber-950'
              : t.kind === 'error'
                ? 'border-red-200 text-red-900'
                : 'border-zju-200 text-zju-950'
        "
      >
        <CheckCircle2 v-if="t.kind === 'success'" class="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
        <AlertTriangle v-else-if="t.kind === 'warning'" class="h-4 w-4 shrink-0 text-amber-500" aria-hidden="true" />
        <AlertCircle v-else-if="t.kind === 'error'" class="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
        <Info v-else class="h-4 w-4 shrink-0 text-zju-800" aria-hidden="true" />
        <span class="leading-snug">{{ t.text }}</span>
        <button
          type="button"
          class="apple-press ml-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-current opacity-60 hover:bg-black/5 hover:opacity-100"
          aria-label="关闭提示"
          @click="store.dismissToast(t.id)"
        >
          <X class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>
