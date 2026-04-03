import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import StatusFilter from './StatusFilter'

describe('StatusFilter', () => {
  it('renders the available filters and calls back on selection', () => {
    const onFilterChange = vi.fn()

    render(<StatusFilter activeFilter="all" onFilterChange={onFilterChange} />)

    fireEvent.click(screen.getByRole('button', { name: /^resolved$/i }))

    expect(screen.getByRole('button', { name: /all/i })).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /in progress/i })
    ).toBeInTheDocument()
    expect(onFilterChange).toHaveBeenCalledWith('resolved')
  })
})
