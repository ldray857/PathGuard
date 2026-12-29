<script setup lang="ts">
import { onMounted, onUnmounted, ref, defineAsyncComponent } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import SceneBar from './components/SceneBar.vue'
import TopBar from './components/TopBar.vue'
import MapCanvas from './components/MapCanvas.vue'
import OperationsPanel from './components/OperationsPanel.vue'
import ToastHost from './components/ToastHost.vue'
import AppleButton from './components/ui/AppleButton.vue'
import { usePathGuardStore } from './stores/pathguard'

const RoadWalks = defineAsyncComponent(() => import('./components/RoadWalks.vue'))
const walks = ref(false)
const store = usePathGuardStore()

onMounted(() => {
  void store.bootstrap()
})

onUnmounted(() => {
  store.cleanup()
})
</script>

<template>
  <div class="flex h-screen w-screen flex-col overflow-hidden bg-pg-canvas text-pg-ink">
    <RoadWalks v-if="walks" @close="walks = false" />
    <template v-else>
    <TopBar @walks="walks = true" />
    <SceneBar />
    <ToastHost />

    <!-- Backend Unreachable Banner (non-blocking) -->
    <div
      v-if="store.backendError"
      class="flex shrink-0 items-center justify-between gap-3 border-b border-amber-200 bg-amber-50/95 px-5 py-2 text-xs text-amber-950"
      role="alert"
    >
      <span>后端接口暂不可用：{{ store.backendError }}（请确认 FastAPI 服务运行于 http://127.0.0.1:8000）</span>
      <AppleButton size="xs" variant="secondary" @click="store.bootstrap()">
        <RefreshCw class="h-3 w-3" aria-hidden="true" />
        <span>重试连接</span>
      </AppleButton>
    </div>

    <!-- Full-Bleed Map Workbench + Floating Collapsible Right Inspector Sheet -->
    <main class="relative flex min-h-0 flex-1 overflow-hidden">
      <div class="relative min-w-0 flex-1">
        <MapCanvas />
      </div>

      <!-- Desktop Floating Side Inspector (smoothly collapsible!) -->
      <Transition
        enter-active-class="transition duration-250 ease-apple"
        enter-from-class="opacity-0 translate-x-6"
        enter-to-class="opacity-100 translate-x-0"
        leave-active-class="transition duration-200 ease-in"
        leave-from-class="opacity-100 translate-x-0"
        leave-to-class="opacity-0 translate-x-6"
      >
        <div
          v-if="store.inspectorOpen"
          class="hidden h-full shrink-0 bg-pg-canvas p-3 pl-0 lg:block"
        >
          <OperationsPanel :key="store.selectedElderId" />
        </div>
      </Transition>

      <!-- Mobile/Tablet Floating Bottom Sheet -->
      <Transition
        enter-active-class="transition duration-250 ease-apple"
        enter-from-class="translate-y-full opacity-80"
        enter-to-class="translate-y-0 opacity-100"
        leave-active-class="transition duration-200 ease-in"
        leave-from-class="translate-y-0 opacity-100"
        leave-to-class="translate-y-full opacity-80"
      >
        <div
          v-if="store.inspectorOpen"
          class="absolute inset-x-3 bottom-3 z-[450] h-[68%] lg:hidden"
        >
          <OperationsPanel :key="store.selectedElderId" />
        </div>
      </Transition>
    </main>
    </template>
  </div>
</template>
