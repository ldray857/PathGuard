<script setup lang="ts">
import { Toaster } from 'vue-sonner'
import { usePathGuardStore } from '@/stores/pathguard'

const store = usePathGuardStore()
</script>

<template>
  <div class="sr-only" role="status" aria-live="polite" aria-atomic="true">
    {{ store.liveAnnouncement }}
  </div>

  <Toaster
    position="top-center"
    :offset="{ top: '58px' }"
    :visible-toasts="3"
    :expand="false"
    close-button
    rich-colors
    :toast-options="{
      class: 'pg-sonner-toast',
      duration: 3400
    }"
  />
</template>
