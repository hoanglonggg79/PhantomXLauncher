import { api, describeError } from '@/lib/api'
import { plainText } from '@/lib/utils'
import { createTaskTracker } from '../runtime/task-tracker'
import type { AppSliceCreator } from '../store-types'

export type TaskKind = 'install' | 'launch' | 'clone' | 'delete' | 'java_install' | 'mod_install' | 'modpack_install' | 'repair'

const MAX_LOG_LINES = 600
const MAX_FINISHED_TASKS = 20

export interface LogLine {
  id: number
  level: string
  message: string
  timestamp: string
}

export interface Task {
  id: string
  kind: TaskKind
  instanceName: string
  label: string
  current: number
  total: number
  running: boolean
  finishedOrder?: number
  cancelling: boolean
  success: boolean | null
  logs: LogLine[]
}

export interface TasksSlice {
  tasks: Record<string, Task>
  focusedTaskId: string | null
  consoleOpen: boolean
  cancelTask: (taskId: string) => Promise<void>
  focusTask: (id: string | null) => void
  setConsoleOpen: (open: boolean) => void
  trackTask: (taskId: string, kind: TaskKind, instanceName: string, label: string) => void
}

export const createTasksSlice: AppSliceCreator<TasksSlice> = (set, get) => {
  let logSeq = 0
  let finishSeq = 0

  const patchTask = (id: string, patch: Partial<Task>) =>
    set((state) => {
      const task = state.tasks[id]
      if (!task) return state
      const tasks = { ...state.tasks, [id]: { ...task, ...patch } }
      if (patch.running === false) {
        tasks[id].finishedOrder = ++finishSeq
        const finished = Object.values(tasks)
          .filter((item) => !item.running)
          .sort((a, b) => (a.finishedOrder ?? 0) - (b.finishedOrder ?? 0))
        let excess = finished.length - MAX_FINISHED_TASKS
        for (const item of finished) {
          if (excess <= 0) break
          if (item.id === state.focusedTaskId) continue
          delete tasks[item.id]
          excess--
        }
      }
      return { tasks }
    })

  const appendLog = (id: string, level: string, message: string, timestamp: string) =>
    set((state) => {
      const task = state.tasks[id]
      if (!task) return state
      const logs = [...task.logs, { id: ++logSeq, level, message: plainText(message), timestamp }]
      return {
        tasks: {
          ...state.tasks,
          [id]: {
            ...task,
            logs: logs.length > MAX_LOG_LINES ? logs.slice(-MAX_LOG_LINES) : logs,
          },
        },
      }
    })

  const subscribe = createTaskTracker(get, patchTask, appendLog)

  const trackTask = (taskId: string, kind: TaskKind, instanceName: string, label: string) => {
    set((state) => ({
      tasks: {
        ...state.tasks,
        [taskId]: {
          id: taskId,
          kind,
          instanceName,
          label: plainText(label),
          current: 0,
          total: 0,
          running: true,
          cancelling: false,
          success: null,
          logs: [],
        },
      },
      focusedTaskId: taskId,
      consoleOpen: true,
    }))
    subscribe(taskId, kind, instanceName, label)
  }

  return {
    trackTask,
    tasks: {},
    focusedTaskId: null,
    consoleOpen: false,

    focusTask: (focusedTaskId) => set({ focusedTaskId }),
    setConsoleOpen: (consoleOpen) => set({ consoleOpen }),

    cancelTask: async (taskId) => {
      const task = get().tasks[taskId]
      if (!task || !task.running || task.cancelling) return
      patchTask(taskId, { cancelling: true, label: 'Cancelling…' })
      appendLog(taskId, 'warning', 'Cancellation requested', new Date().toISOString())
      try {
        await api.cancelTask(taskId)
      } catch (error) {
        // A terminal SSE frame can arrive before the cancel request returns.
        if (!get().tasks[taskId]?.cancelling) return
        const message = describeError(error)
        patchTask(taskId, { cancelling: false, label: task.label })
        appendLog(taskId, 'error', `Cancel failed: ${message}`, new Date().toISOString())
        get().notify({ tone: 'error', message })
      }
    },
  }
}
