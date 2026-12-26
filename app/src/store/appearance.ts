import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { api } from '@/lib/api'
import valley from '@/assets/valley.svg'

export interface Wallpaper {
  id: string
  url: string
}

interface BackgroundPoolState {
  items: Wallpaper[]
  loaded: boolean
  load: () => Promise<void>
}

let loadPromise: Promise<void> | null = null

export const useBackgroundPool = create<BackgroundPoolState>()((set, get) => ({
  items: [],
  loaded: false,
  load: async () => {
    if (get().loaded) return
    loadPromise ??= (async () => {
      try {
        const items = await api.listBackgrounds()
        set({ items, loaded: true })
      } catch {
        loadPromise = null
      }
    })()
    await loadPromise
  },
}))

const customKey = 'phantomx-wallpaper'
export function saveCustomImage(url: string) {
  localStorage.setItem(customKey, url)
}

export function hasCustomImage() {
  return Object.keys(localStorage).includes(customKey)
}

export function customImageUrl(): string | null {
  return localStorage.getItem(customKey)
}

function shuffled<T>(items: T[]): T[] {
  const result = [...items]
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[result[i], result[j]] = [result[j], result[i]]
  }
  return result
}

let rotationPool: Wallpaper[] = []
let rotationKey = ''

export function rotationItems(items: Wallpaper[]): Wallpaper[] {
  const key = items.map((item) => item.id).join('|')
  if (key !== rotationKey) {
    rotationKey = key
    rotationPool = shuffled(items)
  }
  return rotationPool
}

export const FALLBACK_URL = valley

export function normalizeMode(mode: string): Mode {
  return mode === 'fixed' || mode === 'custom' || mode === 'off' ? mode : 'rotate'
}

export type Mode = 'rotate' | 'fixed' | 'custom' | 'off'

interface Preferences {
  mode: Mode
  fixed: string
  customVersion: number
  brightness: number
  opacity: number
  blur: number
  fade: boolean
  economy: boolean
  reduceInGame: boolean
  rotateIntervalSec: number
}

export const defaults: Preferences = {
  mode: 'rotate', fixed: '', customVersion: 0, brightness: 84, opacity: 68, blur: 14,
  fade: true, economy: false, reduceInGame: true, rotateIntervalSec: 30,
}

export const useAppearance = create<Preferences & { update: (values: Partial<Preferences>) => void }>()(
  persist(set => ({ ...defaults, update: values => set(values) }), {
    name: 'phantomx-appearance',
    merge: (persisted, current) => {
      const saved = (persisted ?? {}) as Partial<Preferences>
      return { ...current, ...saved, mode: normalizeMode(saved.mode ?? current.mode) }
    },
  })
)
