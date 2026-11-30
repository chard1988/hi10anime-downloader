import type { Application } from '@/hooks/use-application'
import { ProjectDashboard } from '@/components/project-dashboard'
export function DashboardPage({ app }: { app: Application }) {
  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-medium tracking-widest text-muted-foreground uppercase">
          Your collection at a glance
        </p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight">Dashboard</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Track your library, download readiness and storage usage.
        </p>
      </div>
      <ProjectDashboard app={app} />
    </div>
  )
}
