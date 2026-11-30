import { useState } from 'react'
import { Loader2, Trash2 } from 'lucide-react'
import type { Application } from '@/hooks/use-application'
import { FormSheet } from '@/components/form-sheet'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
export function CatalogReset({ app }: { app: Application }) {
  const [open, setOpen] = useState(false)
  const [confirmation, setConfirmation] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const disabled = app.busy || !!app.pending || !app.state?.projects.length
  return (
    <>
      <Button
        variant="outline"
        disabled={disabled}
        onClick={() => {
          setConfirmation('')
          setOpen(true)
        }}
      >
        <Trash2 /> Remove all projects
      </Button>
      <FormSheet
        open={open}
        onOpenChange={setOpen}
        title="Remove all projects"
        description="Back up and clear the project catalog so you can fetch a fresh list from Hi10."
      >
        <form
          className="space-y-5"
          onSubmit={async (event) => {
            event.preventDefault()
            if (confirmation !== 'REMOVE PROJECTS' || disabled || submitting) return
            setSubmitting(true)
            try {
              if (
                await app.action(
                  '/api/library/catalog/reset',
                  { confirm: confirmation },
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
            before clearing the list. Automatic work stays paused.
          </p>
          <ol className="list-inside list-decimal space-y-2 text-sm text-muted-foreground">
            <li>Remove the project catalog.</li>
            <li>Use Refresh projects to pull the current list from Hi10.</li>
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
