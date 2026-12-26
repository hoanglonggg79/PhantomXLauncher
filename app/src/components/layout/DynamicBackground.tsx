import { useEffect, useState } from 'react'
import { candidates, useAppearance } from '@/store/appearance'
import type { Screen } from '@/store/app-store'

export function DynamicBackground({ screen, reduce }: { screen: Screen; reduce: boolean }) {
  const { mode, fixed, customVersion, fade, brightness } = useAppearance()
  const [layers, setLayers] = useState<string[]>([])
  const animate = fade && !reduce

  useEffect(() => {
    let disposed = false
    async function load() {
      for (const url of candidates(screen, mode, fixed)) {
        const image = new Image()
        image.src = url
        try {
          await image.decode()
        } catch {
          if (disposed) return
          continue
        }
        if (disposed) return
        setLayers(old => {
          const previous = old[old.length - 1]
          return previous && previous !== url && animate ? [previous, url] : [url]
        })
        return
      }
      if (!disposed) setLayers([])
    }
    void load()
    return () => { disposed = true }
  }, [screen, mode, fixed, customVersion, animate])

  return (
    <div aria-hidden className="scenery pointer-events-none absolute inset-0 overflow-hidden">
      <div className="absolute inset-0" style={{ opacity: brightness / 100 }}>
        {layers.map((url, index) => (
          <img key={url} alt="" src={url} draggable={false}
            className={`absolute inset-0 size-full object-cover ${index ? 'scenery-enter' : ''}`}
            onAnimationEnd={() => setLayers(old => old[1] === url ? [url] : old)} />
        ))}
      </div>
    </div>
  )
}
