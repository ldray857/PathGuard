import { defineStore } from 'pinia'
import { useStorage } from '@vueuse/core'
import { ref } from 'vue'
import type { BasemapId } from './pathguard'

export const DEFAULT_LOGGED_IN_IDS = [201, 101, 301, 401, 501]

export const usePreferencesStore = defineStore('preferences', () => {
  const playbackSpeed = useStorage<number>('pg:playback-speed', 30)
  const basemap = useStorage<BasemapId>('pg:basemap', 'carto_light')
  const liquidGlass = useStorage<boolean>('pg:liquid-glass', false)
  const trackArrows = useStorage<boolean>('pg:track-arrows', true)
  const shortcutsEnabled = useStorage<boolean>('pg:shortcuts', true)
  const zenMode = useStorage<boolean>('pg:zen-mode', false)
  const inspectorFloating = useStorage<boolean>('pg:inspector-floating', false)
  const playbackCollapsed = useStorage<boolean>('pg:playback-collapsed', false)
  const sceneCollapsed = useStorage<boolean>('pg:scene-collapsed', false)
  const loggedInUserIds = useStorage<number[]>('pg:logged-in-users', [...DEFAULT_LOGGED_IN_IDS])

  // Ephemeral UI triggers
  const settingsOpen = ref(false)
  const settingsTab = ref<'display' | 'playback' | 'accounts' | 'shortcuts'>('display')
  const layoutResetSeq = ref(0)

  function openSettings(tab: 'display' | 'playback' | 'accounts' | 'shortcuts' = 'display') {
    settingsTab.value = tab
    settingsOpen.value = true
  }

  function resetLayout() {
    zenMode.value = false
    inspectorFloating.value = false
    playbackCollapsed.value = false
    sceneCollapsed.value = false
    layoutResetSeq.value += 1
  }

  function ensureLoggedIn(userId: number) {
    if (!loggedInUserIds.value.includes(userId)) {
      loggedInUserIds.value = [...loggedInUserIds.value, userId]
    }
  }

  function signOutUser(userId: number): number | null {
    const remaining = loggedInUserIds.value.filter((id) => id !== userId)
    loggedInUserIds.value = remaining
    return remaining[0] ?? null
  }

  function restoreDefaultAccounts() {
    loggedInUserIds.value = [...DEFAULT_LOGGED_IN_IDS]
  }

  return {
    playbackSpeed,
    basemap,
    liquidGlass,
    trackArrows,
    shortcutsEnabled,
    zenMode,
    inspectorFloating,
    playbackCollapsed,
    sceneCollapsed,
    loggedInUserIds,
    settingsOpen,
    settingsTab,
    layoutResetSeq,
    openSettings,
    resetLayout,
    ensureLoggedIn,
    signOutUser,
    restoreDefaultAccounts
  }
})
