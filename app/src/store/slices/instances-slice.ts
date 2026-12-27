import { api, describeError } from '@/lib/api'
import type { Instance, LoaderName } from '@/lib/types'
import type { AppSliceCreator } from '../store-types'

export interface InstancesSlice {
  instances: Instance[]
  selectedInstance: string
  selectInstance: (name: string) => void
  instancesLoading: boolean
  refreshInstances: () => Promise<void>
  createInstance: (payload: {
    name: string
    version_id: string
    loader: LoaderName
    loader_version?: string
  }) => Promise<boolean>
  repairInstance: (name: string) => Promise<void>
  launchInstance: (name: string) => Promise<void>
  stopInstance: (name: string) => Promise<void>
  cloneInstance: (
    name: string,
    payload: {
      new_name: string
      copy_saves?: boolean
      copy_configs?: boolean
      copy_mods?: boolean
    }
  ) => Promise<boolean>
  deleteInstance: (name: string, deleteFiles: boolean) => Promise<boolean>
  updateInstance: (name: string, payload: { name?: string; notes?: string }) => Promise<boolean>
  openInstanceFolder: (name: string, subdir?: string) => Promise<boolean>
}

export const createInstancesSlice: AppSliceCreator<InstancesSlice> = (set, get) => {
  let refreshId = 0
  return {
    instances: [],
    selectedInstance: '',
    selectInstance: (selectedInstance) => set({ selectedInstance }),
    instancesLoading: false,

    refreshInstances: async () => {
      const request = ++refreshId
      set({ instancesLoading: true })
      try {
        const instances = await api.listInstances()
        if (request === refreshId) set({ instances })
      } catch (error) {
        if (request === refreshId) get().notify({ tone: 'error', message: describeError(error) })
      } finally {
        if (request === refreshId) set({ instancesLoading: false })
      }
    },

    createInstance: async (payload) => {
      try {
        const handle = await api.createInstance(payload)
        ++refreshId
        get().trackTask(handle.task_id, 'install', handle.instance.name, 'Preparing install')
        set((state) => ({
          instancesLoading: false,
          instances: [
            ...state.instances.filter((i) => i.name !== handle.instance.name),
            handle.instance,
          ],
          selectedInstance: handle.instance.name,
        }))
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },

    repairInstance: async (name) => {
      try {
        const handle = await api.installInstance(name)
        get().trackTask(handle.task_id, 'install', name, 'Repairing install')
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
      }
    },

    launchInstance: async (name) => {
      try {
        const handle = await api.launchInstance(name)
        set({ selectedInstance: name })
        get().trackTask(handle.task_id, 'launch', name, 'Starting game')
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
      }
    },

    stopInstance: async (name) => {
      try {
        await api.stopInstance(name)
        get().notify({ tone: 'info', message: `Đã dừng ${name}` })
        await get().refreshInstances()
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
      }
    },

    cloneInstance: async (name, payload) => {
      try {
        const handle = await api.cloneInstance(name, payload)
        get().trackTask(handle.task_id, 'clone', handle.name, `Đang nhân bản ${name} → ${handle.name}`)
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },

    deleteInstance: async (name, deleteFiles) => {
      try {
        const res = await api.deleteInstance(name, deleteFiles)
        if (res.task_id) {
          get().trackTask(res.task_id, 'delete', name, `Đang xóa file của ${name}`)
        } else {
          ++refreshId
          set({
            instancesLoading: false,
            selectedInstance: get().selectedInstance === name ? '' : get().selectedInstance,
            instances: get().instances.filter((i) => i.name !== name),
            notice: { tone: 'info', message: `Đã gỡ ${name} khỏi danh sách` },
          })
        }
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },

    updateInstance: async (name, payload) => {
      try {
        const res = await api.updateInstance(name, payload)
        set({
          selectedInstance: get().selectedInstance === name ? res.instance.name : get().selectedInstance,
          instances: get().instances.map((item) => item.name === name ? res.instance : item),
          notice: { tone: 'success', message: `Đã cập nhật ${res.instance.name}` },
        })
        await get().refreshInstances()
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },

    openInstanceFolder: async (name, subdir) => {
      try {
        await api.openInstanceFolder(name, subdir)
        return true
      } catch (error) {
        get().notify({ tone: 'error', message: describeError(error) })
        return false
      }
    },
  }
}
