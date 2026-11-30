import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ThemeSwitcher } from '@/components/theme-switcher'
import { CatalogReset } from '@/components/catalog-reset'
import type { Application } from '@/hooks/use-application'

describe('theme menu', () => {
  it('uses an icon dropdown with persistent light, dark and system radio options', async () => {
    localStorage.removeItem('hi10-theme')
    const user = userEvent.setup()
    render(<ThemeSwitcher />)
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    for (const [name, value] of [
      ['Dark', 'dark'],
      ['Light', 'light'],
      ['System', 'system'],
    ]) {
      await user.click(screen.getByRole('button', { name: 'Choose theme' }))
      await user.click(await screen.findByRole('menuitemradio', { name }))
      expect(localStorage.getItem('hi10-theme')).toBe(value)
      expect(document.documentElement.classList.contains('dark')).toBe(value === 'dark')
    }
  })
})
describe('catalog removal', () => {
  it('requires the exact confirmation before sending the removal action', async () => {
    const user = userEvent.setup()
    const action = vi.fn().mockResolvedValue(true)
    const app = {
      state: { projects: [{ id: 'one' }] },
      busy: false,
      pending: null,
      action,
    } as unknown as Application
    render(<CatalogReset app={app} />)
    await user.click(screen.getByRole('button', { name: 'Remove all projects' }))
    const submit = screen.getByRole('button', { name: 'Back up and remove projects' })
    expect(submit).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Type REMOVE PROJECTS to confirm'), {
      target: { value: 'REMOVE PROJECTS' },
    })
    await user.click(submit)
    expect(action).toHaveBeenCalledWith(
      '/api/library/catalog/reset',
      { confirm: 'REMOVE PROJECTS' },
      expect.any(String),
    )
  })
  it('blocks removal when work is active', () => {
    render(
      <CatalogReset
        app={
          {
            state: { projects: [{ id: 'one' }] },
            busy: true,
            pending: null,
          } as unknown as Application
        }
      />,
    )
    expect(screen.getByRole('button', { name: 'Remove all projects' })).toBeDisabled()
  })
})
