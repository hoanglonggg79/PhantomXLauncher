import type { StateCreator } from 'zustand'

import type { AppSlice } from './slices/app-slice'
import type { UiSlice } from './slices/ui-slice'
import type { InstancesSlice } from './slices/instances-slice'
import type { VersionsSlice } from './slices/versions-slice'
import type { TasksSlice } from './slices/tasks-slice'
import type { SettingsSlice } from './slices/settings-slice'
import type { JavaSlice } from './slices/java-slice'
import type { ModsSlice } from './slices/mods-slice'
import type { MarketplaceSlice } from './slices/marketplace-slice'
import type { ModpackSlice } from './slices/modpack-slice'
import type { RepairSlice } from './slices/repair-slice'

export type AppState =
  & AppSlice
  & UiSlice
  & InstancesSlice
  & VersionsSlice
  & TasksSlice
  & SettingsSlice
  & JavaSlice
  & ModsSlice
  & MarketplaceSlice
  & ModpackSlice
  & RepairSlice

export type AppSliceCreator<T> = StateCreator<AppState, [], [], T>
