import { create } from 'zustand'

import { api, describeError } from '@/lib/api'
import type { SupporterStatus } from '@/lib/types'

export type SupporterTheme = 'default' | 'cyberpunk' | 'synthwave'

interface SupporterState {
  status: SupporterStatus | null
  isLoading: boolean
  verifyError: string | null
  selectedTheme: SupporterTheme

  loadStatus: () => Promise<void>
  verifyToken: (token: string) => Promise<boolean>
  revoke: () => Promise<void>
  setTheme: (theme: SupporterTheme) => void
  clearVerifyError: () => void
}

function applyTheme(theme: SupporterTheme) {
  if (theme === 'default') {
    delete document.documentElement.dataset.theme
  } else {
    document.documentElement.dataset.theme = theme
  }
}

export const useSupporterStore = create<SupporterState>((set) => ({
  status: null,
  isLoading: false,
  verifyError: null,
  selectedTheme: 'default',

  loadStatus: async () => {
    try {
      const status = await api.getSupporterStatus()
      const theme = (status.active && status.theme) ? status.theme : 'default'
      set({ status, selectedTheme: theme })
      applyTheme(theme)
    } catch {
      set({ status: { active: false }, selectedTheme: 'default' })
      applyTheme('default')
    }
  },

  verifyToken: async (token: string) => {
    set({ isLoading: true, verifyError: null })
    try {
      const trimmed = token.trim()
      const result =
        trimmed.toUpperCase().startsWith('PX-') || trimmed.length < 64
          ? await api.redeemSupporter(trimmed)
          : await api.verifySupporter(trimmed)

      if (result.valid) {
        const status = await api.getSupporterStatus()
        const theme = (status.active && status.theme) ? status.theme : 'default'
        set({ status, selectedTheme: theme, isLoading: false, verifyError: null })
        applyTheme(theme)
        return true
      } else {
        set({
          isLoading: false,
          verifyError: result.error ?? 'Mã Key không hợp lệ',
        })
        return false
      }
    } catch (error) {
      const msg = describeError(error)
      set({ isLoading: false, verifyError: msg })
      return false
    }
  },

  revoke: async () => {
    set({ isLoading: true })
    try {
      await api.revokeSupporter()
    } catch {
    }
    set({
      status: { active: false },
      isLoading: false,
      selectedTheme: 'default',
    })
    applyTheme('default')
  },

  setTheme: (theme: SupporterTheme) => {
    set({ selectedTheme: theme })
    applyTheme(theme)
    api.setSupporterTheme(theme).catch((err) => {
      console.warn('Failed to persist supporter theme:', err)
    })
  },

  clearVerifyError: () => set({ verifyError: null }),
}))
