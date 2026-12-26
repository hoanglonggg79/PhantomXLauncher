import { AlertTriangle, Loader2, RefreshCw, Zap, Terminal } from 'lucide-react'
import { motion } from 'framer-motion'

import { Button } from '@/components/ui/button'
import { useAppStore } from '@/store/app-store'

export function ConnectionGate() {
  const connection = useAppStore((s) => s.connection)
  const error = useAppStore((s) => s.connectionError)
  const connect = useAppStore((s) => s.connect)
  const startupStep = useAppStore((s) => s.startupStep)
  const startupProgress = useAppStore((s) => s.startupProgress)
  const appVersion = useAppStore((s) => s.info?.app_version)

  return (
    <div className="relative grid size-full place-items-center overflow-hidden px-6">
      <motion.div
        initial={{ opacity: 0, scale: 0.96 }}
        animate={{ opacity: 1, scale: 1 }}
        exit={{ opacity: 0, scale: 0.98 }}
        transition={{ duration: 0.3 }}
        className="glass-card relative z-10 flex w-full max-w-md flex-col items-center gap-6 rounded-3xl border p-8 text-center"
      >
        <div className="grid size-14 place-items-center rounded-2xl bg-accent text-void-deep">
          <Zap className="size-7 fill-current" />
        </div>

        {connection === 'connecting' ? (
          <div className="flex w-full flex-col items-center gap-4">
            <div>
              <div className="flex items-center justify-center gap-2">
                <span className="text-xs font-mono tracking-widest text-accent uppercase">
                  PhantomX · v{appVersion ?? '1.3.0'}
                </span>
              </div>
              <h1 className="mt-1 text-xl font-bold tracking-tight text-white drop-shadow-sm">
                Đang khởi động launcher
              </h1>
            </div>

            <div className="w-full space-y-2">
              <div className="relative h-1 w-full overflow-hidden rounded-full bg-white/10">
                <motion.div
                  className="h-full rounded-full bg-accent"
                  initial={{ width: '10%' }}
                  animate={{ width: `${Math.max(10, Math.min(100, startupProgress))}%` }}
                  transition={{ ease: 'easeOut', duration: 0.25 }}
                />
              </div>

              <div className="flex items-center justify-between text-[11px] font-mono text-muted">
                <span className="flex items-center gap-1.5 truncate text-left text-neutral-300">
                  <Terminal className="size-3 text-accent shrink-0" />
                  <span className="truncate">{startupStep || 'Đang khởi tạo các module...'}</span>
                </span>
                <span className="shrink-0 font-semibold text-accent">{startupProgress}%</span>
              </div>
            </div>

            <div className="flex items-center gap-2 text-xs text-muted/80">
              <Loader2 className="size-3 animate-spin text-accent" />
              <span>Chuẩn bị không gian chơi Minecraft của bạn...</span>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-center justify-center gap-2 text-rose-400">
              <AlertTriangle className="size-5" />
              <h1 className="text-base font-semibold">Không thể kết nối lõi Sidecar</h1>
            </div>
            <p data-selectable className="text-xs break-words text-muted">
              {error || 'Sidecar không phản hồi tín hiệu bắt tay trong thời gian quy định.'}
            </p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void connect(true)}
              className="border-white/15 hover:border-accent hover:text-accent"
            >
              <RefreshCw className="size-4" />
              Thử kết nối lại
            </Button>
          </div>
        )}
      </motion.div>
    </div>
  )
}
