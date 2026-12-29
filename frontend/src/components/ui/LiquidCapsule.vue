<script setup lang="ts">
import { LiquidGlass } from '@yisrime/liquid-glass-vue'
import { usePreferredReducedMotion } from '@vueuse/core'
import { computed } from 'vue'
import { usePreferencesStore } from '@/stores/preferences'

withDefaults(
  defineProps<{
    cornerRadius?: number
    padding?: string
    active?: boolean
  }>(),
  {
    cornerRadius: 999,
    padding: '4px 6px',
    active: true
  }
)

const prefs = usePreferencesStore()
const reducedMotion = usePreferredReducedMotion()

const useShaderGlass = computed(
  () => prefs.liquidGlass && reducedMotion.value !== 'reduce'
)
</script>

<template>
  <div
    v-if="useShaderGlass && active"
    class="pg-liquid-capsule relative inline-flex max-w-full items-center"
    :style="{ borderRadius: `${cornerRadius}px` }"
  >
    <LiquidGlass
      :corner-radius="cornerRadius"
      :padding="padding"
      :displacement-scale="24"
      :blur-amount="0.16"
      :saturation="165"
      :aberration-intensity="0.8"
      :elasticity="0"
      :over-light="true"
      mode="standard"
      class="pg-liquid-inner-host"
    >
      <slot />
    </LiquidGlass>
  </div>

  <div
    v-else
    class="apple-glass-liquid inline-flex max-w-full items-center"
    :style="{ borderRadius: `${cornerRadius}px`, padding }"
  >
    <slot />
  </div>
</template>
