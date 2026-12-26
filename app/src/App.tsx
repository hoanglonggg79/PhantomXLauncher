import { useEffect, type CSSProperties } from 'react'

import { AboutPanel } from '@/components/about/AboutPanel'
import { ConnectionGate } from '@/components/ConnectionGate'
import { TaskConsole } from '@/components/console/TaskConsole'
import { ReportBugDialog } from '@/components/feedback/ReportBugDialog'
import { CreateInstanceDialog } from '@/components/instances/CreateInstanceDialog'
import { InstanceGrid } from '@/components/instances/InstanceGrid'
import { RepairDialog } from '@/components/instances/RepairDialog'
import { DynamicBackground } from '@/components/layout/DynamicBackground'
import { Header } from '@/components/layout/Header'
import { Sidebar } from '@/components/layout/Sidebar'
import { MarketplaceView } from '@/components/marketplace/MarketplaceView'
import { NoticeToast } from '@/components/NoticeToast'
import { SettingsPanel } from '@/components/settings/SettingsPanel'
import { TooltipProvider } from '@/components/ui/tooltip'
import { UpdateDialog } from '@/components/update/UpdateDialog'
import { useAppStore } from '@/store/app-store'
import { useAppearance } from '@/store/appearance'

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
        <DynamicBackground screen={screen} reduce={reduce} />
        {connection === 'ready' ? <Workspace /> : <ConnectionGate />}
        <NoticeToast />
      </div>
    </TooltipProvider>
  )
}

function Workspace() {
  const screen = useAppStore((s) => s.screen)
  const hasInstances = useAppStore((s) => s.instances.length > 0)
  return (
    <>
      <Sidebar />
      <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
        <Header actions={screen === 'instances' && hasInstances ? <CreateInstanceDialog /> : null} />
        {screen === 'instances' && <InstanceGrid />}
        {screen === 'marketplace' && <MarketplaceView />}
        {screen === 'settings' && <SettingsPanel />}
        {screen === 'about' && <AboutPanel />}
        <TaskConsole />
      </main>
      <ReportBugDialog />
      <RepairDialog />
      <UpdateDialog />
    </>
  )
}
