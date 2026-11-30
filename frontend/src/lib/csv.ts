import type { TransactionDTO } from '../types/api';
import { formatMinorMoney } from './money';

const MAX_IMPORT_BYTES = 10 * 1024 * 1024; // 10 MB per SEC-09
const ALLOWED_EXTENSIONS = ['.csv', '.xlsx', '.ofx', '.qfx'];
const ALLOWED_STATEMENT_EXTENSIONS = ['.pdf', '.csv', '.xlsx', '.ofx', '.qfx'];

export function validateImportFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
    return 'Unsupported file type. Please upload a .csv, .xlsx, .ofx, or .qfx statement.';
  }
  if (file.size === 0) {
    return 'The selected file is empty.';
  }
  if (file.size > MAX_IMPORT_BYTES) {
    return 'File exceeds the 10 MB maximum upload limit.';
  }
  return null;
}

export function validateStatementFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  if (!ALLOWED_STATEMENT_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
    return 'Unsupported file type. Please upload a .pdf, .csv, .xlsx, .ofx, or .qfx statement.';
  }
  if (file.size === 0) {
    return 'The selected file is empty.';
  }
  if (file.size > MAX_IMPORT_BYTES) {
    return 'File exceeds the 10 MB maximum upload limit.';
  }
  return null;
}

/**
 * SEC-09: Neutralize spreadsheet formula injection (=, +, -, @, \t, \r)
 */
export function sanitizeCsvCell(value: string): string {
  const str = String(value ?? '');
  const trimmed = str.replace(/\r?\n/g, ' ');
  const neutralized = /^[=+\-@\t\r]/.test(trimmed) ? `'${trimmed}` : trimmed;
  return `"${neutralized.replace(/"/g, '""')}"`;
}

export function exportTransactionsCsv(transactions: TransactionDTO[]): string {
  const headers = ['Date', 'Account', 'Merchant', 'Description', 'Amount', 'Status', 'Transfer', 'Notes'];
  const rows = transactions.map((tx) => {
    const accountLabel = tx.account_name
      ? `${tx.account_name}${tx.account_mask_last4 ? ` ••${tx.account_mask_last4}` : ''}`
      : tx.account_id;
    return [
      sanitizeCsvCell(tx.posted_date),
      sanitizeCsvCell(accountLabel),
      sanitizeCsvCell(tx.merchant_normalized ?? tx.merchant_raw),
      sanitizeCsvCell(tx.description_raw),
      sanitizeCsvCell(formatMinorMoney(tx.amount_minor, tx.currency, { showCents: true })),
      sanitizeCsvCell(tx.status),
      sanitizeCsvCell(tx.is_internal_transfer ? 'Yes' : 'No'),
      sanitizeCsvCell(tx.notes ?? ''),
    ];
  });
  return [headers.map(sanitizeCsvCell).join(','), ...rows.map((r) => r.join(','))].join('\n');
}
