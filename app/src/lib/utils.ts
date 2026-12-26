import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// Display only: keep filenames, identifiers and the original game logs intact.
const emojiSequence = /[#*0-9]\uFE0F?\u20E3|[\p{Extended_Pictographic}\p{Regional_Indicator}\p{Emoji_Modifier}][\uFE0E\uFE0F\u{E0020}-\u{E007F}]*\u200D?/gu

export function plainText(value?: string | null): string {
  return (value ?? '').replace(emojiSequence, '')
}

export function formatDate(iso?: string | null): string {
  if (!iso) return 'Never played'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'Never played'

  const diff = Date.now() - d.getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d ago`
  return d.toLocaleDateString()
}

export function formatLoader(loader: string): string {
  if (!loader || loader === 'vanilla') return 'Vanilla'
  return loader.charAt(0).toUpperCase() + loader.slice(1)
}
