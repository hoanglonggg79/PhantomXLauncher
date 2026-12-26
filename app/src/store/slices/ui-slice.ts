import type { AppSliceCreator } from '../store-types'

export type Screen = 'instances' | 'marketplace' | 'settings' | 'about'

export interface Notice {
  tone: 'error' | 'info' | 'success'
  message: string
}

export interface UiSlice {
  screen: Screen
  notice: Notice | null
  bugReportOpen: boolean
  setScreen: (screen: Screen) => void
  notify: (notice: Notice | null) => void
  setBugReportOpen: (open: boolean) => void
}

export const createUiSlice: AppSliceCreator<UiSlice> = (set, get) => ({
  screen: 'instances',
  notice: null,
  bugReportOpen: false,

  setScreen: (screen) => {
    set({ screen })
    const isGameRunning = Object.values(get().tasks).some((t) => t.kind === 'launch' && t.running)
    if (!isGameRunning) {
      if (screen === 'marketplace') {
        void get().updateDiscordStatus('marketplace')
      } else {
        void get().updateDiscordStatus('idle')
      }
    }
  },
  notify: (notice) => set({ notice }),
  setBugReportOpen: (open) => set({ bugReportOpen: open }),
})
