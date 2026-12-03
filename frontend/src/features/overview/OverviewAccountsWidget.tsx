import { ArrowRight } from 'lucide-react';
import type { NavRoute } from '../../components/layout/AppShell';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import type { AccountDTO, TransactionDTO, ViewScope } from '../../types/api';

interface OverviewAccountsWidgetProps {
  scope: ViewScope;
  accounts: AccountDTO[];
  recentTransactions: TransactionDTO[];
  onNavigate: (r: NavRoute) => void;
}

export function OverviewAccountsWidget({
  scope,
  accounts,
  recentTransactions,
  onNavigate,
}: OverviewAccountsWidgetProps) {
  const topAccounts = accounts.slice(0, 4);

  return (
    <section
      className="rounded-[14px] border p-5 space-y-4"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-[15px] font-semibold">Accounts Overview</h2>
          <button
            type="button"
            onClick={() => onNavigate('accounts')}
            className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
            style={{ color: 'var(--brand-primary)' }}
          >
            <span>All Accounts</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
        {topAccounts.length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
            No linked accounts in {scope} scope yet.
          </p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {topAccounts.map((acc) => (
              <div
                key={acc.id}
                className="rounded-lg border px-2.5 py-2 flex items-center justify-between gap-2 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <InstitutionBadge
                    institutionId={acc.institution_id}
                    accountName={acc.name}
                    logoDataUrl={acc.logo_data_url}
                    size="xs"
                  />
                  <span className="truncate font-medium">
                    {acc.name}
                    {acc.mask_last4 ? ` ••${acc.mask_last4}` : ''}
                  </span>
                </div>
                <span
                  className="font-semibold tabular-nums shrink-0"
                  style={{
                    color: acc.is_liability ? 'var(--fin-loss)' : 'var(--text-primary)',
                  }}
                >
                  <SensitiveValue
                    kind="money"
                    amountMinor={
                      acc.is_liability
                        ? -Math.abs(acc.attributed_balance_minor)
                        : acc.attributed_balance_minor
                    }
                    showCents={false}
                  />
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="border-t pt-3 space-y-2.5" style={{ borderColor: 'var(--border-subtle)' }}>
        <div className="flex items-center justify-between">
          <h3
            className="text-xs font-semibold uppercase tracking-wider"
            style={{ color: 'var(--text-muted)' }}
          >
            Recent Transactions
          </h3>
          <button
            type="button"
            onClick={() => onNavigate('transactions')}
            className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
            style={{ color: 'var(--brand-primary)' }}
          >
            <span>Review All</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>

        {recentTransactions.length === 0 ? (
          <p className="text-xs py-2" style={{ color: 'var(--text-muted)' }}>
            No transactions yet. Drop a PDF or CSV statement to begin.
          </p>
        ) : (
          <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
            {recentTransactions.map((tx) => (
              <div key={tx.id} className="py-2 flex items-center justify-between gap-3 text-xs">
                <div className="min-w-0">
                  <div className="font-medium truncate">
                    {tx.merchant_normalized ?? tx.merchant_raw}
                  </div>
                  <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
                    {tx.posted_date}
                    {tx.account_name && (
                      <>
                        {' · '}
                        {tx.account_name}
                        {tx.account_mask_last4 ? ` ••${tx.account_mask_last4}` : ''}
                      </>
                    )}
                  </div>
                </div>
                <div
                  className="font-medium shrink-0"
                  style={{
                    color: tx.amount_minor > 0 ? 'var(--fin-gain)' : 'var(--text-primary)',
                  }}
                >
                  <SensitiveValue kind="money" amountMinor={tx.amount_minor} signed />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
