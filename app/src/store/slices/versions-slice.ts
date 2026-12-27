import { api, describeError } from '@/lib/api'
import type { LoaderName, MinecraftVersion } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface VersionsSlice {
  versions: MinecraftVersion[]
  latestRelease: string
  versionsLoading: boolean
  loadVersions: (includeSnapshots?: boolean) => Promise<void>
  loadLoaderVersions: (loader: LoaderName, mcVersion: string) => Promise<string[]>
}

export const createVersionsSlice: AppSliceCreator<VersionsSlice> = (set, get) => {
  let requestId = 0
  return {
    versions: [],
    latestRelease: '',
    versionsLoading: false,

    loadVersions: async (includeSnapshots?: boolean) => {
      const withSnapshots = includeSnapshots ?? Boolean(get().settings?.snapshots)
      const request = ++requestId
      set((state) => ({
        versionsLoading: true,
        versions: withSnapshots ? state.versions : state.versions.filter((v) => v.type === 'release'),
      }))
      try {
        const data = await api.listVersions(withSnapshots)
        if (request === requestId) set({ versions: data.versions, latestRelease: data.latest_release })
      } catch (error) {
        if (request === requestId) get().notify({ tone: 'error', message: describeError(error) })
      } finally {
        if (request === requestId) set({ versionsLoading: false })
      }
    },

    loadLoaderVersions: async (loader, mcVersion) => {
      try {
        const data = await api.listLoaderVersions(loader, mcVersion)
        return data.supported ? data.versions : []
      } catch {
        return []
      }
    },
  }
}
