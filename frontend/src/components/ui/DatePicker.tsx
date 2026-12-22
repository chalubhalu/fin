import { useEffect, useMemo, useRef, useState } from 'react';
import { Calendar, ChevronLeft, ChevronRight, X } from 'lucide-react';

const MONTH_SHORT = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

const MONTH_LONG = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

const WEEKDAYS = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'];

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

function getTodayIso(): string {
  const now = new Date();
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
}

function getThisMonthIso(): string {
  const now = new Date();
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}`;
}

function parseIsoDate(iso: string): { year: number; month: number; day: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso.trim());
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  return { year, month, day };
}

function formatHumanDate(iso: string): string {
  const parsed = parseIsoDate(iso);
  if (!parsed) return iso;
  return `${MONTH_SHORT[parsed.month - 1]} ${parsed.day}, ${parsed.year}`;
}

export function formatHumanMonth(ym: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(ym.trim());
  if (!m) return ym;
  const year = Number(m[1]);
  const month = Number(m[2]);
  if (month < 1 || month > 12) return ym;
  return `${MONTH_LONG[month - 1]} ${year}`;
}

export interface DatePickerProps {
  id?: string | undefined;
  value: string;
  onChange: (next: string) => void;
  placeholder?: string | undefined;
  ariaLabel?: string | undefined;
  disabled?: boolean | undefined;
  required?: boolean | undefined;
  allowClear?: boolean | undefined;
  testId?: string | undefined;
  className?: string | undefined;
}

export function DatePicker({
  id,
  value,
  onChange,
  placeholder = 'Select date',
  ariaLabel,
  disabled = false,
  required = false,
  allowClear = false,
  testId,
  className = '',
}: DatePickerProps) {
  const todayIso = getTodayIso();
  const initial = parseIsoDate(value) ?? parseIsoDate(todayIso)!;
  const [open, setOpen] = useState(false);
  const [viewYear, setViewYear] = useState(initial.year);
  const [viewMonth, setViewMonth] = useState(initial.month); // 1..12
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const parsed = parseIsoDate(value);
    if (parsed) {
      setViewYear(parsed.year);
      setViewMonth(parsed.month);
    }
  }, [value]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const currentYear = new Date().getFullYear();
  const years = useMemo(() => {
    const list: number[] = [];
    const minY = Math.min(currentYear - 40, viewYear);
    const maxY = Math.max(currentYear + 15, viewYear);
    for (let y = minY; y <= maxY; y++) list.push(y);
    return list;
  }, [currentYear, viewYear]);

  const cells = useMemo(() => {
    const firstDow = new Date(viewYear, viewMonth - 1, 1).getDay();
    const daysInMonth = new Date(viewYear, viewMonth, 0).getDate();
    const prevMonthYear = viewMonth === 1 ? viewYear - 1 : viewYear;
    const prevMonth = viewMonth === 1 ? 12 : viewMonth - 1;
    const daysInPrev = new Date(prevMonthYear, prevMonth, 0).getDate();

    const grid: Array<{ iso: string; day: number; inMonth: boolean }> = [];
    for (let i = firstDow - 1; i >= 0; i--) {
      const d = daysInPrev - i;
      grid.push({
        iso: `${prevMonthYear}-${pad2(prevMonth)}-${pad2(d)}`,
        day: d,
        inMonth: false,
      });
    }
    for (let d = 1; d <= daysInMonth; d++) {
      grid.push({
        iso: `${viewYear}-${pad2(viewMonth)}-${pad2(d)}`,
        day: d,
        inMonth: true,
      });
    }
    const nextMonthYear = viewMonth === 12 ? viewYear + 1 : viewYear;
    const nextMonth = viewMonth === 12 ? 1 : viewMonth + 1;
    let nextDay = 1;
    while (grid.length < 42) {
      grid.push({
        iso: `${nextMonthYear}-${pad2(nextMonth)}-${pad2(nextDay)}`,
        day: nextDay,
        inMonth: false,
      });
      nextDay++;
    }
    return grid;
  }, [viewYear, viewMonth]);

  const goPrevMonth = () => {
    if (viewMonth === 1) {
      setViewYear((y) => y - 1);
      setViewMonth(12);
    } else {
      setViewMonth((m) => m - 1);
    }
  };

  const goNextMonth = () => {
    if (viewMonth === 12) {
      setViewYear((y) => y + 1);
      setViewMonth(1);
    } else {
      setViewMonth((m) => m + 1);
    }
  };

  return (
    <div ref={rootRef} className={`relative inline-block ${className}`}>
      <div className="flex items-center">
        <button
          id={id}
          type="button"
          data-testid={testId}
          aria-label={ariaLabel}
          aria-required={required || undefined}
          aria-expanded={open}
          disabled={disabled}
          onClick={() => !disabled && setOpen((o) => !o)}
          className="w-full h-9 rounded-lg border px-3 text-sm flex items-center justify-between gap-2 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            color: value ? 'var(--text-primary)' : 'var(--text-muted)',
          }}
        >
          <span className="truncate tabular-nums">
            {value ? formatHumanDate(value) : placeholder}
          </span>
          <Calendar className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
        </button>
        {allowClear && value && !disabled && (
          <button
            type="button"
            aria-label="Clear date"
            onClick={() => {
              onChange('');
              setOpen(false);
            }}
            className="ml-1 p-1.5 rounded-lg border cursor-pointer shrink-0"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-muted)',
            }}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {open && (
        <>
        <div
          data-testid="datepicker-backdrop"
          onClick={() => setOpen(false)}
          className="fixed inset-0 bg-black/30 z-40 sm:hidden"
          aria-hidden="true"
        />
        <div
          role="dialog"
          aria-label={ariaLabel ? `${ariaLabel} calendar` : 'Choose date'}
          className="fixed inset-x-4 top-1/2 -translate-y-1/2 mx-auto w-auto max-w-[340px] z-50 sm:absolute sm:inset-x-auto sm:top-full sm:translate-y-0 sm:left-0 sm:mx-0 sm:mt-1.5 sm:w-[296px] rounded-xl border p-3 shadow-lg"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-primary)',
          }}
        >
          <div className="flex items-center justify-between gap-1 mb-2">
            <button
              type="button"
              aria-label="Previous month"
              onClick={goPrevMonth}
              className="p-1 rounded-md cursor-pointer"
              style={{ color: 'var(--text-secondary)' }}
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-1">
              <select
                aria-label="Select month"
                value={viewMonth}
                onChange={(e) => setViewMonth(Number(e.target.value))}
                className="rounded border px-1.5 py-0.5 text-xs font-medium bg-transparent cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
              >
                {MONTH_SHORT.map((m, idx) => (
                  <option key={m} value={idx + 1}>
                    {m}
                  </option>
                ))}
              </select>
              <select
                aria-label="Select year"
                value={viewYear}
                onChange={(e) => setViewYear(Number(e.target.value))}
                className="rounded border px-1.5 py-0.5 text-xs font-medium bg-transparent cursor-pointer tabular-nums"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
              >
                {years.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              aria-label="Next month"
              onClick={goNextMonth}
              className="p-1 rounded-md cursor-pointer"
              style={{ color: 'var(--text-secondary)' }}
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>

          <div className="grid grid-cols-7 gap-0.5 text-center mb-1">
            {WEEKDAYS.map((w) => (
              <div
                key={w}
                className="text-[10px] font-semibold py-1"
                style={{ color: 'var(--text-muted)' }}
              >
                {w}
              </div>
            ))}
          </div>

          <div className="grid grid-cols-7 gap-0.5 text-center">
            {cells.map((c) => {
              const isSelected = c.iso === value;
              const isToday = c.iso === todayIso;
              return (
                <button
                  key={c.iso}
                  type="button"
                  data-testid={`datepicker-day-${c.iso}`}
                  onClick={() => {
                    onChange(c.iso);
                    setOpen(false);
                  }}
                  className="h-8 w-full rounded-lg text-xs tabular-nums flex items-center justify-center cursor-pointer transition-colors"
                  style={{
                    backgroundColor: isSelected ? 'var(--brand-primary)' : 'transparent',
                    color: isSelected
                      ? '#ffffff'
                      : c.inMonth
                        ? 'var(--text-primary)'
                        : 'var(--text-muted)',
                    fontWeight: isSelected || isToday ? 600 : 400,
                    outline: !isSelected && isToday ? '1px solid var(--brand-primary)' : undefined,
                  }}
                >
                  {c.day}
                </button>
              );
            })}
          </div>

          <div
            className="mt-2 pt-2 border-t flex items-center justify-between gap-2"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <button
              type="button"
              data-testid="datepicker-today-btn"
              onClick={() => {
                onChange(todayIso);
                setOpen(false);
              }}
              className="text-xs font-medium px-2 py-1 rounded-md cursor-pointer"
              style={{ color: 'var(--brand-primary)', backgroundColor: 'var(--brand-subtle)' }}
            >
              Today
            </button>
            {allowClear && (
              <button
                type="button"
                onClick={() => {
                  onChange('');
                  setOpen(false);
                }}
                className="text-xs font-medium px-2 py-1 rounded-md cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
              >
                Clear
              </button>
            )}
          </div>
        </div>
        </>
      )}
    </div>
  );
}

export interface MonthPickerProps {
  id?: string | undefined;
  value: string;
  onChange: (next: string) => void;
  minMonth?: string | null | undefined;
  maxMonth?: string | null | undefined;
  ariaLabel?: string | undefined;
  testId?: string | undefined;
  className?: string | undefined;
}

export function MonthPicker({
  id,
  value,
  onChange,
  minMonth = null,
  maxMonth = null,
  ariaLabel,
  testId,
  className = '',
}: MonthPickerProps) {
  const thisMonthIso = getThisMonthIso();
  const parsedYear = Number(value.slice(0, 4)) || new Date().getFullYear();
  const [open, setOpen] = useState(false);
  const [viewYear, setViewYear] = useState(parsedYear);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const y = Number(value.slice(0, 4));
    if (y >= 1900 && y <= 2100) setViewYear(y);
  }, [value]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={`relative inline-block ${className}`}>
      <button
        id={id}
        type="button"
        data-testid={testId}
        aria-label={ariaLabel}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="h-9 rounded-lg border px-3 text-sm flex items-center justify-between gap-2 cursor-pointer"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          color: 'var(--text-primary)',
        }}
      >
        <span className="tabular-nums">{formatHumanMonth(value)}</span>
        <Calendar className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
      </button>

      {open && (
        <>
        <div
          data-testid="datepicker-backdrop"
          onClick={() => setOpen(false)}
          className="fixed inset-0 bg-black/30 z-40 sm:hidden"
          aria-hidden="true"
        />
        <div
          role="dialog"
          aria-label={ariaLabel ? `${ariaLabel} calendar` : 'Choose month'}
          className="fixed inset-x-4 top-1/2 -translate-y-1/2 mx-auto w-auto max-w-[300px] z-50 sm:absolute sm:inset-x-auto sm:top-full sm:translate-y-0 sm:left-0 sm:mx-0 sm:mt-1.5 sm:w-[248px] rounded-xl border p-3 shadow-lg"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-primary)',
          }}
        >
          {(() => {
            const minYear = minMonth ? Number(minMonth.slice(0, 4)) : null;
            const maxYear = maxMonth ? Number(maxMonth.slice(0, 4)) : null;
            const prevDisabled = minYear !== null && Number.isFinite(minYear) && viewYear <= minYear;
            const nextDisabled = maxYear !== null && Number.isFinite(maxYear) && viewYear >= maxYear;
            return (
              <div className="flex items-center justify-between mb-2">
                <button
                  type="button"
                  aria-label="Previous year"
                  disabled={prevDisabled}
                  onClick={() => !prevDisabled && setViewYear((y) => y - 1)}
                  className={`p-1 rounded-md ${prevDisabled ? 'opacity-35 cursor-not-allowed' : 'cursor-pointer'}`}
                  style={{ color: 'var(--text-secondary)' }}
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <span className="text-xs font-semibold tabular-nums">{viewYear}</span>
                <button
                  type="button"
                  aria-label="Next year"
                  disabled={nextDisabled}
                  onClick={() => !nextDisabled && setViewYear((y) => y + 1)}
                  className={`p-1 rounded-md ${nextDisabled ? 'opacity-35 cursor-not-allowed' : 'cursor-pointer'}`}
                  style={{ color: 'var(--text-secondary)' }}
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            );
          })()}

          <div className="grid grid-cols-3 gap-1.5">
            {MONTH_SHORT.map((m, idx) => {
              const ym = `${viewYear}-${pad2(idx + 1)}`;
              const isSelected = ym === value;
              const isCurrent = ym === thisMonthIso;
              const isDisabled =
                Boolean(minMonth && ym < minMonth) || Boolean(maxMonth && ym > maxMonth);
              return (
                <button
                  key={ym}
                  type="button"
                  data-testid={`monthpicker-month-${ym}`}
                  disabled={isDisabled}
                  onClick={() => {
                    if (isDisabled) return;
                    onChange(ym);
                    setOpen(false);
                  }}
                  className={`py-1.5 rounded-lg text-xs font-medium transition-colors ${
                    isDisabled ? 'opacity-35 cursor-not-allowed' : 'cursor-pointer'
                  }`}
                  style={{
                    backgroundColor: isSelected ? 'var(--brand-primary)' : 'transparent',
                    color: isSelected ? '#ffffff' : 'var(--text-primary)',
                    outline: !isSelected && isCurrent ? '1px solid var(--brand-primary)' : undefined,
                  }}
                >
                  {m}
                </button>
              );
            })}
          </div>

          <div
            className="mt-2 pt-2 border-t flex items-center justify-start"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <button
              type="button"
              data-testid="monthpicker-this-month-btn"
              onClick={() => {
                onChange(thisMonthIso);
                setOpen(false);
              }}
              className="text-xs font-medium px-2 py-1 rounded-md cursor-pointer"
              style={{ color: 'var(--brand-primary)', backgroundColor: 'var(--brand-subtle)' }}
            >
              This month
            </button>
          </div>
        </div>
        </>
      )}
    </div>
  );
}
