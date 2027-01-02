<script setup lang="ts">
import { computed } from 'vue'

export type ButtonVariant = 'primary' | 'secondary' | 'soft' | 'ghost' | 'danger' | 'success' | 'warning'
export type ButtonSize = 'xs' | 'sm' | 'md' | 'lg'

const props = withDefaults(
  defineProps<{
    variant?: ButtonVariant
    size?: ButtonSize
    pill?: boolean
    active?: boolean
    block?: boolean
    type?: 'button' | 'submit' | 'reset'
    disabled?: boolean
  }>(),
  {
    variant: 'secondary',
    size: 'md',
    pill: true,
    active: false,
    block: false,
    type: 'button',
    disabled: false
  }
)

const classes = computed(() => {
  const radius = props.pill ? 'rounded-full' : 'rounded-lg'
  const width = props.block ? 'w-full' : ''

  const sizeMap: Record<ButtonSize, string> = {
    xs: 'h-7 px-2.5 text-[13px] gap-1',
    sm: 'h-8 px-3 text-[13px] gap-1.5',
    md: 'h-9 px-3.5 text-[14px] gap-1.5',
    lg: 'h-10 px-4 text-[14px] gap-2'
  }

  let tone = ''
  if (props.active && props.variant !== 'primary') {
    tone =
      'bg-zju-800 text-white border border-zju-800 shadow-apple-sm hover:bg-zju-hover hover:border-zju-hover'
  } else {
    const variantMap: Record<ButtonVariant, string> = {
      primary:
        'bg-zju-800 text-white border border-zju-800 shadow-apple-sm hover:bg-zju-hover hover:border-zju-hover',
      secondary:
        'bg-white text-pg-ink border border-pg-border-strong hover:border-zju-200 hover:bg-zju-50 hover:text-zju-800',
      soft:
        'bg-zju-50 text-zju-800 border border-zju-200 hover:bg-zju-100 hover:border-zju-200',
      ghost:
        'bg-transparent text-pg-ink-secondary border border-transparent hover:bg-pg-muted hover:text-pg-ink',
      danger:
        'bg-red-600 text-white border border-red-600 hover:bg-red-700 hover:border-red-700',
      success:
        'bg-zju-800 text-white border border-zju-800 hover:bg-zju-hover hover:border-zju-hover',
      warning:
        'bg-orange-50 text-orange-900 border border-orange-200 hover:bg-orange-100'
    }
    tone = variantMap[props.variant]
  }

  return [
    'apple-press inline-flex shrink-0 items-center justify-center font-semibold select-none whitespace-nowrap disabled:opacity-50',
    radius,
    sizeMap[props.size],
    tone,
    width
  ]
})
</script>

<template>
  <button :type="type" :disabled="disabled" :class="classes">
    <slot />
  </button>
</template>
