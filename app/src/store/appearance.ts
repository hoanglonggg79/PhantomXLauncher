import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Screen } from './app-store'
import valley from '@/assets/valley.svg'

// Vite generates the catalog at build time. Importing URLs does not decode the images.
const files = import.meta.glob<string>('/src/assets/backgrounds/*/*.{[wW][eE][bB][pP],[jJ][pP][gG],[jJ][pP][eE][gG],[pP][nN][gG]}', {
  eager: true, query: '?url', import: 'default',
})
export const wallpapers = Object.entries(files).map(([path, url]) => ({
  id: path.split('/').slice(-2).join('/'), url,
}))

function shuffle<T>(items: T[]) {
  const result = [...items]
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[result[i], result[j]] = [result[j], result[i]]
  }
  return result
}

// Choose once per session, including when React remounts a screen.
const pool = shuffle(wallpapers)
const home = pool.filter(item => item.id.startsWith('home/'))
const customKey = 'phantomx-wallpaper'
export function saveCustomImage(url: string) {
  localStorage.setItem(customKey, url)
}

export function hasCustomImage() {
  return Object.keys(localStorage).includes(customKey)
}

export function candidates(screen: Screen, mode: Mode, fixed: string) {
  if (mode === 'off') return []
  const area = screen === 'instances' ? 'home' : screen
  const preferred = mode === 'custom' ? localStorage.getItem(customKey)
    : mode === 'fixed' ? pool.find(item => item.id === fixed)?.url : undefined
  const local = mode === 'area' ? pool.filter(item => item.id.startsWith(`${area}/`)) : []
  const ordered = mode === 'random' ? pool : [...local, ...home, ...pool]
  return [...new Set([...(preferred ? [preferred] : []), ...ordered.map(item => item.url), valley])]
}

export type Mode = 'area' | 'random' | 'fixed' | 'custom' | 'off'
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
}
export const defaults: Preferences = {
  mode: 'area', fixed: '', customVersion: 0, brightness: 84, opacity: 68, blur: 14,
  fade: true, economy: false, reduceInGame: true,
}

export const useAppearance = create<Preferences & { update: (values: Partial<Preferences>) => void }>()(
  persist(set => ({ ...defaults, update: values => set(values) }), { name: 'phantomx-appearance' })
)
