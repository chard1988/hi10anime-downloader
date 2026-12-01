import { useState } from 'react'
import { ChevronDown, Loader2, Trash2 } from 'lucide-react'
import type { Application } from '@/hooks/use-application'
import { FormSheet } from '@/components/form-sheet'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from '@/components/ui/dropdown-menu'
export function CatalogReset({
  app,
  projectIds = [],
}: {
  app: Application
  projectIds?: string[]
}) {
  const [open, setOpen] = useState(false)
  const [confirmation, setConfirmation] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [targets, setTargets] = useState<string[] | null>(null)
  const disabled = app.busy || !!app.pending || !app.state?.projects.length
  const selected = targets !== null
  const names = app.state?.projects.filter((p) => targets?.includes(p.id)) || []
  const review = (ids: string[] | null) => {
    setTargets(ids)
    setConfirmation('')
    setOpen(true)
  }
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="outline" disabled={disabled} />}>
          <Trash2 /> Remove Projects <ChevronDown />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-44">
          <DropdownMenuItem onClick={() => review(null)}>Remove all</DropdownMenuItem>
          <DropdownMenuItem disabled={!projectIds.length} onClick={() => review([...projectIds])}>
            Remove selected
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <FormSheet
        open={open}
        onOpenChange={setOpen}
        title={selected ? 'Remove selected projects' : 'Remove all projects'}
        description={
          selected
            ? `Back up and remove ${targets.length} selected projects from the catalog.`
            : 'Back up and clear the project catalog so you can fetch a fresh list from Hi10.'
        }
      >
        <form
          className="space-y-5"
          onSubmit={async (event) => {
            event.preventDefault()
            if (
              confirmation !== 'REMOVE PROJECTS' ||
              disabled ||
              submitting ||
              (selected && !targets.length)
            )
              return
            setSubmitting(true)
            try {
              if (
                await app.action(
                  '/api/library/catalog/reset',
                  { confirm: confirmation, ...(selected ? { ids: targets } : {}) },
                  'Backing up and removing projects',
                )
              )
                setOpen(false)
            } finally {
              setSubmitting(false)
            }
          }}
        >
          <p className="text-sm text-muted-foreground">
            Downloaded videos, completion records, session, preferences, exclusions, monitoring
            settings and download history are preserved. The app creates a private metadata backup
            before removing catalog entries. Automatic work stays paused.
          </p>
          {selected && (
            <div className="space-y-2">
              <p className="text-sm font-medium">{targets.length} projects selected for removal</p>
              <ul className="max-h-48 list-inside list-disc overflow-y-auto text-sm text-muted-foreground">
                {names.map((p) => (
                  <li key={p.id}>{p.title}</li>
                ))}
              </ul>
              <p className="text-sm text-muted-foreground">
                Unselected projects keep their existing scan results.
              </p>
            </div>
          )}
          <ol className="list-inside list-decimal space-y-2 text-sm text-muted-foreground">
            <li>Remove {selected ? 'the selected catalog entries' : 'the project catalog'}.</li>
            <li>
              Use Refresh projects to pull the current list from Hi10. Removed projects can appear
              again if still listed.
            </li>
            <li>Scan the fresh pages, then use Library tools to review existing downloads.</li>
          </ol>
          <div className="space-y-2">
            <Label htmlFor="catalog-reset-confirmation">Type REMOVE PROJECTS to confirm</Label>
            <Input
              id="catalog-reset-confirmation"
              autoComplete="off"
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
            />
          </div>
          <Button
            type="submit"
            variant="destructive"
            disabled={disabled || submitting || confirmation !== 'REMOVE PROJECTS'}
          >
            {submitting ? <Loader2 className="animate-spin" /> : <Trash2 />} Back up and remove
            projects
          </Button>
        </form>
      </FormSheet>
    </>
  )
}
