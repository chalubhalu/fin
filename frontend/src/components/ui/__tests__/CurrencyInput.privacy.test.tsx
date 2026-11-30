import { useState } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { CurrencyInput } from '../CurrencyInput';
import { NumberInput } from '../NumberInput';
import { TextInput } from '../TextInput';
import { useUiStore } from '../../../stores/ui-store';

function ControlledCurrencyHarness({ sensitive }: { sensitive?: boolean }) {
  const [val, setVal] = useState('12,500');
  return (
    <div>
      <CurrencyInput
        label="Monetary Amount"
        value={val}
        onValueChange={setVal}
        {...(sensitive !== undefined ? { sensitive } : {})}
      />
      <span data-testid="controlled-state">{val}</span>
    </div>
  );
}

describe('Privacy mode user-input sanitization', () => {
  afterEach(() => {
    useUiStore.setState({ privacyMode: false });
  });

  it('masks CurrencyInput with type="password", data-privacy-masked="true", and autoComplete="off" while preserving exact numeric state', () => {
    useUiStore.setState({ privacyMode: false });
    render(<ControlledCurrencyHarness />);

    const input = screen.getByLabelText('Monetary Amount') as HTMLInputElement;
    expect(input.type).toBe('text');
    expect(input).not.toHaveAttribute('data-privacy-masked', 'true');
    expect(input.value).toBe('12,500');

    act(() => {
      useUiStore.setState({ privacyMode: true });
    });

    expect(input.type).toBe('password');
    expect(input).toHaveAttribute('data-privacy-masked', 'true');
    expect(input).toHaveAttribute('autocomplete', 'off');
    expect(input.value).toBe('12,500');

    fireEvent.change(input, { target: { value: '98765.43', selectionStart: 8 } });
    expect(screen.getByTestId('controlled-state')).toHaveTextContent('98,765.43');
    expect(input.value).toBe('98,765.43');
    expect(input.type).toBe('password');
  });

  it('respects sensitive={false} opt-out on CurrencyInput and sensitive={true} opt-in on NumberInput and TextInput', () => {
    useUiStore.setState({ privacyMode: true });
    render(
      <div>
        <ControlledCurrencyHarness sensitive={false} />
        <NumberInput label="Non-Sensitive Num" defaultValue="10" />
        <NumberInput label="Sensitive Num" sensitive defaultValue="42" />
        <TextInput label="Non-Sensitive Text" defaultValue="Checking" />
        <TextInput label="Sensitive Text" sensitive defaultValue="Secret Note" />
      </div>,
    );

    const optOutCurrency = screen.getByLabelText('Monetary Amount') as HTMLInputElement;
    expect(optOutCurrency.type).toBe('text');
    expect(optOutCurrency).not.toHaveAttribute('data-privacy-masked');

    const plainNum = screen.getByLabelText('Non-Sensitive Num') as HTMLInputElement;
    expect(plainNum.type).toBe('number');
    expect(plainNum).not.toHaveAttribute('data-privacy-masked');

    const maskedNum = screen.getByLabelText('Sensitive Num') as HTMLInputElement;
    expect(maskedNum.type).toBe('password');
    expect(maskedNum).toHaveAttribute('data-privacy-masked', 'true');

    const plainText = screen.getByLabelText('Non-Sensitive Text') as HTMLInputElement;
    expect(plainText.type).toBe('text');
    expect(plainText).not.toHaveAttribute('data-privacy-masked');

    const maskedText = screen.getByLabelText('Sensitive Text') as HTMLInputElement;
    expect(maskedText.type).toBe('password');
    expect(maskedText).toHaveAttribute('data-privacy-masked', 'true');
    expect(maskedText).toHaveAttribute('autocomplete', 'off');
  });
});
