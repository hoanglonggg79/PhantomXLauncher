import { useState } from 'react'
import { AlertTriangle, Loader2, Trash2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import type { Instance } from '@/lib/types'
import { useAppStore } from '@/store/app-store'

interface DeleteInstanceDialogProps {
  instance: Instance
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function DeleteInstanceDialog({
  instance,
  open,
  onOpenChange,
}: DeleteInstanceDialogProps) {
  const deleteInstance = useAppStore((s) => s.deleteInstance)
  const [deleteFiles, setDeleteFiles] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const handleDelete = async () => {
    if (submitting) return
    setSubmitting(true)
    try {
      const ok = await deleteInstance(instance.name, deleteFiles)
      if (ok) {
        onOpenChange(false)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!submitting) onOpenChange(next) }}>
      <DialogContent className="max-w-md grid-cols-1 [overflow-wrap:anywhere]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-red-400">
            <Trash2 className="size-4 text-red-400" />
            Xóa instance
          </DialogTitle>
          <DialogDescription>
            Bạn muốn xóa instance <span className="text-ink font-medium">{instance.name}</span>?
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-3 py-1">
          <div className="rounded-xl border border-red-500/20 bg-red-500/10 p-3 text-xs text-red-200/90 flex items-start gap-2.5">
            <AlertTriangle className="size-4 text-red-400 shrink-0 mt-0.5" />
            <div>
              {deleteFiles ? (
                <p>
                  <strong>Xóa dữ liệu vĩnh viễn:</strong> Toàn bộ thế giới đã lưu, shader, cấu hình và các file khác trong thư mục này sẽ bị xóa. Không thể hoàn tác.
                </p>
              ) : (
                <p>
                  Instance sẽ bị gỡ khỏi danh sách. Thế giới đã lưu và các file khác vẫn được giữ trên ổ đĩa.
                </p>
              )}
            </div>
          </div>

          <label className="flex items-start gap-2.5 cursor-pointer rounded-xl border border-white/5 bg-slate-950/60 p-3 mt-1">
            <Checkbox
              checked={deleteFiles}
              disabled={submitting}
              onCheckedChange={(c) => setDeleteFiles(c === true)}
              className="mt-0.5 border-red-400/40 data-[state=checked]:border-red-500 data-[state=checked]:bg-red-500"
            />
            <div className="flex flex-col">
              <span className="text-xs font-semibold text-red-300">
                Xóa vĩnh viễn tất cả file trên ổ đĩa
              </span>
              <span className="text-[11px] text-muted">
                Xóa toàn bộ thư mục instance ({instance.game_dir || instance.name})
              </span>
            </div>
          </label>
        </div>

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={submitting}
            onClick={() => onOpenChange(false)}
          >
            Hủy
          </Button>
          <Button
            type="button"
            variant="danger"
            size="sm"
            disabled={submitting}
            onClick={() => void handleDelete()}
          >
            {submitting && <Loader2 className="size-3.5 animate-spin" />}
            {submitting ? 'Đang xóa…' : deleteFiles ? 'Xóa vĩnh viễn' : 'Gỡ khỏi danh sách'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
