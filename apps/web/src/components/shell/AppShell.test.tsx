import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { AppShell } from './AppShell'

vi.mock('@/components/onboarding', () => ({ OnboardingTour: () => null }))
vi.mock('@/components/shell/SidebarRail', () => ({ SidebarRail: () => null }))

describe('AppShell', () => {
  it('identifica o uso do Unsplash e a localização dos créditos', () => {
    render(<MemoryRouter><AppShell /></MemoryRouter>)

    expect(screen.getByRole('link', { name: 'Unsplash' })).toHaveAttribute('href', 'https://unsplash.com/?utm_source=postmind&utm_medium=referral')
    expect(screen.getByText(/Créditos disponíveis em cada post/i)).toBeVisible()
  })
})
