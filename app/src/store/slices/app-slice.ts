import { api, describeError, initApiClient } from '@/lib/api'
import { getSidecarInfo } from '@/lib/sidecar'
import { useElybyAuthStore } from '@/store/elyby-auth-store'
import { useSupporterStore } from '@/store/supporter-store'
import type { AppInfo, SidecarInfo, UpdateCheckResponse } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'
import { initialPreferences } from './settings-slice'

export type ConnectionState = 'connecting' | 'ready' | 'error'

export interface AppSlice {
  connection: ConnectionState
  connectionError: string
  sidecar: SidecarInfo | null
  info: AppInfo | null
  updateAvailable: UpdateCheckResponse | null
  updateDismissed: boolean
  startupStep: string
  startupProgress: number
  connect: (retry?: boolean) => Promise<void>
  checkForUpdate: (silent?: boolean) => Promise<void>
  dismissUpdate: () => void
  updateDiscordStatus: (
    status: 'idle' | 'marketplace' | 'in_game',
    instanceName?: string,
    loader?: string,
    mcVersion?: string
  ) => Promise<void>
}

export const createAppSlice: AppSliceCreator<AppSlice> = (set, get) => ({
  connection: 'connecting',
  connectionError: '',
  sidecar: null,
  info: null,
  updateAvailable: null,
  updateDismissed: false,

  startupStep: 'Khởi tạo PhantomX Core & Sidecar Handshake...',
  startupProgress: 10,

  connect: async (retry = false) => {
    set({
      connection: 'connecting',
      connectionError: '',
      startupStep: 'Khởi tạo PhantomX Core & Sidecar Handshake...',
      startupProgress: 20,
    })
    try {
      const info = await getSidecarInfo(retry)
      initApiClient(info)
      await api.health()

      set({
        sidecar: info,
        startupStep: 'Nạp cấu hình và các Instances...',
        startupProgress: 50,
      })

      const [instances, settings] = await Promise.all([
        api.listInstances(),
        api.readSettings(),
      ])

      set({
        instances,
        ...initialPreferences(settings),
        startupStep: 'Khôi phục tài khoản Ely.by & huy hiệu Supporter...',
        startupProgress: 75,
      })

      void api
        .appInfo()
        .then((appInfo) => set({ info: appInfo }))
        .catch(() => undefined)
      void get().refreshJavaStatus().catch(() => undefined)

      void useElybyAuthStore.getState().loadProfile()

      void useSupporterStore.getState().loadStatus()

      set({
        startupStep: 'Chuẩn bị nhạc nền PhantomX Theme...',
        startupProgress: 90,
      })
      void api.prepareThemeAudio().catch(() => undefined)

      void get().checkForUpdate(true)

      void get().updateDiscordStatus('idle')

      set({
        startupStep: 'Sẵn sàng!',
        startupProgress: 100,
      })

      await new Promise((r) => setTimeout(r, 120))
      set({ connection: 'ready' })
    } catch (error) {
      set({ connection: 'error', connectionError: describeError(error) })
    }
  },

  checkForUpdate: async (silent = false) => {
    try {
      const res = await api.checkUpdate()
      if (res.has_update) {
        set({ updateAvailable: res })
      } else if (!silent) {
        get().notify({
          tone: 'info',
          message: `Bạn đang dùng phiên bản mới nhất (v${res.current_version}).`,
        })
      }
    } catch (error) {
      if (!silent) {
        get().notify({ tone: 'error', message: describeError(error) })
      }
    }
  },

  dismissUpdate: () => set({ updateDismissed: true, updateAvailable: null }),

  updateDiscordStatus: async (status, instanceName, loader, mcVersion) => {
    const isSupporter = useSupporterStore.getState().status?.active === true
    void api.updateDiscordRpc({
      status,
      instance_name: instanceName,
      loader,
      mc_version: mcVersion,
      is_supporter: isSupporter,
    }).catch(() => undefined)
  },
})
