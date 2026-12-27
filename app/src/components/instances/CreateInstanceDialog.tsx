import { useEffect, useMemo, useState } from 'react'
import { Loader2, Plus } from 'lucide-react'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import type { LoaderName } from '@/lib/types'
import { useShallow } from 'zustand/react/shallow'
import { useAppStore } from '@/store/app-store'

const LOADERS: { id: LoaderName; label: string }[] = [
  { id: 'vanilla', label: 'Vanilla' },
  { id: 'fabric', label: 'Fabric' },
  { id: 'forge', label: 'Forge' },
  { id: 'quilt', label: 'Quilt' },
  { id: 'neoforge', label: 'NeoForge' },
]

const LISTED_LOADERS: LoaderName[] = ['fabric', 'forge']
const AUTO = '__auto__'
const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$/

export function CreateInstanceDialog() {
  const versions = useAppStore((s) => s.versions)
  const latestRelease = useAppStore((s) => s.latestRelease)
  const versionsLoading = useAppStore((s) => s.versionsLoading)
  const loadVersions = useAppStore((s) => s.loadVersions)
  const loadLoaderVersions = useAppStore((s) => s.loadLoaderVersions)
  const createInstance = useAppStore((s) => s.createInstance)
  const settings = useAppStore((s) => s.settings)
  const existing = useAppStore(useShallow((s) => s.instances.map((i) => i.name)))

  const [open, setOpen] = useState(false)
  const [snapshots, setSnapshots] = useState(false)
  const [name, setName] = useState('')
  const [version, setVersion] = useState('')
  const [loader, setLoader] = useState<LoaderName>('vanilla')
  const [loaderVersion, setLoaderVersion] = useState(AUTO)
  const [loaderList, setLoaderList] = useState<string[]>([])
  const [loaderBusy, setLoaderBusy] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (open) {
      setSnapshots(Boolean(settings?.snapshots))
    }
  }, [open, settings?.snapshots])

  useEffect(() => {
    if (open) void loadVersions(snapshots)
  }, [open, snapshots, loadVersions])

  useEffect(() => {
    if (open && !versionsLoading && !versions.some((v) => v.id === version)) {
      setVersion(versions.find((v) => v.id === latestRelease)?.id ?? versions[0]?.id ?? '')
    }
  }, [open, versionsLoading, versions, latestRelease, version])

  useEffect(() => {
    setLoaderVersion(AUTO)
    setLoaderList([])
    if (!open || !version || !LISTED_LOADERS.includes(loader)) return

    let cancelled = false
    setLoaderBusy(true)
    void loadLoaderVersions(loader, version)
      .then((list) => {
        if (!cancelled) setLoaderList(list)
      })
      .finally(() => {
        if (!cancelled) setLoaderBusy(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, loader, version, loadLoaderVersions])

  const nameError = useMemo(() => {
    const clean = name.trim()
    if (!clean) return ''
    if (!NAME_RE.test(clean)) return 'Chỉ dùng chữ cái không dấu, số, khoảng trắng, dấu chấm, gạch ngang hoặc gạch dưới'
    if (existing.includes(clean)) return 'Tên instance này đã được sử dụng'
    return ''
  }, [name, existing])

  const needsExplicitLoader = loader === 'neoforge'
  const freeTextLoader = loader === 'quilt' || loader === 'neoforge'
  const resolvedLoaderVersion =
    loader === 'vanilla' || loaderVersion === AUTO ? '' : loaderVersion.trim()

  const canSubmit =
    !!name.trim() &&
    !nameError &&
    !!version &&
    !versionsLoading && versions.some((v) => v.id === version) &&
    !submitting &&
    (!needsExplicitLoader || !!resolvedLoaderVersion)

  const reset = () => {
    setName('')
    setLoader('vanilla')
    setLoaderVersion(AUTO)
    setLoaderList([])
  }

  const submit = async () => {
    setSubmitting(true)
    const ok = await createInstance({
      name: name.trim(),
      version_id: version,
      loader,
      loader_version: resolvedLoaderVersion,
    })
    setSubmitting(false)
    if (ok) {
      setOpen(false)
      reset()
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        if (!next) reset()
      }}
    >
      <DialogTrigger asChild>
        <Button variant="play" size="sm">
          <Plus className="size-4" />
          Tạo instance
        </Button>
      </DialogTrigger>

      <DialogContent>
        <DialogHeader>
          <DialogTitle>Tạo instance</DialogTitle>
          <DialogDescription>
            Mỗi instance có một thư mục riêng trong thư mục dữ liệu của PhantomX.
          </DialogDescription>
        </DialogHeader>

        <div className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="instance-name">Tên instance</Label>
            <Input
              id="instance-name"
              value={name}
              autoFocus
              placeholder="Survival 1.21"
              onChange={(e) => setName(e.target.value)}
            />
            {nameError && <p className="text-xs text-rose-300">{nameError}</p>}
          </div>

          <div className="grid gap-1.5">
            <div className="flex items-center justify-between">
              <Label htmlFor="instance-version">Phiên bản Minecraft</Label>
              <label className="flex items-center gap-2 text-[11px] text-muted normal-case">
                <Switch
                  checked={snapshots}
                  onCheckedChange={(v) => setSnapshots(v)}
                  aria-label="Hiển thị snapshot"
                />
                Snapshots
              </label>
            </div>
            <Select value={version} onValueChange={setVersion} disabled={versionsLoading}>
              <SelectTrigger id="instance-version">
                <SelectValue
                  placeholder={versionsLoading ? 'Đang tải phiên bản…' : 'Chọn phiên bản'}
                />
              </SelectTrigger>
              <SelectContent>
                {versions.map((v) => (
                  <SelectItem key={v.id} value={v.id}>
                    {v.id}
                    {v.type !== 'release' ? ` · ${v.type}` : ''}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="instance-loader">Mod loader</Label>
              <Select
                value={loader}
                onValueChange={(v) => setLoader(v as LoaderName)}
              >
                <SelectTrigger id="instance-loader">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {LOADERS.map((l) => (
                    <SelectItem key={l.id} value={l.id}>
                      {l.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="grid gap-1.5">
              <Label htmlFor="loader-version">
                Bản build của loader{needsExplicitLoader ? ' *' : ''}
              </Label>
              {loader === 'vanilla' ? (
                <Input id="loader-version" value="—" disabled />
              ) : freeTextLoader ? (
                <Input
                  id="loader-version"
                  value={loaderVersion === AUTO ? '' : loaderVersion}
                  placeholder={needsExplicitLoader ? '21.1.72' : 'Mới nhất'}
                  onChange={(e) => setLoaderVersion(e.target.value || AUTO)}
                />
              ) : (
                <Select
                  value={loaderVersion}
                  onValueChange={setLoaderVersion}
                  disabled={loaderBusy}
                >
                  <SelectTrigger id="loader-version">
                    <SelectValue placeholder={loaderBusy ? 'Đang tải…' : 'Mới nhất'} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={AUTO}>Mới nhất / tự động</SelectItem>
                    {loaderList.map((v) => (
                      <SelectItem key={v} value={v}>
                        {v}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>
          </div>

          {needsExplicitLoader && (
            <p className="text-xs text-amber-300/80">
              Hãy nhập số build cụ thể của NeoForge. Trình cài đặt không thể tự chọn phiên bản.
            </p>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Hủy
          </Button>
          <Button variant="play" disabled={!canSubmit} onClick={() => void submit()}>
            {submitting && <Loader2 className="size-4 animate-spin" />}
            Tạo và cài đặt
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
