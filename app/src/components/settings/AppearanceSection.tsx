import { useState } from 'react'
import { ImagePlus, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Switch } from '@/components/ui/switch'
import { defaults, hasCustomImage, normalizeMode, saveCustomImage, useAppearance, useBackgroundPool } from '@/store/appearance'

async function resize(file: File) {
  const image = await createImageBitmap(file)
  try {
    const scale = Math.min(1, 1920 / image.width, 1080 / image.height)
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.width * scale))
    canvas.height = Math.max(1, Math.round(image.height * scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('Canvas unavailable')
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    return canvas.toDataURL('image/webp', 0.86)
  } finally {
    image.close()
  }
}

export function AppearanceSection() {
  const prefs = useAppearance()
  const wallpapers = useBackgroundPool((s) => s.items)
  const effectiveMode = normalizeMode(prefs.mode)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  async function browse(file: File) {
    setUploading(true)
    setError('')
    try {
      saveCustomImage(await resize(file))
      prefs.update({ mode: 'custom', customVersion: Date.now() })
    } catch {
      setError('Không thể lưu ảnh. Hãy thử ảnh JPG, PNG hoặc WebP nhỏ hơn.')
    } finally {
      setUploading(false)
    }
  }
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <div>
          <CardTitle>Giao diện</CardTitle>
          <CardDescription>Thay đổi được áp dụng ngay và tự lưu trên máy này.</CardDescription>
        </div>
        <Button variant="ghost" size="sm" onClick={() => { prefs.update(defaults); setError('') }}>
          <RotateCcw /> Mặc định
        </Button>
      </CardHeader>
      <CardContent className="grid gap-4 text-xs">
        <div className="flex gap-2">
          <select aria-label="Hình nền" className="min-w-0 flex-1 rounded-lg border bg-black/25 px-3 text-ink [color-scheme:dark]"
            value={effectiveMode === 'fixed' ? `fixed:${prefs.fixed}` : effectiveMode}
            onChange={e => {
              const value = e.target.value
              if (value.startsWith('fixed:')) prefs.update({ mode: 'fixed', fixed: value.slice(6) })
              else prefs.update({ mode: value as 'rotate' | 'custom' | 'off' })
            }}>
            <option value="rotate">Xoay vòng theo thời gian</option>
            {hasCustomImage() && <option value="custom">Ảnh từ máy</option>}
            <option value="off">Tắt ảnh nền</option>
            {wallpapers.length > 0 && <optgroup label="Giữ một ảnh cố định">
              {wallpapers.map(({ id }) => <option key={id} value={`fixed:${id}`}>{id}</option>)}
            </optgroup>}
          </select>
          <Button asChild size="sm" variant="outline">
            <label className="relative cursor-pointer overflow-hidden focus-within:ring-2 focus-within:ring-accent">
              <ImagePlus /> {uploading ? 'Đang xử lý…' : 'Chọn ảnh từ máy'}
              <input className="absolute inset-0 cursor-pointer opacity-0" type="file" accept="image/png,image/jpeg,image/webp"
                disabled={uploading} onChange={e => {
                  const file = e.target.files?.[0]
                  e.target.value = ''
                  if (file) void browse(file)
                }} />
            </label>
          </Button>
        </div>
        {error && <p role="alert" className="text-rose-300">{error}</p>}
        {([
          ['brightness', 'Độ sáng ảnh', 20, 100, '%'], ['opacity', 'Độ đậm của bảng', 48, 95, '%'], ['blur', 'Độ mờ kính', 0, 24, 'px'],
          ['rotateIntervalSec', 'Thời gian chuyển ảnh', 5, 300, 's'],
        ] as const).map(([key, label, min, max, unit]) => (
          <label key={key} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-3">
            {label}
            <input type="range" className="h-1.5 w-full accent-accent" min={min} max={max} step={unit === 's' ? 5 : 1} value={prefs[key]}
              disabled={(key === 'blur' && prefs.economy) || (key === 'rotateIntervalSec' && effectiveMode !== 'rotate')}
              onChange={e => prefs.update({ [key]: +e.target.value })} />
            <span className="text-right tabular-nums text-muted">{prefs[key]}{unit}</span>
          </label>
        ))}
        {([
          ['fade', 'Chuyển ảnh nhẹ nhàng'], ['reduceInGame', 'Giảm hiệu ứng khi chơi Minecraft'],
          ['economy', 'Tiết kiệm tài nguyên — tắt mờ kính và chuyển ảnh'],
        ] as const).map(([key, label]) => (
          <label key={key} className="flex items-center justify-between gap-2">
            {label}<Switch checked={prefs[key]} disabled={key !== 'economy' && prefs.economy}
              onCheckedChange={value => prefs.update({ [key]: value })} />
          </label>
        ))}
      </CardContent>
    </Card>
  )
}
