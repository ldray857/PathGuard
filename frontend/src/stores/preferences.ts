import { defineStore } from 'pinia'
import { useStorage, type StorageLike } from '@vueuse/core'
import type { BasemapId } from './pathguard'

const VALID_BASEMAPS: readonly BasemapId[] = ['local_light', 'osm', 'osm_hot', 'esri_imagery']
const memoryFallback = new Map<string, string>()

const safeStorage: StorageLike = {
  getItem(key: string): string | null {
    try {
      return window.localStorage.getItem(key)
    } catch {
      return memoryFallback.get(key) ?? null
    }
  },
  setItem(key: string, value: string): void {
    try {
      window.localStorage.setItem(key, value)
    } catch {
      memoryFallback.set(key, value)
    }
  },
  removeItem(key: string): void {
    try {
      window.localStorage.removeItem(key)
    } catch {
      memoryFallback.delete(key)
    }
  }
}

export const usePreferencesStore = defineStore('preferences', () => {
  const playbackSpeed = useStorage<number>('pg:playback-speed', 30, safeStorage, {
    serializer: {
      read: (raw: string): number => {
        try {
          const parsed = Number(JSON.parse(raw))
          return Number.isFinite(parsed) && parsed >= 0.5 && parsed <= 120 ? parsed : 30
        } catch {
          const fallback = Number(raw)
          return Number.isFinite(fallback) && fallback >= 0.5 && fallback <= 120 ? fallback : 30
        }
      },
      write: (value: number): string => {
        const safe = Number.isFinite(value) ? Math.min(120, Math.max(0.5, value)) : 30
        return JSON.stringify(safe)
      }
    }
  })

  const basemap = useStorage<BasemapId>('pg:basemap-v3', 'local_light', safeStorage, {
    serializer: {
      read: (raw: string): BasemapId => {
        try {
          const parsed = JSON.parse(raw)
          if (typeof parsed === 'string' && VALID_BASEMAPS.includes(parsed as BasemapId)) {
            return parsed as BasemapId
          }
        } catch {
          if (VALID_BASEMAPS.includes(raw as BasemapId)) return raw as BasemapId
        }
        return 'local_light'
      },
      write: (value: BasemapId): string =>
        JSON.stringify(VALID_BASEMAPS.includes(value) ? value : 'local_light')
    }
  })

  const trackArrows = useStorage<boolean>('pg:track-arrows', true, safeStorage, {
    serializer: {
      read: (raw: string): boolean => {
        try {
          const parsed = JSON.parse(raw)
          if (typeof parsed === 'boolean') return parsed
        } catch {
          if (raw === 'true') return true
          if (raw === 'false') return false
        }
        return true
      },
      write: (value: boolean): string => JSON.stringify(Boolean(value))
    }
  })

  return { playbackSpeed, basemap, trackArrows }
})
