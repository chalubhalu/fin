import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppShell } from '../AppShell';
import { FinBrandMark } from '../../ui/FinBrandMark';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.25.1 Fin - Personal Wealth Brand Lockup & AppShell', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ sidebarCollapsed: false });
  });

  it('renders FinBrandMark with custom /fin-icon.png, Fin + Personal Wealth copy, and SVG fallback on image error', () => {
    render(<FinBrandMark />);

    const lockup = screen.getByTestId('fin-brand-lockup');
    expect(lockup).toHaveTextContent('Fin');
    expect(lockup).toHaveTextContent('Personal Wealth');

    const img = screen.getByAltText('Fin - Personal Wealth') as HTMLImageElement;
    expect(img.getAttribute('src')).toBe('/fin-icon.png');

    fireEvent.error(img);
    expect(screen.queryByAltText('Fin - Personal Wealth')).toBeNull();
    expect(lockup.querySelector('svg')).not.toBeNull();
  });

  it('integrates FinBrandMark into AppShell sidebar and mobile header, collapsing wordmark cleanly', async () => {
    useUiStore.setState({ sidebarCollapsed: false, privacyMode: false, scope: 'household' });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/auth/me')) {
        return new Response(
          JSON.stringify({
            user: {
              id: 'u-synth-1',
              household_id: 'h-synth-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex Rivera',
              role: 'primary',
            },
            household: {
              id: 'h-synth-1',
              name: 'Rivera Household',
              base_currency: 'USD',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({
          scope: 'household',
          pending_count: 0,
          items: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AppShell
          activeRoute="overview"
          onNavigate={vi.fn()}
          onOpenQuickAdd={vi.fn()}
          onLockVault={vi.fn()}
          sseState="connected"
          user={{
            id: 'u-synth-1',
            household_id: 'h-synth-1',
            email: 'alex@synthetic.example',
            display_name: 'Alex Rivera',
            role: 'primary',
          }}
        >
          <div>Dashboard Canvas</div>
        </AppShell>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('Welcome Alex Rivera')).toBeInTheDocument();

    const desktopLockup = screen.getByTestId('fin-brand-lockup');
    expect(desktopLockup).toHaveTextContent('Fin');
    expect(desktopLockup).toHaveTextContent('Personal Wealth');

    const mobileLockup = screen.getByTestId('fin-brand-lockup-mobile');
    expect(mobileLockup).toHaveTextContent('Fin');
    expect(mobileLockup).toHaveTextContent('Personal Wealth');

    // Collapsing the sidebar keeps the icon while hiding the sidebar wordmark
    fireEvent.click(screen.getByLabelText('Collapse sidebar'));
    expect(desktopLockup.querySelector('img')).not.toBeNull();
    expect(desktopLockup).not.toHaveTextContent('Personal Wealth');
  });
});
