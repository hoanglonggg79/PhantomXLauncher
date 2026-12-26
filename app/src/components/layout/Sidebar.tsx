import { motion } from 'framer-motion'
import { House, Info, Settings2, ShoppingBag, Zap } from 'lucide-react'

import { cn } from '@/lib/utils'
import { useAppStore, type Screen } from '@/store/app-store'

const NAV: { id: Screen; label: string; icon: typeof House }[] = [
  { id: 'instances', label: 'Trang chủ', icon: House },
  { id: 'marketplace', label: 'Chợ mod', icon: ShoppingBag },
  { id: 'settings', label: 'Cài đặt', icon: Settings2 },
  { id: 'about', label: 'Giới thiệu', icon: Info },
]

export function Sidebar() {
  const screen = useAppStore((s) => s.screen)
  const setScreen = useAppStore((s) => s.setScreen)
  const connection = useAppStore((s) => s.connection)
  const version = useAppStore((s) => s.info?.app_version)
  const running = useAppStore((s) => s.instances.filter((i) => i.running).length)

  return (
    <aside className="glass-rail relative flex w-48 shrink-0 flex-col border-r border-white/10 max-lg:w-44">
      <div className="flex items-center gap-3 px-5 py-6">
        <div className="grid size-9 place-items-center rounded-xl bg-accent text-void-deep">
          <Zap className="size-5 fill-current" />
        </div>
        <div className="leading-tight">
          <div className="text-base font-bold tracking-tight">PhantomX</div>
          <div className="text-[10px] tracking-[0.18em] text-muted uppercase">Launcher</div>
        </div>
      </div>

      <nav className="mt-4 flex flex-col gap-2 px-3">
        {NAV.map(({ id, label, icon: Icon }) => {
          const active = screen === id
          return (
            <button
              key={id}
              aria-current={active ? 'page' : undefined}
              onClick={() => setScreen(id)}
              className={cn(
                'relative flex items-center gap-3 rounded-xl px-3 py-3 text-sm transition-colors',
                active ? 'text-ink' : 'text-muted hover:bg-white/[0.05] hover:text-ink'
              )}
            >
              {active && (
                <motion.span
                  layoutId="nav-active"
                  transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                  className="absolute inset-0 rounded-xl bg-accent/15"
                />
              )}
              <Icon className={cn('relative size-4', active && 'text-accent')} />
              <span className="relative font-medium">{label}</span>
              {id === 'instances' && running > 0 && (
                <span className="relative ml-auto rounded-md bg-accent/15 px-1.5 text-[10px] font-semibold text-accent">
                  {running}
                </span>
              )}
            </button>
          )
        })}
      </nav>

      <div className="mt-auto px-6 pb-6 text-xs text-muted">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              'size-1.5 rounded-full',
              connection === 'ready'
                ? 'bg-accent'
                : connection === 'connecting'
                  ? 'bg-amber-400'
                  : 'bg-rose-500'
            )}
          />
          <span>
            {connection === 'ready' ? 'Sẵn sàng' : connection}
          </span>
        </div>
        {version && <div className="mt-1 text-[11px] opacity-80">PhantomX v{version}</div>}
      </div>
    </aside>
  )
}
