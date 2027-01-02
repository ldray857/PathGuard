<script setup lang="ts" generic="T extends string | number">
export interface SegmentOption<V extends string | number = string | number> {
  value: V
  label: string
  badge?: number | string
  dotClass?: string
}

const props = withDefaults(
  defineProps<{
    modelValue: T
    options: SegmentOption<T>[]
    size?: 'sm' | 'md'
    ariaLabel?: string
    fullWidth?: boolean
  }>(),
  {
    size: 'md',
    ariaLabel: '分段选择',
    fullWidth: false
  }
)

const emit = defineEmits<{
  'update:modelValue': [value: T]
}>()

function select(val: T) {
  if (val !== props.modelValue) {
    emit('update:modelValue', val)
  }
}
</script>

<template>
  <div
    role="group"
    :aria-label="ariaLabel"
    class="inline-flex items-center rounded-lg border border-pg-border bg-pg-muted p-0.5"
    :class="fullWidth ? 'w-full' : ''"
  >
    <button
      v-for="opt in options"
      :key="String(opt.value)"
      type="button"
      :aria-pressed="modelValue === opt.value"
      class="apple-press relative inline-flex items-center justify-center gap-1.5 rounded-md font-semibold transition-all"
      :class="[
        fullWidth ? 'flex-1 min-w-0' : '',
        size === 'sm' ? 'h-7 px-2.5 text-[13px]' : 'h-8 px-3 text-[14px]',
        modelValue === opt.value
          ? 'bg-white text-zju-800 shadow-apple-sm ring-1 ring-zju-200'
          : 'text-pg-ink-secondary hover:text-pg-ink'
      ]"
      @click="select(opt.value)"
    >
      <span class="truncate">{{ opt.label }}</span>
      <span
        v-if="opt.dotClass"
        class="h-2 w-2 shrink-0 rounded-full"
        :class="opt.dotClass"
        aria-hidden="true"
      />
      <span
        v-if="opt.badge !== undefined && opt.badge !== null && opt.badge !== 0"
        class="tabular inline-flex h-4 min-w-[18px] items-center justify-center rounded-full bg-zju-800 px-1 text-[13px] font-bold text-white leading-none"
      >
        {{ opt.badge }}
      </span>
    </button>
  </div>
</template>
