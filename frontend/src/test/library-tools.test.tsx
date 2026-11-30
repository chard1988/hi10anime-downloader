import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { LibraryTools } from '@/components/library-tools'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { Application } from '@/hooks/use-application'
import { api } from '@/lib/api'

vi.mock('@/lib/api', async (original) => ({ ...(await original<object>()), api: vi.fn() }))
const mocked = vi.mocked(api)
const app = { busy: false, refresh: vi.fn().mockResolvedValue(undefined) } as unknown as Application
let outcome = 'needs_verification'
const job = {
  id: 'job',
  revision: 1,
  state: 'awaiting_review',
  mode: 'reconcile',
  discovered: 1,
  matched: 1,
  bytes_read: 0,
  counts: { needs_verification: 1 },
  message: 'Review matches',
}
beforeEach(() => {
  outcome = 'needs_verification'
  mocked.mockReset()
  mocked.mockImplementation(async (path) => {
    if (path.includes('/status')) return { job }
    if (path.includes('/results'))
      return {
        rows: [
          {
            id: 'row',
            project: 'Show',
            filename: 'Show_01.mkv',
            path: 'Show/Show_01.mkv',
            paths: ['Show/Show_01.mkv'],
            fingerprint: [1, 1, 1000],
            outcome,
            reason: 'No trusted checksum',
          },
        ],
        total: 1,
      }
    return {}
  })
})
function setup() {
  render(
    <TooltipProvider>
      <LibraryTools app={app} projectIds={['project']} />
    </TooltipProvider>,
  )
  return userEvent.setup()
}
describe('existing download library tools', () => {
  it('requires confirmation of the mount before discovery', async () => {
    const user = setup()
    await user.click(screen.getByRole('button', { name: 'Library tools' }))
    expect(await screen.findByRole('button', { name: 'Discover and match' })).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /I confirm/ }))
    await user.click(screen.getByRole('button', { name: 'Discover and match' }))
    await waitFor(() =>
      expect(mocked).toHaveBeenCalledWith(
        '/api/library/reconcile/start',
        expect.objectContaining({ confirm_root: true, project_ids: ['project'] }),
      ),
    )
  })
  it('never offers verification without a trusted prior checksum', async () => {
    const user = setup()
    await user.click(screen.getByRole('button', { name: 'Library tools' }))
    await user.click(await screen.findByRole('checkbox', { name: 'Select Show_01.mkv' }))
    expect(screen.getByRole('button', { name: 'Verify selected' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Accept existing files…' }))
    expect(
      await screen.findByText(/not proof that these files finished downloading/),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Accept these files as owner' }))
    await waitFor(() =>
      expect(mocked).toHaveBeenCalledWith(
        '/api/library/reconcile/resolve',
        expect.objectContaining({
          action: 'accept_existing',
          confirm_unverified: true,
          ids: ['row'],
        }),
      ),
    )
  })
  it('does not permit owner acceptance of known incomplete files', async () => {
    outcome = 'incomplete'
    const user = setup()
    await user.click(screen.getByRole('button', { name: 'Library tools' }))
    await user.click(await screen.findByRole('checkbox', { name: 'Select Show_01.mkv' }))
    expect(screen.getByRole('button', { name: 'Accept existing files…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Verify selected' })).toBeDisabled()
  })
})
