import { api, describeError } from '@/lib/api'
import type { Mod } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface ModsSlice {
  modManagerOpen: boolean
  modManagerInstance: string | null
  mods: Mod[]
  modsLoading: boolean
  openModManager: (instanceName: string) => void
  closeModManager: () => void
  loadMods: (instanceName: string) => Promise<void>
  toggleMod: (instanceName: string, filename: string, enabled: boolean) => Promise<boolean>
  deleteMod: (instanceName: string, filename: string) => Promise<boolean>
  uploadMod: (instanceName: string, file: File) => Promise<boolean>
  openModsFolder: (instanceName: string) => Promise<boolean>
}

export const createModsSlice: AppSliceCreator<ModsSlice> = (set, get) => {
  let requestId = 0
  const mutate = async (name: string, operation: () => Promise<unknown>) => {
    try {
      await operation()
      if (get().modManagerInstance === name) await get().loadMods(name)
      void get().refreshInstances()
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  }
  return {
    modManagerOpen: false,
    modManagerInstance: null,
    mods: [],
    modsLoading: false,

    openModManager: (instanceName) => {
      set({ modManagerOpen: true, modManagerInstance: instanceName, mods: [] })
      void get().loadMods(instanceName)
    },

    closeModManager: () => {
      ++requestId
      set({ modManagerOpen: false, modManagerInstance: null, mods: [], modsLoading: false })
    },

    loadMods: async (instanceName) => {
      if (get().modManagerInstance !== instanceName) return
      const request = ++requestId
      set({ modsLoading: true })
      try {
        const mods = await api.listMods(instanceName)
        if (request === requestId) set({ mods })
      } catch (error) {
        if (request === requestId) get().notify({ tone: 'error', message: describeError(error) })
      } finally {
        if (request === requestId) set({ modsLoading: false })
      }
    },

    toggleMod: (name, filename, enabled) => mutate(name, () => api.toggleMod(name, { filename, enabled })),
    deleteMod: (name, filename) => mutate(name, () => api.deleteMod(name, filename)),
    uploadMod: (name, file) => mutate(name, () => api.uploadMod(name, file)),

    openModsFolder: async (instanceName) => {
      try {
        await api.openModsFolder(instanceName)
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },
  }
}
