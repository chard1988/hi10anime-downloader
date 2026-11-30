import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ColumnDef, RowSelectionState } from '@tanstack/react-table'
import {
  CheckCheck,
  FolderSearch,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Square,
  Wrench,
} from 'lucide-react'
import { api, bytes, errorText } from '@/lib/api'
import type { Application } from '@/hooks/use-application'
import { toast } from '@/components/ui/toast'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { TableCell, TableRow } from '@/components/ui/table'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { FormSheet } from '@/components/form-sheet'
import { DataTable } from '@/components/data-table'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { SearchCombobox } from '@/components/search-combobox'

type Result = {
  id: string
  project: string
  filename: string
  outcome: string
  reason: string
  path?: string
  paths: string[]
  fingerprint?: number[]
  evidence?: { sha256: string }
  identity_approval_required?: boolean
  approval?: boolean
}
type Job = {
  id: string
  revision: number
  state: string
  mode: string
  discovered: number
  matched: number
  message: string
  counts: Record<string, number>
  backup_id?: string
  bytes_read: number
  bytes_to_read?: number
  backup_estimate_bytes?: number
  planned_backup_id?: string
  automatic_work_held?: boolean
}
type Results = { rows: Result[]; total: number }
const active = new Set(['queued', 'discovering', 'matching', 'verifying', 'applying'])
const label = (value: string) => value.replaceAll('_', ' ')

export function LibraryTools({ app, projectIds }: { app: Application; projectIds: string[] }) {
  const [open, setOpen] = useState(false),
    [job, setJob] = useState<Job | null>(null)
  const [results, setResults] = useState<Results>({ rows: [], total: 0 })
  const [selection, setSelection] = useState<RowSelectionState>({})
  const [pending, setPending] = useState(false),
    [failure, setFailure] = useState('')
  const [confirmedRoot, setConfirmedRoot] = useState(false),
    [subtree, setSubtree] = useState('')
  const [page, setPage] = useState(0),
    [size, setSize] = useState(25)
  const [search, setSearch] = useState(''),
    [outcome, setOutcome] = useState('all')
  const [hashRate, setHashRate] = useState('25'),
    [acceptOpen, setAcceptOpen] = useState(false)
  const [rebuildOpen, setRebuildOpen] = useState(false),
    [rebuildConfirm, setRebuildConfirm] = useState('')
  const [aliasSource, setAliasSource] = useState(''),
    [aliasTarget, setAliasTarget] = useState('')
  const controller = useRef<AbortController | null>(null)
  const running = !!job && active.has(job.state)
  const review = !!job && ['awaiting_review', 'ready_to_apply'].includes(job.state)
  const chosen = results.rows.filter((row) => selection[row.id])
  const refresh = useCallback(async () => {
    controller.current?.abort()
    const request = new AbortController()
    controller.current = request
    try {
      const status = await api<{ job: Job | null }>(
        '/api/library/reconcile/status',
        undefined,
        request.signal,
      )
      if (request.signal.aborted) return
      setJob(status.job)
      if (status.job) {
        const query = new URLSearchParams({
          job_id: status.job.id,
          page: String(page),
          size: String(size),
          search,
          outcome,
        })
        const rows = await api<Results>(
          '/api/library/reconcile/results?' + query,
          undefined,
          request.signal,
        )
        if (!request.signal.aborted) setResults(rows)
      }
      setFailure('')
    } catch (error) {
      if (!request.signal.aborted) setFailure(errorText(error))
    }
  }, [page, size, search, outcome])
  useEffect(() => {
    if (!open) return
    void refresh()
    const interval = setInterval(() => {
      if (!document.hidden) void refresh()
    }, 2000)
    return () => {
      clearInterval(interval)
      controller.current?.abort()
    }
  }, [open, refresh])
  async function action(path: string, values: Record<string, unknown> = {}) {
    if (pending) return false
    setPending(true)
    try {
      await api(path, { job_id: job?.id, revision: job?.revision, ...values })
      setSelection({})
      await refresh()
      await app.refresh(true)
      toast.add({ title: 'Library operation updated', description: 'Your videos remain in place.' })
      return true
    } catch (error) {
      toast.add({
        title: 'Library operation needs attention',
        description: errorText(error),
        type: 'error',
      })
      return false
    } finally {
      setPending(false)
    }
  }
  const columns = useMemo<ColumnDef<Result>[]>(
    () => [
      {
        id: 'select',
        header: ({ table }) => (
          <Checkbox
            aria-label="Select review rows on this page"
            checked={table.getIsAllPageRowsSelected()}
            onCheckedChange={(value) => table.toggleAllPageRowsSelected(!!value)}
          />
        ),
        cell: ({ row }) => (
          <Checkbox
            aria-label={`Select ${row.original.filename}`}
            checked={row.getIsSelected()}
            onCheckedChange={(value) => row.toggleSelected(!!value)}
          />
        ),
      },
      {
        accessorKey: 'filename',
        header: 'Local match',
        cell: ({ row }) => (
          <div className="max-w-md whitespace-normal break-words">
            <p className="font-medium">{row.original.filename}</p>
            <p className="text-xs text-muted-foreground">{row.original.project}</p>
          </div>
        ),
      },
      {
        accessorKey: 'outcome',
        header: 'Evidence',
        cell: ({ row }) => (
          <Badge variant="outline" className="whitespace-normal">
            {label(row.original.outcome)}
          </Badge>
        ),
      },
      {
        id: 'reason',
        header: 'Details',
        cell: ({ row }) => (
          <div className="max-w-sm whitespace-normal text-xs">
            <p>{row.original.reason}</p>
            <p className="mt-1 break-all text-muted-foreground">
              {row.original.path || 'No confirmed local path'}
            </p>
            {(row.original.outcome === 'ambiguous' ||
              (row.original.identity_approval_required && !row.original.approval)) && (
              <SearchCombobox
                label="Assign an inventoried path"
                value=""
                options={row.original.paths.map((path) => ({ value: path, label: path }))}
                onChange={(path) =>
                  void action('/api/library/reconcile/resolve', {
                    ids: [row.original.id],
                    action: 'assign',
                    path,
                  })
                }
              />
            )}
          </div>
        ),
      },
    ],
    [job?.revision, pending],
  )
  const verified =
    (job?.counts.recorded_complete || 0) +
    (job?.counts.verified_complete || 0) +
    (job?.counts.owner_accepted || 0)
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        <Wrench />
        Library tools
      </Button>
      <FormSheet
        open={open}
        onOpenChange={setOpen}
        wide
        title="Reconcile existing downloads"
        description="Discover your existing files, review completion evidence, then apply. No videos are moved or deleted."
      >
        <div className="space-y-6 pt-5">
          {app.state?.library_automatic_hold && !job && (
            <p className="text-sm text-muted-foreground">
              Automatic monitoring and scheduled starts are held for this first reconciliation. Your
              settings are retained. Resume automatic work explicitly after reviewing the result.
            </p>
          )}
          <div className="grid grid-cols-3 gap-3">
            {[
              ['Local files', job?.discovered || 0],
              ['Satisfied items', verified],
              ['Needs verification', job?.counts.needs_verification || 0],
            ].map(([title, value]) => (
              <Card key={title}>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground">{title}</CardTitle>
                </CardHeader>
                <CardContent className="text-xl font-semibold">{value}</CardContent>
              </Card>
            ))}
          </div>
          <div className="space-y-3 rounded-lg border p-4">
            <Label htmlFor="library-subtree">Relative subfolder (blank for all downloads)</Label>
            <Input
              id="library-subtree"
              value={subtree}
              onChange={(event) => setSubtree(event.target.value)}
              disabled={running}
              placeholder="Example: Amagami SS Plus"
            />
            <Label className="flex items-start gap-3">
              <Checkbox
                checked={confirmedRoot}
                onCheckedChange={(value) => setConfirmedRoot(!!value)}
                disabled={running}
              />
              <span>
                I confirm /downloads contains my existing library and is mounted correctly.
              </span>
            </Label>
            <p className="text-xs text-muted-foreground">
              {projectIds.length
                ? `${projectIds.length} selected projects`
                : 'All scanned projects'}
              . Discovery reads file metadata, not the contents of your video collection.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                disabled={!confirmedRoot || running || pending || app.busy}
                onClick={() =>
                  void action('/api/library/reconcile/start', {
                    confirm_root: true,
                    subtree,
                    ...(projectIds.length ? { project_ids: projectIds } : {}),
                  })
                }
              >
                <FolderSearch />
                Discover and match
              </Button>
              <Button
                variant="outline"
                disabled={running || pending || app.busy}
                onClick={() => setRebuildOpen(true)}
              >
                <RotateCcw />
                Rebuild project catalog
              </Button>
            </div>
          </div>
          {failure && (
            <p role="status" className="text-sm text-destructive">
              {failure}
            </p>
          )}
          {job && (
            <div
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-muted p-4"
              role="status"
            >
              <div className="space-y-1">
                <p className="flex items-center gap-2 text-sm font-medium">
                  {running && <Loader2 className="size-4 animate-spin" />}
                  {label(job.state)}
                </p>
                <p className="text-xs text-muted-foreground">{job.message}</p>
                {job.bytes_to_read ? (
                  <p className="text-xs">
                    {bytes(job.bytes_read)} / {bytes(job.bytes_to_read)} read
                  </p>
                ) : null}
                {job.backup_id && <p className="text-xs">Backup: {job.backup_id}</p>}
                {job.automatic_work_held && (
                  <div className="space-y-2">
                    <p className="text-xs">
                      Automatic monitoring and scheduled starts are held. Existing settings and
                      schedule are retained.
                    </p>
                    <Button
                      variant="outline"
                      disabled={running || pending || app.busy}
                      onClick={() => void action('/api/library/reconcile/resume-automatic')}
                    >
                      Resume automatic work
                    </Button>
                  </div>
                )}
                {['interrupted', 'cancelled', 'failed'].includes(job.state) && (
                  <Button
                    variant="outline"
                    disabled={pending || app.busy}
                    onClick={() => void action('/api/library/reconcile/start', { mode: 'resume' })}
                  >
                    <RotateCcw />
                    Restart interrupted job
                  </Button>
                )}
              </div>
              {running && (
                <Button
                  variant="outline"
                  disabled={pending}
                  onClick={() => void action('/api/library/reconcile/cancel')}
                >
                  <Square />
                  Cancel
                </Button>
              )}
            </div>
          )}
          {job && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  aria-label="Search reconciliation results"
                  className="min-w-40 flex-1"
                  placeholder="Search files or projects…"
                  value={search}
                  onChange={(event) => {
                    setSearch(event.target.value)
                    setPage(0)
                  }}
                />
                <SearchCombobox
                  label="Evidence filter"
                  value={outcome}
                  onChange={(value) => {
                    setOutcome(value)
                    setPage(0)
                  }}
                  options={[
                    'all',
                    'recorded_complete',
                    'verified_complete',
                    'owner_accepted',
                    'needs_verification',
                    'ambiguous',
                    'incomplete',
                    'missing',
                    'unmatched',
                  ].map((value) => ({ value, label: label(value) }))}
                />
              </div>
              <DataTable
                data={results.rows}
                columns={columns}
                selection={selection}
                onSelectionChange={setSelection}
                renderExpanded={(row) => (
                  <TableRow>
                    <TableCell colSpan={4}>
                      <Collapsible className="px-3 pb-2">
                        <CollapsibleTrigger render={<Button variant="ghost" size="sm" />}>
                          Evidence details
                        </CollapsibleTrigger>
                        <CollapsibleContent className="space-y-1 py-2 text-xs text-muted-foreground">
                          <p className="break-all">Relative path: {row.path || 'Not assigned'}</p>
                          <p>Recorded size: {bytes(row.fingerprint?.[2] || 0)}</p>
                          <p className="break-all">
                            Trusted SHA256:{' '}
                            {row.evidence?.sha256 ||
                              'Unavailable. No completeness claim can be made from a newly computed hash.'}
                          </p>
                          <p>{row.reason}</p>
                        </CollapsibleContent>
                      </Collapsible>
                    </TableCell>
                  </TableRow>
                )}
                manual={{
                  page,
                  size,
                  pages: Math.max(1, Math.ceil(results.total / size)),
                  total: results.total,
                  onPage: setPage,
                  onSize: (value) => {
                    setSize(value)
                    setPage(0)
                  },
                }}
                empty="No results for this filter. Discovery must finish before you apply."
              />
              <div className="space-y-3 rounded-lg border p-4">
                <p className="text-sm font-medium">{chosen.length} rows selected on this page</p>
                <p className="text-xs text-muted-foreground">
                  Before apply, private metadata is backed up to /config/library-backups/
                  {job.planned_backup_id || 'a unique backup folder'}. Estimated appdata size:{' '}
                  {bytes(job.backup_estimate_bytes || 0)}, plus the manifest and applicable
                  receipts. Videos are not copied.
                </p>
                <div className="flex items-end gap-3">
                  <div className="space-y-2">
                    <Label htmlFor="hash-rate">Verification read limit (MiB/s)</Label>
                    <Input
                      id="hash-rate"
                      type="number"
                      min="1"
                      max="250"
                      value={hashRate}
                      onChange={(event) => setHashRate(event.target.value)}
                    />
                  </div>
                  <Button
                    variant="outline"
                    disabled={
                      !review ||
                      pending ||
                      !chosen.length ||
                      chosen.some(
                        (row) =>
                          !row.evidence ||
                          ![
                            'needs_verification',
                            'recorded_complete',
                            'verified_complete',
                          ].includes(row.outcome),
                      )
                    }
                    onClick={() =>
                      void action('/api/library/reconcile/start', {
                        mode: 'verify_selected',
                        ids: chosen.map((row) => row.id),
                        hash_rate_mib: Number(hashRate),
                      })
                    }
                  >
                    <ShieldCheck />
                    Verify selected
                  </Button>
                </div>
                {job.mode === 'rebuild' && job.state !== 'complete' && !running && (
                  <Button
                    variant="outline"
                    disabled={pending}
                    onClick={() => void action('/api/library/rebuild/discard')}
                  >
                    Discard staged catalog
                  </Button>
                )}
                <p className="text-xs text-muted-foreground">
                  Selected verification reads up to{' '}
                  {bytes(chosen.reduce((sum, row) => sum + (row.fingerprint?.[2] || 0), 0))}. A new
                  checksum without a trusted original cannot prove a download completed.
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    disabled={
                      !review ||
                      pending ||
                      !chosen.length ||
                      chosen.some((row) => row.outcome !== 'needs_verification' || row.evidence)
                    }
                    onClick={() => setAcceptOpen(true)}
                  >
                    Accept existing files…
                  </Button>
                  <Button
                    disabled={!review || pending || app.busy}
                    onClick={() =>
                      void action(
                        job.mode === 'rebuild'
                          ? '/api/library/rebuild/commit'
                          : '/api/library/reconcile/apply',
                        { confirm: true },
                      )
                    }
                  >
                    <CheckCheck />
                    Back up and apply reviewed results
                  </Button>
                </div>
              </div>
              <div className="space-y-3 rounded-lg border p-4">
                <p className="text-sm font-medium">Project title alias</p>
                <p className="text-xs text-muted-foreground">
                  Select exactly one result to map differing title labels within that project.
                  Specials and seasons remain separate. Saving an alias requires a fresh discovery
                  preview.
                </p>
                <Input
                  aria-label="Original title label"
                  placeholder="Aoi Bungaku Series"
                  value={aliasSource}
                  onChange={(event) => setAliasSource(event.target.value)}
                />
                <Input
                  aria-label="Canonical title label"
                  placeholder="Aoi Bungaku"
                  value={aliasTarget}
                  onChange={(event) => setAliasTarget(event.target.value)}
                />
                <Button
                  variant="outline"
                  disabled={
                    !review ||
                    pending ||
                    chosen.length !== 1 ||
                    !aliasSource.trim() ||
                    !aliasTarget.trim()
                  }
                  onClick={() =>
                    void action('/api/library/reconcile/resolve', {
                      ids: [chosen[0].id],
                      action: 'alias',
                      source: aliasSource,
                      target: aliasTarget,
                    })
                  }
                >
                  Save project alias
                </Button>
              </div>
            </>
          )}
        </div>
      </FormSheet>
      <FormSheet
        open={acceptOpen}
        onOpenChange={setAcceptOpen}
        title="Accept unverified existing files?"
        description="This is your explicit acceptance, not proof that these files finished downloading. Known partial files cannot be accepted."
      >
        <div className="space-y-4 pt-4">
          <ul className="space-y-2 text-sm">
            {chosen.map((row) => (
              <li className="break-all" key={row.id}>
                {row.path}
              </li>
            ))}
          </ul>
          <Button
            disabled={pending || !chosen.length}
            onClick={async () => {
              if (
                await action('/api/library/reconcile/resolve', {
                  ids: chosen.map((row) => row.id),
                  action: 'accept_existing',
                  confirm_unverified: true,
                })
              )
                setAcceptOpen(false)
            }}
          >
            Accept these files as owner
          </Button>
        </div>
      </FormSheet>
      <FormSheet
        open={rebuildOpen}
        onOpenChange={setRebuildOpen}
        title="Stage a fresh project catalog"
        description="Your active projects, videos, manifest and settings remain in place while fresh pages are scanned. Nothing switches until you review and apply the staged result."
      >
        <div className="space-y-4 pt-4">
          <p className="text-sm">
            This scans every included project and requires a working Hi10 session. Monitoring and
            scheduled starts wait during maintenance. A private metadata backup is made before
            activation.
          </p>
          <Label htmlFor="rebuild-confirm">Type REBUILD to stage a fresh catalog</Label>
          <Input
            id="rebuild-confirm"
            value={rebuildConfirm}
            onChange={(event) => setRebuildConfirm(event.target.value)}
          />
          <Button
            disabled={rebuildConfirm !== 'REBUILD' || !confirmedRoot || pending || running}
            onClick={async () => {
              if (await action('/api/library/rebuild/start', { confirm_root: true, confirm: true }))
                setRebuildOpen(false)
            }}
          >
            Stage rebuild
          </Button>
        </div>
      </FormSheet>
    </>
  )
}
