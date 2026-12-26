import { lazy, Suspense, useEffect, type CSSProperties } from 'react'
import { Loader2 } from 'lucide-react'

import { ConnectionGate } from '@/components/ConnectionGate'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { TaskConsole } from '@/components/console/TaskConsole'
import { ReportBugDialog } from '@/components/feedback/ReportBugDialog'
import { CreateInstanceDialog } from '@/components/instances/CreateInstanceDialog'
import { InstanceGrid } from '@/components/instances/InstanceGrid'
import { DynamicBackground } from '@/components/layout/DynamicBackground'
import { Header } from '@/components/layout/Header'
import { Sidebar } from '@/components/layout/Sidebar'
import { NoticeToast } from '@/components/NoticeToast'
import { TooltipProvider } from '@/components/ui/tooltip'
import { UpdateDialog } from '@/components/update/UpdateDialog'
import { useAppStore } from '@/store/app-store'
import { useAppearance } from '@/store/appearance'

const MarketplaceView = lazy(() => import('@/components/marketplace/MarketplaceView').then(m => ({ default: m.MarketplaceView })))
const SettingsPanel = lazy(() => import('@/components/settings/SettingsPanel').then(m => ({ default: m.SettingsPanel })))
const AboutPanel = lazy(() => import('@/components/about/AboutPanel').then(m => ({ default: m.AboutPanel })))
const RepairDialog = lazy(() => import('@/components/instances/RepairDialog').then(m => ({ default: m.RepairDialog })))

export default function App() {
  const connection = useAppStore((s) => s.connection)
  const screen = useAppStore((s) => s.screen)
  const connect = useAppStore((s) => s.connect)
  const playing = useAppStore((s) => s.instances.some(i => i.running))
  const { opacity, blur, economy, reduceInGame } = useAppearance()
  const reduce = economy || (playing && reduceInGame)

  useEffect(() => {
    void connect()
  }, [connect])

  return (
    <TooltipProvider delayDuration={300}>
      <div
        className="relative isolate flex h-full overflow-hidden bg-void"
        data-screen={screen}
        style={{
          '--panel-alpha': opacity / 100,
          '--glass-filter': reduce || !blur ? 'none' : `blur(${blur}px)`,
        } as CSSProperties}
      >
        <DynamicBackground reduce={reduce} />
        {connection === 'ready' ? <Workspace /> : <ConnectionGate />}
        <NoticeToast />
      </div>
    </TooltipProvider>
  )
}

function Workspace() {
  const screen = useAppStore((s) => s.screen)
  const hasInstances = useAppStore((s) => s.instances.length > 0)
  const repairOpen = useAppStore((s) => s.repairDialogOpen)
  return (
    <>
      <Sidebar />
      <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
        <Header actions={screen === 'instances' && hasInstances ? <CreateInstanceDialog /> : null} />
        <ErrorBoundary key={screen} title="Không tải được trang này">
          <Suspense fallback={<Loader2 className="m-auto size-6 animate-spin" role="status" aria-label="Đang tải" />}>
            {screen === 'instances' && <InstanceGrid />}
            {screen === 'marketplace' && <MarketplaceView />}
            {screen === 'settings' && <SettingsPanel />}
            {screen === 'about' && <AboutPanel />}
          </Suspense>
        </ErrorBoundary>
        <TaskConsole />
      </main>
      <ReportBugDialog />
      {repairOpen && (
        <ErrorBoundary key="repair" title="Không tải được cửa sổ sửa lỗi">
          <Suspense fallback={null}><RepairDialog /></Suspense>
        </ErrorBoundary>
      )}
      <UpdateDialog />
    </>
  )
}
