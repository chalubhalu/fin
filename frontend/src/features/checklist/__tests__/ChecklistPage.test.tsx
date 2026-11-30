import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ChecklistPage } from '../ChecklistPage';

describe('v2.22.0 ChecklistPage Per-Profile Action To-Dos', () => {
  it('filters by member profile, renders Verify/Provide Input/Make Decision pills, persists status & custom task', async () => {
    const requests: Array<{ method: string; url: string; body: unknown }> = [];
    const onNavigate = vi.fn();

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.includes('/api/v1/checklist/task-verify-age/status')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        requests.push({ method, url, body });
        return new Response(JSON.stringify({ status: 'completed' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/checklist/custom')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        requests.push({ method, url, body });
        return new Response(JSON.stringify({ id: 'custom-1', ...body }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/checklist')) {
        requests.push({ method, url, body: null });
        const isJordan = url.includes('member_id=u-jordan');
        return new Response(
          JSON.stringify({
            member_id: isJordan ? 'u-jordan' : null,
            completed_count: 1,
            total_count: isJordan ? 1 : 3,
            completion_bps: isJordan ? 10000 : 3333,
            members: [
              {
                user_id: 'u-alex',
                display_name: 'Alex Rivera',
                completed_count: 1,
                total_count: 2,
                pending_count: 1,
                completion_bps: 5000,
              },
              {
                user_id: 'u-jordan',
                display_name: 'Jordan Chen',
                completed_count: 1,
                total_count: 1,
                pending_count: 0,
                completion_bps: 10000,
              },
            ],
            items: isJordan
              ? [
                  {
                    task_key: 'task-jordan-paystub',
                    owner_user_id: 'u-jordan',
                    owner_name: 'Jordan Chen',
                    title: 'Upload 2026 YTD Paystub',
                    description: 'Needed for Mega Backdoor eligibility check.',
                    category: 'documents',
                    task_type: 'input',
                    status: 'completed',
                    action_route: '/documents',
                    is_custom: false,
                  },
                ]
              : [
                  {
                    task_key: 'task-verify-age',
                    owner_user_id: 'u-alex',
                    owner_name: 'Alex Rivera',
                    title: 'Verify Birth Year for IRS Catch-Up',
                    description: 'Confirm birth year in Household Profile.',
                    category: 'household',
                    task_type: 'verify',
                    status: 'pending',
                    action_route: '/household',
                    is_custom: false,
                  },
                  {
                    task_key: 'task-my529-decision',
                    owner_user_id: null,
                    owner_name: 'Shared Household',
                    title: 'Choose my529 Tracking Mode',
                    description: 'Keep Plaid Update Mode or switch to Statement Mode.',
                    category: 'accounts',
                    task_type: 'decision',
                    status: 'pending',
                    action_route: '/accounts',
                    is_custom: false,
                  },
                ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <ChecklistPage currentUserId="u-alex" onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const verifyCard = await screen.findByTestId('checklist-item-task-verify-age');
      expect(verifyCard).toHaveTextContent('Verify');
      expect(screen.getByTestId('checklist-item-task-my529-decision')).toHaveTextContent('Make Decision');
      expect(screen.getByTestId('checklist-completion-pct')).toHaveTextContent('33.33%');

      // Deep-link Open button calls onNavigate('household')
      fireEvent.click(screen.getByTestId('checklist-open-task-verify-age'));
      expect(onNavigate).toHaveBeenCalledWith('household');

      // Enter inline note and Mark Done
      fireEvent.change(screen.getByTestId('checklist-note-task-verify-age'), {
        target: { value: 'Confirmed 1988' },
      });
      fireEvent.click(screen.getByTestId('checklist-done-task-verify-age'));
      await waitFor(() => {
        expect(
          requests.some(
            (r) => r.method === 'POST' && r.url.includes('/api/v1/checklist/task-verify-age/status'),
          ),
        ).toBe(true);
      });
      expect(
        requests.find((r) => r.url.includes('task-verify-age/status'))?.body,
      ).toEqual({
        status: 'completed',
        decision_value: 'Confirmed 1988',
        user_note: 'Confirmed 1988',
      });

      // Switch to Jordan Chen profile tab
      fireEvent.click(screen.getByTestId('checklist-member-tab-u-jordan'));
      const jordanItem = await screen.findByTestId('checklist-item-task-jordan-paystub');
      expect(jordanItem).toHaveTextContent('Provide Input');

      // Add Custom To-Do
      fireEvent.click(screen.getByTestId('toggle-add-custom-todo'));
      const form = screen.getByTestId('custom-todo-form');
      fireEvent.change(screen.getByPlaceholderText('e.g. Confirm beneficiary designation on 401(k)'), {
        target: { value: 'Review umbrella policy limit' },
      });
      fireEvent.submit(form);
      await waitFor(() => {
        expect(
          requests.some((r) => r.method === 'POST' && r.url.endsWith('/api/v1/checklist/custom')),
        ).toBe(true);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.26.2: renders pending tasks when API returns backend tasks[] + owner_display_name without items[]', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/checklist')) {
        return new Response(
          JSON.stringify({
            member_id: null,
            completed_count: 0,
            total_count: 1,
            pending_count: 1,
            completion_bps: 0,
            members: [
              {
                user_id: 'u-alex',
                display_name: 'Alex Rivera',
                completed_count: 0,
                total_count: 1,
                pending_count: 1,
                completion_bps: 0,
              },
            ],
            tasks: [
              {
                task_key: 'task-synth-roth',
                owner_user_id: 'u-alex',
                owner_display_name: 'Alex Rivera',
                title: 'Confirm Backdoor Roth IRA Conversion Limit',
                description: 'Verify synthetic traditional IRA basis before year-end.',
                category: 'tax',
                task_type: 'verify',
                status: 'pending',
                action_route: '/tax',
                is_custom: false,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <ChecklistPage currentUserId="u-alex" onNavigate={vi.fn()} />
        </QueryClientProvider>,
      );

      const card = await screen.findByTestId('checklist-item-task-synth-roth');
      expect(card).toHaveTextContent('Confirm Backdoor Roth IRA Conversion Limit');
      expect(card).toHaveTextContent('Alex Rivera');
      expect(screen.queryByText('All checklist tasks are complete for this profile.')).toBeNull();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
