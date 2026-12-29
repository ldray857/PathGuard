import { defineStore } from 'pinia'
import { useStorage } from '@vueuse/core'
import type { BasemapId } from './pathguard'
export const usePreferencesStore = defineStore('preferences', () => {
  const playbackSpeed = useStorage<number>('pg:playback-speed', 30)
  const basemap = useStorage<BasemapId>('pg:basemap-v2', 'local_light')
  const trackArrows = useStorage<boolean>('pg:track-arrows', true)
  return { playbackSpeed, basemap, trackArrows }
})
