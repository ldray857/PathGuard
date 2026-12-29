<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { useDraggable, useMagicKeys, whenever } from '@vueuse/core'
import { RefreshCw } from 'lucide-vue-next'
import TopBar from './components/TopBar.vue'
import MapCanvas from './components/MapCanvas.vue'
import OperationsPanel from './components/OperationsPanel.vue'
import ToastHost from './components/ToastHost.vue'
import AccountDock from './components/AccountDock.vue'
import SettingsDialog from './components/SettingsDialog.vue'
import AppleButton from './components/ui/AppleButton.vue'
import { usePathGuardStore } from './stores/pathguard'
import { usePreferencesStore } from './stores/preferences'

const RoadWalks = defineAsyncComponent(() => import('./components/RoadWalks.vue'))
const walks = ref(false)
const store = usePathGuardStore()
const prefs = usePreferencesStore()

// Floating inspector drag support
const floatingPanelRef = ref<HTMLElement | null>(null)
const dragCoords = useDraggable(floatingPanelRef, {
  initialValue: { x: Math.max(16, window.innerWidth - 424), y: 60 },
  handle: () => floatingPanelRef.value?.querySelector('[data-panel-drag]') as HTMLElement | null
})

watch(
  () => prefs.layoutResetSeq,
  () => {
    dragCoords.x.value = Math.max(16, window.innerWidth - 424)
    dragCoords.y.value = 60
  }
)

const floatingStyle = computed(() => {
  if (!prefs.inspectorFloating) return undefined
  const clampedX = Math.max(12, Math.min(window.innerWidth - 360, dragCoords.x.value))
  const clampedY = Math.max(54, Math.min(window.innerHeight - 200, dragCoords.y.value))
  return {
    left: `${clampedX}px`,
    top: `${clampedY}px`
  }
})

// CSS custom property lets map overlays slide cleanly without resizing the Leaflet canvas
const drawerDockedOpen = computed(() => store.inspectorOpen && !prefs.inspectorFloating)

// Keyboard shortcuts via @vueuse/core useMagicKeys
function isTypingElement(el: Element | null): boolean {
  if (!el) return false
  const tag = el.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (el as HTMLElement).isContentEditable
}

const keys = useMagicKeys()

whenever(keys.space, () => {
  if (!prefs.shortcutsEnabled || walks.value || prefs.settingsOpen) return
  if (isTypingElement(document.activeElement)) return
  if (!store.simState?.playback_enabled) return
  const playing = store.simState.status === 'running' || store.simState.status === 'playing'
  if (playing) {
    void store.controlSim('pause')
  } else if (store.simState.status === 'paused') {
    void store.controlSim('resume', { speed: prefs.playbackSpeed })
  } else {
    void store.controlSim('start', { speed: prefs.playbackSpeed })
  }
})

whenever(keys.arrowRight, () => {
  if (!prefs.shortcutsEnabled || walks.value || prefs.settingsOpen) return
  if (isTypingElement(document.activeElement)) return
  if (!store.simState?.playback_enabled) return
  void store.controlSim('step')
})

whenever(keys.arrowLeft, () => {
  if (!prefs.shortcutsEnabled || walks.value || prefs.settingsOpen) return
  if (isTypingElement(document.activeElement)) return
  if (!store.simState?.playback_enabled) return
  const prev = Math.max(0, (store.simState.current_index ?? 0) - 1)
  void store.controlSim('seek', { index: prev })
})

whenever(keys['ctrl+,'], () => {
  if (!prefs.shortcutsEnabled || walks.value) return
  prefs.openSettings('display')
})

whenever(keys['ctrl+i'], () => {
  if (!prefs.shortcutsEnabled || walks.value) return
  if (isTypingElement(document.activeElement)) return
  store.inspectorOpen = !store.inspectorOpen
})

onMounted(() => {
  void store.bootstrap()
})

onUnmounted(() => {
  store.cleanup()
})
</script>

<template>
  <div
    class="flex h-dvh w-full flex-col overflow-hidden bg-pg-canvas text-pg-ink"
    :class="{ 'pg-drawer-open': drawerDockedOpen }"
  >
    <RoadWalks v-if="walks" @close="walks = false" />
    <template v-else>
      <TopBar />
      <ToastHost />
      <SettingsDialog />

      <!-- Backend Unreachable Banner -->
      <div
        v-if="store.backendError"
        class="flex shrink-0 items-center justify-between gap-3 border-b border-amber-200 bg-amber-50 px-4 py-1.5 text-xs text-amber-950"
        role="alert"
      >
        <span>服务连接异常：{{ store.backendError }}</span>
        <AppleButton size="xs" variant="secondary" @click="store.bootstrap()">
          <RefreshCw class="h-3 w-3" aria-hidden="true" />
          <span>重新连接</span>
        </AppleButton>
      </div>

      <!-- Full-Bleed Stable Map + Overlay Inspector Drawer (zero map resize jitter) -->
      <main class="relative min-h-0 flex-1 overflow-hidden">
        <div class="absolute inset-0">
          <MapCanvas />
          <AccountDock @walks="walks = true" />
        </div>

        <Transition
          enter-active-class="transition-[transform,opacity] duration-200 ease-apple"
          enter-from-class="opacity-0 translate-y-4 lg:translate-y-0 lg:translate-x-5"
          enter-to-class="opacity-100 translate-y-0 lg:translate-x-0"
          leave-active-class="transition-[transform,opacity] duration-150 ease-in"
          leave-from-class="opacity-100 translate-y-0 lg:translate-x-0"
          leave-to-class="opacity-0 translate-y-4 lg:translate-y-0 lg:translate-x-5"
        >
          <div
            v-if="store.inspectorOpen"
            ref="floatingPanelRef"
            :style="floatingStyle"
            :class="
              prefs.inspectorFloating
                ? 'fixed z-[465] h-[min(78dvh,680px)] w-[min(92vw,400px)]'
                : 'absolute inset-x-3 bottom-3 z-[450] h-[64%] lg:inset-x-auto lg:bottom-3 lg:right-3 lg:top-3 lg:h-auto lg:w-[392px] xl:w-[404px]'
            "
          >
            <OperationsPanel :key="store.selectedElderId" />
          </div>
        </Transition>
      </main>
    </template>
  </div>
</template>
