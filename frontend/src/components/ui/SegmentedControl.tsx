interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  disabled?: boolean;
}

interface SegmentedControlProps<T extends string> {
  value: T;
  onChange: (val: T) => void;
  options: readonly SegmentedOption<T>[];
  ariaLabel: string;
}

export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
  ariaLabel,
}: SegmentedControlProps<T>) {
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className="inline-flex max-w-full flex-nowrap overflow-x-auto sm:flex-wrap rounded-[10px] p-1 border gap-0.5"
      style={{
        backgroundColor: 'var(--bg-surface-subtle)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      {options.map((opt) => {
        const active = value === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={opt.disabled}
            onClick={() => {
              if (!opt.disabled) onChange(opt.value);
            }}
            className={`shrink-0 whitespace-nowrap min-h-[38px] sm:min-h-0 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
              opt.disabled ? 'opacity-40 cursor-not-allowed' : 'cursor-pointer'
            }`}
            style={
              active
                ? {
                    backgroundColor: 'var(--bg-surface-elevated)',
                    color: 'var(--text-primary)',
                    boxShadow: 'var(--shadow-card)',
                  }
                : { color: 'var(--text-secondary)' }
            }
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
