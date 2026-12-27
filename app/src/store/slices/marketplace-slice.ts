import { api, describeError } from '@/lib/api'
import type {
  MarketplaceModItem,
  MarketplaceProjectDetail,
  MarketplaceSource,
  MarketplaceVersion,
} from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface MarketplaceSlice {
  marketplaceType: 'mod' | 'shader'
  marketplaceSource: MarketplaceSource
  marketplaceSearchQuery: string
  marketplaceMcVersion: string
  marketplaceLoader: string
  marketplaceCategory: string
  marketplaceSort: string
  marketplaceHits: MarketplaceModItem[]
  marketplaceTotal: number
  marketplaceLoading: boolean
  marketplaceSelectedProject: MarketplaceProjectDetail | null
  marketplaceProjectLoading: boolean
  marketplaceVersions: MarketplaceVersion[]
  marketplaceVersionsLoading: boolean
  marketplaceDetailOpen: boolean
  marketplaceInstanceName: string
  setMarketplaceSource: (source: MarketplaceSource) => void
  setMarketplaceFilters: (
    filters: Partial<{
      query: string
      projectType: 'mod' | 'shader'
      mcVersion: string
      loader: string
      category: string
      sort: string
    }>
  ) => void
  searchMarketplace: () => Promise<void>
  openMarketplaceDetail: (source: MarketplaceSource, projectId: string) => Promise<void>
  closeMarketplaceDetail: () => void
  setMarketplaceInstance: (instanceName: string) => void
  loadMarketplaceVersions: (
    source: MarketplaceSource,
    projectId: string,
    mcVersion?: string,
    loader?: string,
    instanceName?: string
  ) => Promise<void>
  installMarketplaceMod: (payload: {
    instanceName: string
    source: MarketplaceSource
    projectId: string
    projectTitle: string
    fileId: string
    downloadUrl: string
    filename: string
    versionLoaders?: string[]
    versionGameVersions?: string[]
  }) => Promise<boolean>
}

export const createMarketplaceSlice: AppSliceCreator<MarketplaceSlice> = (set, get) => {
  let searchRequest = 0
  let versionsRequest = 0
  let detail: { source: MarketplaceSource; projectId: string } | null = null

  const selectInstance = async (instanceName: string) => {
    ++versionsRequest
    set({
      marketplaceInstanceName: instanceName,
      marketplaceVersions: [],
      marketplaceVersionsLoading: false,
    })
    const instance = get().instances.find((i) => i.name === instanceName)
    if (!detail || !instance || instance.loader === 'vanilla') return
    await get().loadMarketplaceVersions(
      detail.source,
      detail.projectId,
      instance.version_id,
      instance.loader,
      instanceName
    )
  }

  return {
    marketplaceSource: 'modrinth',
    marketplaceType: 'mod',
    marketplaceSearchQuery: '',
    marketplaceMcVersion: '',
    marketplaceLoader: '',
    marketplaceCategory: '',
    marketplaceSort: 'downloads',
    marketplaceHits: [],
    marketplaceTotal: 0,
    marketplaceLoading: false,
    marketplaceSelectedProject: null,
    marketplaceProjectLoading: false,
    marketplaceVersions: [],
    marketplaceVersionsLoading: false,
    marketplaceDetailOpen: false,
    marketplaceInstanceName: '',

    setMarketplaceSource: (source) => {
      set({ marketplaceSource: source, marketplaceHits: [], marketplaceTotal: 0 })
      void get().searchMarketplace()
    },

    setMarketplaceFilters: (filters) => {
      set((state) => ({
        marketplaceType: filters.projectType ?? state.marketplaceType,
        marketplaceSearchQuery:
          filters.query !== undefined ? filters.query : state.marketplaceSearchQuery,
        marketplaceMcVersion:
          filters.mcVersion !== undefined ? filters.mcVersion : state.marketplaceMcVersion,
        marketplaceLoader: filters.loader !== undefined ? filters.loader : state.marketplaceLoader,
        marketplaceCategory:
          filters.category !== undefined ? filters.category : state.marketplaceCategory,
        marketplaceSort: filters.sort !== undefined ? filters.sort : state.marketplaceSort,
      }))
    },

    searchMarketplace: async () => {
      const request = ++searchRequest
      const state = get()
      set({ marketplaceLoading: true, marketplaceHits: [], marketplaceTotal: 0 })
      try {
        const res = await api.marketplaceSearch({
          q: state.marketplaceSearchQuery,
          source: state.marketplaceSource,
          mc_version: state.marketplaceMcVersion,
          project_type: state.marketplaceType,
          loader: state.marketplaceType === 'mod' ? state.marketplaceLoader : '',
          category: state.marketplaceCategory,
          sort: state.marketplaceSort,
          page: 1,
          page_size: 24,
        })
        if (request !== searchRequest) return
        if (res.error) get().notify({ tone: 'error', message: res.error })
        set({
          marketplaceHits: res.hits,
          marketplaceTotal: res.total,
        })
      } catch (error) {
        if (request === searchRequest)
          get().notify({ tone: 'error', message: describeError(error) })
      } finally {
        if (request === searchRequest) set({ marketplaceLoading: false })
      }
    },

    openMarketplaceDetail: async (source, projectId) => {
      const state = get()
      const request = { source, projectId }
      detail = request
      const instance =
        state.instances.find((i) => i.name === state.marketplaceInstanceName) ?? state.instances[0]

      set({
        marketplaceDetailOpen: true,
        marketplaceSelectedProject: null,
        marketplaceProjectLoading: true,
      })
      const versions = selectInstance(instance?.name ?? '')
      try {
        const project = await api.marketplaceProject(source, projectId)
        if (detail === request) set({ marketplaceSelectedProject: project })
      } catch (error) {
        if (detail === request) get().notify({ tone: 'error', message: describeError(error) })
      } finally {
        if (detail === request) set({ marketplaceProjectLoading: false })
      }
      await versions
    },

    closeMarketplaceDetail: () => {
      detail = null
      ++versionsRequest
      set({
        marketplaceDetailOpen: false,
        marketplaceProjectLoading: false,
        marketplaceVersionsLoading: false,
        marketplaceSelectedProject: null,
        marketplaceVersions: [],
      })
    },

    setMarketplaceInstance: (instanceName) => void selectInstance(instanceName),

    loadMarketplaceVersions: async (
      source,
      projectId,
      mcVersion = '',
      loader = '',
      instanceName = ''
    ) => {
      const request = ++versionsRequest
      set({ marketplaceVersions: [], marketplaceVersionsLoading: true })
      try {
        const versions = await api.marketplaceVersions(source, projectId, {
          mc_version: mcVersion,
          loader,
          instance_name: instanceName || undefined,
        })
        if (request === versionsRequest) set({ marketplaceVersions: versions })
      } catch (error) {
        if (request === versionsRequest)
          get().notify({ tone: 'error', message: describeError(error) })
      } finally {
        if (request === versionsRequest) set({ marketplaceVersionsLoading: false })
      }
    },

    installMarketplaceMod: async (payload) => {
      const instance = get().instances.find((i) => i.name === payload.instanceName)
      if (instance?.running) {
        get().notify({
          tone: 'error',
          message: `Instance '${payload.instanceName}' đang chạy game. Vui lòng tắt Minecraft trước khi cài đặt mod!`,
        })
        return false
      }

      try {
        const handle = await api.marketplaceInstall({
          instance_name: payload.instanceName,
          source: payload.source,
          project_id: payload.projectId,
          project_title: payload.projectTitle,
          file_id: payload.fileId,
          download_url: payload.downloadUrl,
          filename: payload.filename,
          version_loaders: payload.versionLoaders,
          version_game_versions: payload.versionGameVersions,
        })
        get().trackTask(
          handle.task_id,
          'mod_install',
          payload.instanceName,
          `Đang cài ${payload.projectTitle || payload.filename}…`
        )
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },
  }
}
