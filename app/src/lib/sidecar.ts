import { invoke } from '@tauri-apps/api/core'
import type { SidecarInfo } from './types'

export type { SidecarInfo }

const STARTUP_POLL_MS = 500
const STARTUP_TIMEOUT_MS = 20_000

export async function getSidecarInfo(retry = false): Promise<SidecarInfo> {
  const deadline = Date.now() + STARTUP_TIMEOUT_MS
  for (;;) {
    try {
      return await invoke<SidecarInfo>(retry ? 'retry_sidecar_start' : 'get_sidecar_info')
    } catch (error) {
      const detail = error instanceof Error ? error.message : String(error)
      const pending = detail.includes('Sidecar not initialized') && !retry
      if (!pending || Date.now() >= deadline) {
        throw new Error(`Failed to connect to sidecar: ${detail.replace(/^STARTUP_FAILED:\s*/, '')}`)
      }
      await new Promise((resolve) => setTimeout(resolve, STARTUP_POLL_MS))
    }
  }
}

export async function hideLauncher(): Promise<void> {
  try {
    await invoke('hide_launcher')
  } catch (err) {
    console.warn('Failed to hide launcher window:', err)
  }
}

export async function showLauncher(): Promise<void> {
  try {
    await invoke('show_launcher')
  } catch (err) {
    console.warn('Failed to show launcher window:', err)
  }
}

export async function closeLauncher(): Promise<void> {
  try {
    await invoke('close_launcher')
  } catch (err) {
    console.warn('Failed to close launcher window:', err)
  }
}

export async function openExternalUrl(url: string): Promise<void> {
  if (!url) return
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    console.error('openExternalUrl received an invalid URL')
    return
  }
  if ((parsed.protocol !== 'https:' && parsed.protocol !== 'http:') || parsed.username || parsed.password) {
    console.error(`openExternalUrl blocked non-http(s) URL: ${parsed.protocol}`)
    return
  }
  try {
    const { openUrl } = await import('@tauri-apps/plugin-opener')
    await openUrl(url)
  } catch (err) {
    const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
    if (inTauri) {
      console.error('openExternalUrl failed (check opener permissions):', err)
      return
    }
    window.open(url, '_blank', 'noopener,noreferrer')
  }
}

