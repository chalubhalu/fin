import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { DatePicker } from '../DatePicker';

describe('DatePicker mobile viewport clamping', () => {
  it('renders centered mobile modal classes and closes when datepicker-backdrop is clicked', () => {
    render(<DatePicker value="2026-12-21" onChange={vi.fn()} ariaLabel="Pay date" />);

    fireEvent.click(screen.getByRole('button', { name: 'Pay date' }));
    const dialog = screen.getByRole('dialog', { name: 'Pay date calendar' });
    expect(dialog.className).toContain('fixed');
    expect(dialog.className).toContain('inset-x-4');
    expect(dialog.className).toContain('sm:absolute');

    const backdrop = screen.getByTestId('datepicker-backdrop');
    fireEvent.click(backdrop);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
