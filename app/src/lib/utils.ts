import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

const emojiSequence = /[#*0-9]\uFE0F?\u20E3|[\p{Extended_Pictographic}\p{Regional_Indicator}\p{Emoji_Modifier}][\uFE0E\uFE0F\u{E0020}-\u{E007F}]*\u200D?/gu

export function plainText(value?: string | null): string {
  return (value ?? '').replace(emojiSequence, '')
}

export function formatDate(iso?: string | null): string {
  if (!iso) return 'Chưa chơi'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'Chưa chơi'

  const diff = Date.now() - d.getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'Vừa xong'
  if (mins < 60) return `${mins} phút trước`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours} giờ trước`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days} ngày trước`
  return d.toLocaleDateString('vi-VN')
}

export function formatLoader(loader: string): string {
  if (!loader || loader === 'vanilla') return 'Vanilla'
  return loader.charAt(0).toUpperCase() + loader.slice(1)
}
