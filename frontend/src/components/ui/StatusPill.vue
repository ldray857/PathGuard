<script setup lang="ts">
import { computed } from 'vue'

export type PillTone = 'neutral' | 'zju' | 'safe' | 'warning' | 'orange' | 'danger'

const props = withDefaults(
  defineProps<{
    tone?: PillTone
    dot?: boolean
    dotPulse?: boolean
  }>(),
  {
    tone: 'neutral',
    dot: false,
    dotPulse: false
  }
)

const toneClasses = computed(() => {
  const map: Record<PillTone, { wrap: string; dot: string }> = {
    neutral: {
      wrap: 'bg-pg-muted/90 text-pg-ink border-pg-border/80',
      dot: 'bg-slate-400'
    },
    zju: {
      wrap: 'bg-zju-50 text-zju-800 border-zju-200/80',
      dot: 'bg-zju-600'
    },
    safe: {
      wrap: 'bg-emerald-50 text-emerald-800 border-emerald-200/80',
      dot: 'bg-emerald-500'
    },
    warning: {
      wrap: 'bg-amber-50 text-amber-800 border-amber-200/80',
      dot: 'bg-amber-500'
    },
    orange: {
      wrap: 'bg-orange-50 text-orange-800 border-orange-200/80',
      dot: 'bg-orange-500'
    },
    danger: {
      wrap: 'bg-red-50 text-red-700 border-red-200/90',
      dot: 'bg-red-500'
    }
  }
  return map[props.tone]
})
</script>

<template>
  <span
    class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold leading-none"
    :class="toneClasses.wrap"
  >
    <span
      v-if="dot"
      class="h-1.5 w-1.5 shrink-0 rounded-full"
      :class="[toneClasses.dot, dotPulse ? 'animate-pulse' : '']"
      aria-hidden="true"
    />
    <slot />
  </span>
</template>
