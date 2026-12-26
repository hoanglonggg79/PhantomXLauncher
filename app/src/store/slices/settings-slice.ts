import { api, describeError } from '@/lib/api'
import type { Settings, SettingsPatch, CleanCacheResponse } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface SettingsSlice {
  settings: Settings | null
  bgMusicMuted: boolean
  bgMusicVolume: number
  setBgMusicMuted: (muted: boolean) => void
  setBgMusicVolume: (volume: number) => void
  saveSettings: (patch: SettingsPatch) => Promise<void>
  cleanSystemCache: () => Promise<CleanCacheResponse | null>
  reloadSettings: () => Promise<void>
}

export function initialPreferences(settings: Settings) {
  return {
    settings,
    bgMusicMuted: settings.bg_music_enabled === false,
    bgMusicVolume: typeof settings.bg_music_volume === 'number' ? settings.bg_music_volume : 0.7,
  }
}

export const createSettingsSlice: AppSliceCreator<SettingsSlice> = (set, get) => ({
  settings: null,
  bgMusicMuted: false,
  bgMusicVolume: 0.7,

  reloadSettings: async () => {
    const settings = await api.readSettings()
    set({ settings })
  },

  saveSettings: async (patch) => {
    try {
      const settings = await api.writeSettings(patch)
      set({ settings, notice: { tone: 'success', message: 'Settings saved' } })
      if (patch.java_path !== undefined) {
        void get().refreshJavaStatus().catch(() => undefined)
      }
      if (patch.snapshots !== undefined) {
        void get().loadVersions(Boolean(patch.snapshots))
      }
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
    }
  },

  cleanSystemCache: async () => {
    try {
      const res = await api.cleanCache()
      get().notify({
        tone: res.failed_items ? 'error' : 'success',
        message: res.message,
      })
      return res
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return null
    }
  },

  setBgMusicMuted: (muted) => {
    set({ bgMusicMuted: muted })
    void api.writeSettings({ bg_music_enabled: !muted }).catch(error =>
      get().notify({ tone: 'error', message: describeError(error) }))
  },

  setBgMusicVolume: (volume) => {
    set({ bgMusicVolume: volume })
    void api.writeSettings({ bg_music_volume: volume }).catch(error =>
      get().notify({ tone: 'error', message: describeError(error) }))
  },
})
