import { useEffect, useRef, useState } from 'react'
import {
  FALLBACK_URL,
  customImageUrl,
  normalizeMode,
  rotationItems,
  useAppearance,
  useBackgroundPool,
} from '@/store/appearance'
import { useAppStore } from '@/store/app-store'

export function DynamicBackground({ reduce }: { reduce: boolean }) {
  const { mode, fixed, customVersion, fade, brightness, rotateIntervalSec } = useAppearance()
  const items = useBackgroundPool((s) => s.items)
  const loadPool = useBackgroundPool((s) => s.load)
  const connection = useAppStore((s) => s.connection)
  const [layers, setLayers] = useState<string[]>([])
  const indexRef = useRef(0)
  const animate = fade && !reduce
  const effectiveMode = normalizeMode(mode)

  useEffect(() => {
    if (connection === 'ready') void loadPool()
  }, [connection, loadPool])

  useEffect(() => {
    if (connection !== 'ready') return
    let disposed = false
    let latest = 0

    async function show(url: string) {
      const request = ++latest
      const image = new Image()
      image.src = url
      try {
        await image.decode()
      } catch {
        if (!disposed && request === latest && url !== FALLBACK_URL) void show(FALLBACK_URL)
        return
      }
      if (disposed || request !== latest) return
      setLayers((old) => {
        const previous = old[old.length - 1]
        return previous && previous !== url && animate ? [previous, url] : [url]
      })
    }

    if (effectiveMode === 'off') {
      setLayers([])
      return () => { disposed = true }
    }

    if (effectiveMode === 'custom') {
      void show(customImageUrl() ?? FALLBACK_URL)
      return () => { disposed = true }
    }

    if (effectiveMode === 'fixed') {
      const wanted = fixed.split('/').pop()
      const found = items.find((item) => item.id === fixed || item.id === wanted)
      void show(found?.url ?? FALLBACK_URL)
      return () => { disposed = true }
    }

    const pool = rotationItems(items)
    if (pool.length === 0) {
      void show(FALLBACK_URL)
      return () => { disposed = true }
    }

    if (indexRef.current >= pool.length) indexRef.current = 0
    void show(pool[indexRef.current].url)

    if (reduce || pool.length < 2) return () => { disposed = true }
    const intervalMs = Math.min(300, Math.max(5, rotateIntervalSec)) * 1000
    const timer = setInterval(() => {
      indexRef.current = (indexRef.current + 1) % pool.length
      void show(pool[indexRef.current].url)
    }, intervalMs)
    return () => {
      disposed = true
      clearInterval(timer)
    }
  }, [connection, effectiveMode, fixed, customVersion, items, animate, reduce, rotateIntervalSec])

  return (
    <div aria-hidden className="scenery pointer-events-none absolute inset-0 overflow-hidden">
      <div className="absolute inset-0" style={{ opacity: brightness / 100 }}>
        {layers.map((url, index) => (
          <img key={url} alt="" src={url} draggable={false}
            className={`absolute inset-0 size-full object-cover ${index ? 'scenery-enter' : ''}`}
            onAnimationEnd={() => setLayers((old) => old[1] === url ? [url] : old)} />
        ))}
      </div>
    </div>
  )
}
