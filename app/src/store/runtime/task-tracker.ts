import { subscribeTask } from '@/lib/sse'
import { plainText } from '@/lib/utils'
import type { Task, TaskKind } from '../slices/tasks-slice'
import type { AppState } from '../store-types'
import { createTaskEffects } from './task-effects'

const POLL_INTERVAL_MS = 5000

export function createTaskTracker(
  get: () => AppState,
  patchTask: (id: string, patch: Partial<Task>) => void,
  appendLog: (id: string, level: string, message: string, timestamp: string) => void
) {
  const subscriptions = new Map<string, () => void>()
  let pollTimer: ReturnType<typeof setInterval> | null = null

  const syncPolling = () => {
    const active = Object.values(get().tasks).some((t) => t.running)
    if (active && pollTimer === null) {
      pollTimer = setInterval(() => {
        if (!get().instancesLoading) void get().refreshInstances()
      }, POLL_INTERVAL_MS)
    } else if (!active && pollTimer !== null) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  return (taskId: string, kind: TaskKind, instanceName: string, label: string) => {
    const effects = createTaskEffects(get, kind, instanceName)
    subscriptions.get(taskId)?.()
    const finish = () => {
      clearTimeout(initialRefresh)
      subscriptions.delete(taskId)
    }
    const stop = subscribeTask(taskId, {
      onProgress: (event) => {
        patchTask(taskId, {
          current: event.current,
          total: event.total,
          label: plainText(event.label || label),
        })
        effects.onProgress(event.current)
      },
      onLog: (event) => {
        appendLog(taskId, event.level, event.message, event.timestamp)
        effects.onLog(event.message)
      },
      onComplete: (event) => {
        finish()
        const cancelled = event.result?.cancelled === true
        patchTask(taskId, {
          running: false,
          cancelling: false,
          success: event.success,
          label: event.success ? 'Finished' : cancelled ? 'Cancelled' : 'Failed',
        })
        effects.onComplete(event)
        void get().refreshInstances()
        syncPolling()
      },
      onError: (message) => {
        finish()
        appendLog(taskId, 'error', message, new Date().toISOString())
        patchTask(taskId, {
          running: false,
          cancelling: false,
          success: false,
          label: 'Disconnected',
        })
        get().notify({ tone: 'error', message: 'Mất kết nối với tác vụ. Xem chi tiết trong Console.' })
        effects.onError()
        void get().refreshInstances()
        syncPolling()
      },
    })

    const initialRefresh = setTimeout(() => void get().refreshInstances(), 1200)
    subscriptions.set(taskId, () => {
      finish()
      stop()
    })
    syncPolling()
  }
}
