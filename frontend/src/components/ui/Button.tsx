import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
export type ButtonSize = 'sm' | 'md' | 'lg';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  children: ReactNode;
}

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-xs rounded-lg gap-1.5',
  md: 'h-10 px-4 text-sm rounded-[10px] gap-2',
  lg: 'h-11 px-5 text-sm rounded-[10px] gap-2',
};

export function Button({
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled,
  className = '',
  style,
  type = 'button',
  children,
  ...rest
}: ButtonProps) {
  const isDisabled = Boolean(disabled || loading);

  const variantStyle =
    variant === 'primary'
      ? { backgroundColor: 'var(--brand-primary)', color: '#FFFFFF', borderColor: 'transparent' }
      : variant === 'danger'
        ? { backgroundColor: 'var(--status-error)', color: '#FFFFFF', borderColor: 'transparent' }
        : variant === 'secondary'
          ? {
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              borderColor: 'var(--border-strong)',
            }
          : {
              backgroundColor: 'transparent',
              color: 'var(--text-secondary)',
              borderColor: 'transparent',
            };

  return (
    <button
      type={type}
      disabled={isDisabled}
      className={`inline-flex items-center justify-center font-semibold border transition-all duration-150 active:scale-[0.98] disabled:opacity-55 disabled:pointer-events-none cursor-pointer ${SIZE_CLASSES[size]} ${className}`}
      style={{ ...variantStyle, ...style }}
      {...rest}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />}
      {children}
    </button>
  );
}
