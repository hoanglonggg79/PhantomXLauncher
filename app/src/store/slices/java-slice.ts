import { api, describeError } from '@/lib/api'
import type { JavaInstall, JavaStatus } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface JavaSlice {
  java: JavaStatus | null
  javaInstalls: JavaInstall[]
  javaInstallsLoading: boolean
  loadJavaInstalls: () => Promise<void>
  installJava: (major: number) => Promise<boolean>
  refreshJavaStatus: () => Promise<void>
}

export const createJavaSlice: AppSliceCreator<JavaSlice> = (set, get) => ({
  java: null,
  javaInstalls: [],
  javaInstallsLoading: false,

  refreshJavaStatus: async () => {
    const java = await api.javaStatus()
    set({ java })
  },

  loadJavaInstalls: async () => {
    set({ javaInstallsLoading: true })
    try {
      const installs = await api.listJavaInstalls()
      set({ javaInstalls: installs })
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
    } finally {
      set({ javaInstallsLoading: false })
    }
  },

  installJava: async (major) => {
    try {
      const handle = await api.installJava(major)
      get().trackTask(handle.task_id, 'java_install', `Java ${major}`, `Downloading Java ${major}…`)
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },
})
