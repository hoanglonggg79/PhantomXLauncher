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

export const createModsSlice: AppSliceCreator<ModsSlice> = (set, get) => ({
  modManagerOpen: false,
  modManagerInstance: null,
  mods: [],
  modsLoading: false,

  openModManager: (instanceName) => {
    set({ modManagerOpen: true, modManagerInstance: instanceName, mods: [] })
    void get().loadMods(instanceName)
  },

  closeModManager: () =>
    set({ modManagerOpen: false, modManagerInstance: null, mods: [] }),

  loadMods: async (instanceName) => {
    set({ modsLoading: true })
    try {
      const mods = await api.listMods(instanceName)
      set({ mods })
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
    } finally {
      set({ modsLoading: false })
    }
  },

  toggleMod: async (instanceName, filename, enabled) => {
    try {
      await api.toggleMod(instanceName, { filename, enabled })
      await get().loadMods(instanceName)
      void get().refreshInstances()
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },

  deleteMod: async (instanceName, filename) => {
    try {
      await api.deleteMod(instanceName, filename)
      await get().loadMods(instanceName)
      void get().refreshInstances()
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },

  uploadMod: async (instanceName, file) => {
    try {
      await api.uploadMod(instanceName, file)
      await get().loadMods(instanceName)
      void get().refreshInstances()
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },

  openModsFolder: async (instanceName) => {
    try {
      await api.openModsFolder(instanceName)
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },
})
