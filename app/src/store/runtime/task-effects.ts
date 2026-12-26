import { hideLauncher, showLauncher } from '@/lib/sidecar'
import type { TaskCompleteEvent } from '@/lib/types'
import type { AppState } from '../store-types'
import type { TaskKind } from '../slices/tasks-slice'

export function createTaskEffects(get: () => AppState, kind: TaskKind, instanceName: string) {
  let hidden = false
  const hideOnce = () => {
    if (hidden || kind !== 'launch' || !get().settings?.close_on_launch) return
    hidden = true
    void hideLauncher()
  }

  const restoreLauncher = () => {
    if (hidden) void showLauncher()
  }

  const complete = (event: TaskCompleteEvent) => {
    const cancelled = event.result?.cancelled === true
    if (!event.success && !cancelled) {
      const detail = (event.result?.error as string) || 'Task failed'
      get().notify({ tone: 'error', message: detail })
    }
    if (cancelled) {
      const stage = (event.result?.stage as string) || ''
      get().notify({
        tone: 'info',
        message: stage ? `Đã huỷ tác vụ (dừng ở bước: ${stage})` : 'Đã huỷ tác vụ',
      })
    }

    restoreLauncher()

    if (event.success && kind === 'java_install') {
      void get().loadJavaInstalls()
      void get().reloadSettings().catch(() => undefined)
      void get().refreshJavaStatus().catch(() => undefined)
      const major = event.result?.major
      get().notify({
        tone: 'success',
        message: `Java ${major ?? ''} installed and configured as active runtime!`,
      })
    }

    if (event.success && kind === 'mod_install') {
      get().notify({
        tone: 'success',
        message: `Cài đặt mod thành công vào instance ${instanceName}!`,
      })
    }

    if (event.success && kind === 'modpack_install') {
      get().notify({
        tone: 'success',
        message: `Cài đặt Modpack thành công! Instance '${instanceName}' đã sẵn sàng khởi chạy.`,
      })
    }

    if (event.success && kind === 'repair') {
      get().notify({
        tone: 'success',
        message: `Đã kiểm tra '${instanceName}'. Số file được khôi phục: ${event.result?.restored ?? 0}.`,
      })
    }

    if (kind === 'launch' && !cancelled && event.result && !event.result.stopped &&
        typeof event.result.exit_code === 'number' && event.result.exit_code !== 0) {
      get().notify({
        tone: 'error',
        message: `Minecraft '${instanceName}' dừng với mã lỗi ${event.result.exit_code}. Mở Sửa chữa & Chẩn đoán để xem chi tiết.`,
      })
      get().openRepairDialog(instanceName, 'crash')
    }
  }

  return {
    onProgress(current: number) {
      if (current === 3) hideOnce()
    },
    onLog(message: string) {
      if (message.startsWith('Game started (pid ')) hideOnce()
    },
    onComplete: complete,
    onError: restoreLauncher,
  }
}
