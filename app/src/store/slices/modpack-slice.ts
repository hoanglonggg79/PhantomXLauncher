import { api, describeError } from '@/lib/api'
import type { ModpackUploadResponse, ModpackInstallPayload } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface ModpackSlice {
  modpackInstallOpen: boolean
  modpackUploadedFile: ModpackUploadResponse | null
  modpackUploading: boolean
  setModpackInstallOpen: (open: boolean) => void
  setModpackUploadedFile: (data: ModpackUploadResponse | null) => void
  uploadModpack: (file: File) => Promise<boolean>
  installModpack: (payload: ModpackInstallPayload) => Promise<boolean>
}

export const createModpackSlice: AppSliceCreator<ModpackSlice> = (set, get) => ({
  modpackInstallOpen: false,
  modpackUploadedFile: null,
  modpackUploading: false,

  setModpackInstallOpen: (open) => set({ modpackInstallOpen: open }),
  setModpackUploadedFile: (data) => set({ modpackUploadedFile: data }),
  uploadModpack: async (file: File) => {
    set({ modpackUploading: true })
    try {
      const res = await api.modpackUpload(file)
      set({ modpackUploadedFile: res, modpackUploading: false })
      return true
    } catch (error) {
      set({ modpackUploading: false })
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },
  installModpack: async (payload: ModpackInstallPayload) => {
    try {
      const handle = await api.modpackInstall(payload)
      get().trackTask(
        handle.task_id,
        'modpack_install',
        payload.name,
        `Đang cài đặt modpack ${payload.name}…`
      )
      set({ modpackInstallOpen: false, modpackUploadedFile: null })
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },
})
