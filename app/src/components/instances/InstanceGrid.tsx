import { useState } from 'react'
import { ChevronLeft, ChevronRight, LayoutGrid, Loader2, PanelsTopLeft } from 'lucide-react'

import { CreateInstanceDialog } from '@/components/instances/CreateInstanceDialog'
import { InstanceCard } from '@/components/instances/InstanceCard'
import { ModManagerDialog } from '@/components/instances/ModManagerDialog'
import { Button } from '@/components/ui/button'
import { useAppStore } from '@/store/app-store'

export function InstanceGrid() {
  const instances = useAppStore((s) => s.instances)
  const loading = useAppStore((s) => s.instancesLoading)
  const [grid, setGrid] = useState(false)
  const selected = useAppStore((s) => s.selectedInstance)
  const setSelected = useAppStore((s) => s.selectInstance)
  const recent = instances.reduce((best, item) => item.last_played > best.last_played ? item : best, instances[0])
  const current = instances.find(i => i.name === selected) ?? recent
  const index = instances.indexOf(current)
  const move = (delta: number) => setSelected(instances[(index + delta + instances.length) % instances.length].name)

  if (!instances.length) {
    return (
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-8">
        <div className="mt-auto max-w-md space-y-4 pb-5 text-shadow-lg">
          {loading ? <Loader2 className="size-6 animate-spin" /> : <>
            <h2 className="text-4xl font-semibold tracking-tight">Chào mừng bạn đến với PhantomX</h2>
            <p className="text-sm text-white/90">Tạo instance đầu tiên để chọn phiên bản Minecraft và bắt đầu chơi.</p>
            <CreateInstanceDialog />
          </>}
        </div>
      </div>
    )
  }

  return (
    <>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-6">
        <div className={grid && instances.length > 1 ? '' : 'mt-auto max-w-[560px] pb-2'}>
          <div className="mb-3 flex items-center gap-2">
            <h2 className="mr-auto text-lg font-semibold tracking-tight text-shadow-lg">
              {grid ? `Thư viện (${instances.length})` : current === recent && current.last_played ? 'Chơi gần đây' : 'Instance của bạn'}
            </h2>
            {instances.length > 1 && <div className="glass-card flex items-center rounded-xl border p-1">
              {!grid && <>
                <Button size="icon-sm" variant="ghost" aria-label="Instance trước" onClick={() => move(-1)}><ChevronLeft /></Button>
                <span className="px-1 text-xs tabular-nums">{index + 1} / {instances.length}</span>
                <Button size="icon-sm" variant="ghost" aria-label="Instance tiếp theo" onClick={() => move(1)}><ChevronRight /></Button>
              </>}
              <Button size="sm" variant="ghost" onClick={() => setGrid(!grid)}>
                {grid ? <><PanelsTopLeft /> Chơi nhanh</> : <><LayoutGrid /> Tất cả</>}
              </Button>
            </div>}
          </div>
          <div className={grid && instances.length > 1 ? 'grid grid-cols-2 gap-4 xl:grid-cols-3' : ''}>
            {(grid ? instances : [current]).map((instance, i) => (
              <InstanceCard key={instance.name} instance={instance} index={i} featured={!grid || instances.length === 1} />
            ))}
          </div>
        </div>
      </div>
      {/* Single global Mod Manager dialog, driven by the Zustand store */}
      <ModManagerDialog />
    </>
  )
}
