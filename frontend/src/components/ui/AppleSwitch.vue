<script setup lang="ts">
import { SwitchRoot, SwitchThumb } from 'reka-ui'

withDefaults(
  defineProps<{
    modelValue: boolean
    label?: string
    disabled?: boolean
    size?: 'sm' | 'md'
  }>(),
  {
    label: '切换',
    disabled: false,
    size: 'md'
  }
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()
</script>

<template>
  <SwitchRoot
    :model-value="modelValue"
    :disabled="disabled"
    :aria-label="label"
    class="relative inline-flex shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors duration-200 ease-apple disabled:cursor-not-allowed disabled:opacity-50"
    :class="[
      size === 'sm' ? 'h-5 w-9' : 'h-6 w-11',
      modelValue ? 'bg-zju-800 hover:bg-zju-hover' : 'bg-[#8FA0B5] hover:bg-[#7A8CA3]'
    ]"
    @update:model-value="(v) => emit('update:modelValue', Boolean(v))"
  >
    <SwitchThumb
      class="pointer-events-none block rounded-full bg-white shadow-sm ring-1 ring-black/10 transition-transform duration-200 ease-apple"
      :class="[
        size === 'sm' ? 'h-4 w-4' : 'h-5 w-5',
        modelValue
          ? size === 'sm'
            ? 'translate-x-4'
            : 'translate-x-5'
          : 'translate-x-0'
      ]"
    />
  </SwitchRoot>
</template>
