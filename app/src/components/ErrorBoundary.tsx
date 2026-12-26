import { Component, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'

import { Button } from '@/components/ui/button'

interface ErrorBoundaryProps {
  children: ReactNode
  title?: string
}

interface ErrorBoundaryState {
  error: Error | null
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error }
  }

  componentDidCatch(error: Error) {
    console.error('Lazy module failed to load:', error)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="m-auto grid max-w-sm place-items-center gap-4 p-6 text-center" role="alert">
        <div className="flex size-12 items-center justify-center rounded-2xl bg-rose-400/15 text-rose-300">
          <AlertTriangle className="size-6" />
        </div>
        <div>
          <h2 className="text-sm font-semibold text-ink">
            {this.props.title ?? 'Không tải được module'}
          </h2>
          <p className="mt-1 text-xs text-muted">
            Dữ liệu trong launcher không bị mất. Hãy tải lại giao diện để thử tiếp.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => window.location.reload()}
        >
          <RefreshCw /> Tải lại giao diện
        </Button>
      </div>
    )
  }
}
