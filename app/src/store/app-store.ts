import { create } from 'zustand'

import type { AppState } from './store-types'
import { createAppSlice } from './slices/app-slice'
import { createUiSlice } from './slices/ui-slice'
import { createInstancesSlice } from './slices/instances-slice'
import { createVersionsSlice } from './slices/versions-slice'
import { createTasksSlice } from './slices/tasks-slice'
import { createSettingsSlice } from './slices/settings-slice'
import { createJavaSlice } from './slices/java-slice'
import { createModsSlice } from './slices/mods-slice'
import { createMarketplaceSlice } from './slices/marketplace-slice'
import { createModpackSlice } from './slices/modpack-slice'
import { createRepairSlice } from './slices/repair-slice'

export const useAppStore = create<AppState>()((...args) => ({
  ...createAppSlice(...args),
  ...createUiSlice(...args),
  ...createInstancesSlice(...args),
  ...createVersionsSlice(...args),
  ...createTasksSlice(...args),
  ...createSettingsSlice(...args),
  ...createJavaSlice(...args),
  ...createModsSlice(...args),
  ...createMarketplaceSlice(...args),
  ...createModpackSlice(...args),
  ...createRepairSlice(...args),
}))

export type { ConnectionState } from './slices/app-slice'
export type { LogLine, Task, TaskKind } from './slices/tasks-slice'
export type { Notice, Screen } from './slices/ui-slice'
