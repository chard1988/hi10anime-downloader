import { useEffect, useId, useState } from 'react'
import { Area, AreaChart, CartesianGrid, Pie, PieChart, XAxis } from 'recharts'
import {
  Download,
  Folder,
  FolderCheck,
  FolderDown,
  HardDrive,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import type { Application } from '@/hooks/use-application'
import { api, bytes, errorText } from '@/lib/api'
import { ChartContainer, ChartTooltip, ChartTooltipContent } from '@/components/ui/chart'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { SearchCombobox } from '@/components/search-combobox'

type Point = {
  at: number
  projects: number
  downloaded: number
  ready_projects: number
  ready_files: number
}
type DashboardData = {
  history: Point[]
  history_error?: string | null
  storage: { anime_bytes: number; files: number; measured_at: number } | null
  capacity: { total?: number; used?: number; free?: number; error?: string }
}
const metrics = [
  {
    key: 'projects',
    label: 'Projects in library',
    description: 'Your Hi10 collection',
    icon: Folder,
  },
  {
    key: 'downloaded',
    label: 'Downloaded projects',
    description: 'All selected files downloaded',
    icon: FolderCheck,
  },
  {
    key: 'ready_projects',
    label: 'Ready for download projects',
    description: 'Included projects with files remaining',
    icon: FolderDown,
  },
  {
    key: 'ready_files',
    label: 'Ready to download',
    description: 'Files available across scanned projects',
    icon: Download,
  },
] as const
const timeLabel = (at: number) =>
  new Date(at * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

export function ProjectDashboard({ app }: { app: Application }) {
  const state = app.state!
  const [data, setData] = useState<DashboardData | null>(null)
  const [error, setError] = useState('')
  const [days, setDays] = useState('30')
  const [refresh, setRefresh] = useState(0)
  const gradient = useId().replace(/:/g, '')
  useEffect(() => {
    const controller = new AbortController()
    api<DashboardData>('/api/dashboard', undefined, controller.signal)
      .then((result) => {
        setData(result)
        setError('')
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorText(failure))
      })
    return () => controller.abort()
  }, [state.library_version, state.job.id, state.job.running, refresh])
  const current = {
    projects: state.projects.length,
    downloaded: state.projects.filter(
      (p) => !!p.count && p.remaining === 0 && !p.needs_verification && !p.error,
    ).length,
    ready_projects: state.projects.filter(
      (p) => !p.excluded && (p.eligible_missing ?? p.remaining ?? 0) > 0,
    ).length,
    ready_files: state.projects
      .filter((p) => !p.excluded)
      .reduce((sum, p) => sum + (p.eligible_missing ?? p.remaining ?? 0), 0),
  }
  const history = (data?.history || []).filter(
    (point) => point.at >= Date.now() / 1000 - Number(days) * 86400,
  )
  const storage = data?.storage,
    capacity = data?.capacity
  const compatible = storage && capacity?.used !== undefined && storage.anime_bytes <= capacity.used
  const slices =
    capacity?.used === undefined || capacity.free === undefined
      ? []
      : [
          ...(compatible
            ? [
                { name: 'Anime files (mixed)', value: storage.anime_bytes, fill: 'var(--chart-1)' },
                {
                  name: 'Other used space',
                  value: capacity.used - storage.anime_bytes,
                  fill: 'var(--chart-3)',
                },
              ]
            : [
                { name: 'Used space (unclassified)', value: capacity.used, fill: 'var(--chart-3)' },
              ]),
          { name: 'Free space', value: capacity.free, fill: 'var(--chart-2)' },
          {
            name: 'Reserved / unavailable',
            value: Math.max(0, (capacity.total || 0) - capacity.used - capacity.free),
            fill: 'var(--chart-4)',
          },
        ].filter((slice) => slice.value > 0)
  const measuring = state.job.running && state.job.kind === 'storage'
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">Library history · recorded hourly</p>
        <SearchCombobox
          label="Chart time range"
          value={days}
          onChange={setDays}
          options={['7', '30', '90'].map((value) => ({ value, label: `Last ${value} days` }))}
        />
      </div>
      {error && (
        <div
          className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground"
          role="status"
        >
          Chart history unavailable: {error}
          <Button variant="outline" size="sm" onClick={() => setRefresh((value) => value + 1)}>
            Retry charts
          </Button>
        </div>
      )}
      {data?.history_error && (
        <p role="status" className="text-sm text-muted-foreground">
          {data.history_error}
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {metrics.map((metric, index) => (
          <Card key={metric.key}>
            <CardHeader>
              <CardDescription className="flex justify-between">
                {metric.label}
                <metric.icon className="size-4" />
              </CardDescription>
              <CardTitle className="text-3xl tabular-nums">
                {current[metric.key].toLocaleString()}
              </CardTitle>
              <CardDescription>{metric.description}</CardDescription>
            </CardHeader>
            <CardContent>
              {history.length ? (
                <ChartContainer
                  className="h-32 w-full"
                  config={{
                    [metric.key]: { label: metric.label },
                  }}
                  aria-label={`${metric.label} history`}
                >
                  <AreaChart
                    accessibilityLayer
                    data={history}
                    margin={{ top: 8, left: 8, right: 8 }}
                  >
                    <defs>
                      <linearGradient id={`${gradient}-${metric.key}`} x1="0" y1="0" x2="0" y2="1">
                        <stop
                          offset="0%"
                          stopColor={`var(--chart-${index + 1})`}
                          stopOpacity={0.5}
                        />
                        <stop
                          offset="100%"
                          stopColor={`var(--chart-${index + 1})`}
                          stopOpacity={0.04}
                        />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} />
                    <XAxis
                      dataKey="at"
                      tickFormatter={timeLabel}
                      tickLine={false}
                      axisLine={false}
                      minTickGap={32}
                    />
                    <ChartTooltip
                      content={
                        <ChartTooltipContent
                          labelFormatter={(_, payload) =>
                            payload?.[0]?.payload?.at
                              ? new Date(payload[0].payload.at * 1000).toLocaleString()
                              : ''
                          }
                        />
                      }
                    />
                    <Area
                      type="stepAfter"
                      dataKey={metric.key}
                      stroke={`var(--chart-${index + 1})`}
                      fill={`url(#${gradient}-${metric.key})`}
                      dot={history.length === 1}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ChartContainer>
              ) : (
                <p className="flex h-32 items-center text-xs text-muted-foreground">
                  History begins with the first completed library observation.
                </p>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
      <Card>
        <CardHeader className="flex flex-wrap items-start justify-between gap-3 sm:flex-row">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <HardDrive className="size-4" /> Download storage
            </CardTitle>
            <CardDescription>
              Capacity reported by the {state.output || '/downloads'} filesystem
            </CardDescription>
          </div>
          <Button
            variant="outline"
            disabled={app.busy || !!app.pending}
            onClick={() => app.action('/api/dashboard/storage', {}, 'Measuring download storage')}
          >
            {measuring ? <Loader2 className="animate-spin" /> : <RefreshCw />}{' '}
            {measuring ? 'Measuring storage' : 'Refresh storage'}
          </Button>
        </CardHeader>
        <CardContent className="grid items-center gap-6 md:grid-cols-2">
          {slices.length ? (
            <ChartContainer
              className="mx-auto h-56 w-full max-w-80"
              config={{ value: { label: 'Storage' } }}
              aria-label="Download filesystem storage breakdown"
            >
              <PieChart accessibilityLayer>
                <ChartTooltip
                  content={
                    <ChartTooltipContent
                      nameKey="name"
                      formatter={(value, name) => (
                        <span>
                          {name}: {bytes(Number(value))}
                        </span>
                      )}
                    />
                  }
                />
                <Pie
                  data={slices}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={58}
                  outerRadius={90}
                  strokeWidth={3}
                  isAnimationActive={false}
                />
              </PieChart>
            </ChartContainer>
          ) : (
            <p className="text-sm text-muted-foreground">
              {capacity?.error || 'Loading filesystem capacity…'}
            </p>
          )}
          <div className="space-y-3 text-sm">
            {slices.map((slice) => (
              <div key={slice.name} className="flex items-center gap-2">
                <span
                  className="size-3 shrink-0 rounded-sm"
                  style={{ backgroundColor: slice.fill }}
                />
                <span className="mr-auto">{slice.name}</span>
                <span className="tabular-nums">{bytes(slice.value)}</span>
              </div>
            ))}
            <p className="text-xs text-muted-foreground">
              {storage
                ? `${storage.files.toLocaleString()} MKV files measured ${new Date(storage.measured_at * 1000).toLocaleString()}. Allocated bytes; temporary files and symlinks excluded.`
                : 'Refresh storage to measure Anime file usage. No file walk runs when you open or refresh this page.'}
            </p>
            {storage && !compatible && (
              <p className="text-xs text-muted-foreground">
                The last Anime measurement does not fit the current filesystem usage. Refresh
                storage; a category split is unavailable until the measurements agree.
              </p>
            )}
            <p className="text-xs text-muted-foreground">
              Movies and series are mixed. A separate category breakdown requires Shoko metadata.
              unRAID mount capacity may differ from physical array capacity.
            </p>
            {measuring && (
              <Button
                variant="outline"
                size="sm"
                onClick={() =>
                  app.action('/api/stop', { target: 'scan' }, 'Storage measurement stop requested')
                }
              >
                Stop measurement
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
