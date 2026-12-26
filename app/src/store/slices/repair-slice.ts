import { api, describeError } from '@/lib/api'
import type { CrashAnalysisResult } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface RepairSlice {
  repairDialogOpen: boolean
  repairDialogInstance: string | null
  repairDialogTab: 'verify' | 'crash' | 'reset'
  openRepairDialog: (instanceName: string, tab?: 'verify' | 'crash' | 'reset') => void
  closeRepairDialog: () => void
  verifyInstanceIntegrity: (name: string) => Promise<boolean>
  analyzeInstanceCrash: (name: string) => Promise<CrashAnalysisResult | null>
  resetInstanceOptions: (name: string) => Promise<boolean>
}

export const createRepairSlice: AppSliceCreator<RepairSlice> = (set, get) => ({
  repairDialogOpen: false,
  repairDialogInstance: null,
  repairDialogTab: 'verify',

  openRepairDialog: (instanceName, tab = 'verify') =>
    set({
      repairDialogOpen: true,
      repairDialogInstance: instanceName,
      repairDialogTab: tab,
    }),

  closeRepairDialog: () =>
    set({
      repairDialogOpen: false,
    }),

  verifyInstanceIntegrity: async (name) => {
    try {
      const handle = await api.verifyIntegrity(name)
      get().trackTask(handle.task_id, 'repair', name, 'Kiểm tra & Sửa chữa toàn vẹn')
      get().notify({
        tone: 'info',
        message: `Đã bắt đầu kiểm tra toàn vẹn cho '${name}'. Theo dõi tiến trình trong Console!`,
      })
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },

  analyzeInstanceCrash: async (name) => {
    try {
      return await api.analyzeCrash(name)
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return null
    }
  },

  resetInstanceOptions: async (name) => {
    try {
      const res = await api.resetOptions(name)
      if (!res.success) throw new Error(res.message || 'Không thể đặt lại options.txt.')
      get().notify({
        tone: 'success',
        message: res.message || 'Đã đặt lại options.txt thành công!',
      })
      return true
    } catch (error) {
      get().notify({ tone: 'error', message: describeError(error) })
      return false
    }
  },
})
