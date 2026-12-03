import { useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronRight, Sparkles } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  LlmSettingsResponseSchema,
  LlmTestResponseSchema,
  type LlmTestResponse,
} from '../../types/api';

const PRESET_MODELS: Array<{ id: string; label: string }> = [
  { id: 'gemma3:4b', label: 'Gemma 3 4B — Recommended, Fast' },
  { id: 'gemma3:12b', label: 'Gemma 3 12B — Higher Accuracy' },
  { id: 'qwen2.5:7b', label: 'Qwen 2.5 7B — Balanced' },
  { id: 'llama3.2:3b', label: 'Llama 3.2 3B — Lightweight' },
];

const CUSTOM_MODEL_VALUE = '__custom__';

export function LocalLlmCard() {
  const queryClient = useQueryClient();
  const [llmProvider, setLlmProvider] = useState('disabled');
  const [lastEnabledProvider, setLastEnabledProvider] = useState<'ollama' | 'openai_compat'>(
    'ollama',
  );
  const [llmBaseUrl, setLlmBaseUrl] = useState('http://127.0.0.1:11434');
  const [llmModel, setLlmModel] = useState('gemma3:4b');
  const [customModelMode, setCustomModelMode] = useState(false);
  const [llmStatusMsg, setLlmStatusMsg] = useState<string | null>(null);
  const [llmErrorMsg, setLlmErrorMsg] = useState<string | null>(null);
  const [llmTestResult, setLlmTestResult] = useState<LlmTestResponse | null>(null);
  const userTouchedRef = useRef(false);

  const isEnabled = llmProvider !== 'disabled';

  const llmQuery = useQuery({
    queryKey: ['system', 'llm'],
    queryFn: () => apiRequest('/api/v1/system/llm', { schema: LlmSettingsResponseSchema }),
    retry: false,
  });

  useEffect(() => {
    const d = llmQuery.data;
    if (!d || userTouchedRef.current) return;
    if (d.provider) {
      setLlmProvider(d.provider);
      if (d.provider === 'ollama' || d.provider === 'openai_compat') {
        setLastEnabledProvider(d.provider);
      }
    }
    if (d.base_url) setLlmBaseUrl(d.base_url);
    if (d.model) setLlmModel(d.model);
  }, [llmQuery.data]);

  const modelOptions = useMemo(() => {
    const installed = llmTestResult?.installed_models ?? [];
    const seen = new Set<string>();
    const options: Array<{ id: string; label: string; installed: boolean }> = [];

    for (const id of installed) {
      if (seen.has(id)) continue;
      seen.add(id);
      const preset = PRESET_MODELS.find((p) => p.id === id);
      options.push({
        id,
        label: preset ? `${preset.label} (Installed)` : `${id} (Installed)`,
        installed: true,
      });
    }

    const serverRecs = llmQuery.data?.recommended_models ?? [];
    for (const preset of PRESET_MODELS) {
      if (seen.has(preset.id)) continue;
      seen.add(preset.id);
      options.push({ id: preset.id, label: preset.label, installed: false });
    }
    for (const rec of serverRecs) {
      if (seen.has(rec.id)) continue;
      seen.add(rec.id);
      options.push({ id: rec.id, label: rec.label || rec.id, installed: false });
    }
    return options;
  }, [llmQuery.data?.recommended_models, llmTestResult?.installed_models]);

  const isKnownModel = modelOptions.some((opt) => opt.id === llmModel);
  const selectValue = customModelMode || !isKnownModel ? CUSTOM_MODEL_VALUE : llmModel;
  const activeModelLabel =
    modelOptions.find((opt) => opt.id === llmModel)?.label.split(' — ')[0] ??
    (llmModel || 'gemma3:4b');

  const saveLlmMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm', {
        method: 'PUT',
        body: {
          provider: llmProvider,
          base_url: llmBaseUrl,
          model: llmModel || 'gemma3:4b',
        },
        schema: LlmSettingsResponseSchema,
      }),
    onSuccess: (res) => {
      queryClient.setQueryData(['system', 'llm'], res);
      setLlmErrorMsg(null);
      setLlmStatusMsg(
        res.provider === 'disabled'
          ? 'Saved: Exact Search Only.'
          : `Saved: Local AI enabled (${res.model}).`,
      );
    },
    onError: (err) => {
      setLlmStatusMsg(null);
      setLlmErrorMsg(err instanceof ApiError ? err.message : 'Failed to update Local AI settings.');
    },
  });

  const testLlmMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/test', {
        method: 'POST',
        body: {
          provider: llmProvider === 'disabled' ? lastEnabledProvider : llmProvider,
          base_url: llmBaseUrl,
          model: llmModel || 'gemma3:4b',
        },
        schema: LlmTestResponseSchema,
      }),
    onSuccess: (res) => {
      setLlmTestResult(res);
      setLlmErrorMsg(res.reachable ? null : res.error ?? 'Local AI app did not respond.');
    },
    onError: (err) => {
      setLlmTestResult(null);
      setLlmErrorMsg(err instanceof ApiError ? err.message : 'Failed to check local AI status.');
    },
  });

  const selectedModelInstalled = Boolean(
    llmTestResult?.reachable &&
      llmTestResult.installed_models.some((m) => m === llmModel || m.startsWith(`${llmModel}:`)),
  );
  const pullHint =
    llmTestResult?.install_hint ??
    (!llmTestResult?.reachable || !selectedModelInstalled
      ? `ollama pull ${llmModel || 'gemma3:4b'}`
      : null);

  return (
    <section
      data-testid="local-llm-settings-card"
      className="rounded-[14px] border p-5 space-y-4"
      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h2 className="text-[15px] font-semibold">Local AI Assistant</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Optional private AI running on your device to synthesize answers from your documents
            </p>
          </div>
        </div>
        <span
          className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
          style={{
            backgroundColor: isEnabled ? 'var(--status-fresh-bg)' : 'var(--bg-surface-subtle)',
            color: isEnabled ? 'var(--status-fresh)' : 'var(--text-secondary)',
          }}
        >
          {isEnabled ? `On · ${activeModelLabel}` : 'Off · Exact Search Only'}
        </span>
      </div>

      {/* Simple 2-button mode switch */}
      <div
        role="group"
        aria-label="Local AI Mode"
        className="grid grid-cols-2 gap-2 rounded-xl border p-1"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
        }}
      >
        <button
          type="button"
          data-testid="llm-mode-off-btn"
          aria-pressed={!isEnabled}
          onClick={() => {
            userTouchedRef.current = true;
            setLlmProvider('disabled');
            setLlmStatusMsg(null);
          }}
          className="rounded-lg px-3 py-2 text-xs font-semibold transition-colors cursor-pointer"
          style={{
            backgroundColor: !isEnabled ? 'var(--bg-surface)' : 'transparent',
            color: !isEnabled ? 'var(--text-primary)' : 'var(--text-secondary)',
            boxShadow: !isEnabled ? '0 1px 2px rgba(15, 23, 42, 0.08)' : 'none',
          }}
        >
          Off (Exact Search Only)
        </button>
        <button
          type="button"
          data-testid="llm-mode-on-btn"
          aria-pressed={isEnabled}
          onClick={() => {
            userTouchedRef.current = true;
            setLlmProvider(lastEnabledProvider);
            setLlmStatusMsg(null);
          }}
          className="rounded-lg px-3 py-2 text-xs font-semibold transition-colors cursor-pointer"
          style={{
            backgroundColor: isEnabled ? 'var(--bg-surface)' : 'transparent',
            color: isEnabled ? 'var(--brand-primary)' : 'var(--text-secondary)',
            boxShadow: isEnabled ? '0 1px 2px rgba(15, 23, 42, 0.08)' : 'none',
          }}
        >
          On (Local AI Assistant)
        </button>
      </div>

      {isEnabled && (
        <div className="space-y-4">
          {/* Plain-English Model Picker */}
          <div className="space-y-2">
            <label htmlFor="local-ai-model-select" className="block text-xs font-medium">
              AI Model
            </label>
            <select
              id="local-ai-model-select"
              aria-label="AI Model"
              data-testid="llm-model-select"
              value={selectValue}
              onChange={(e) => {
                const val = e.target.value;
                if (val === CUSTOM_MODEL_VALUE) {
                  setCustomModelMode(true);
                } else {
                  setCustomModelMode(false);
                  setLlmModel(val);
                }
              }}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              {modelOptions.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
              <option value={CUSTOM_MODEL_VALUE}>Custom model name…</option>
            </select>

            {selectValue === CUSTOM_MODEL_VALUE && (
              <input
                type="text"
                aria-label="Local LLM Model"
                data-testid="llm-model-input"
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
                placeholder="gemma3:4b"
                className="w-full rounded-lg border px-3 py-1.5 text-sm font-mono"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              />
            )}
          </div>

          {llmTestResult && (
            <div
              data-testid="llm-test-result"
              className="rounded-lg border px-3 py-2 text-xs space-y-1"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor:
                  llmTestResult.reachable && selectedModelInstalled
                    ? 'var(--status-fresh-bg)'
                    : 'var(--status-stale-bg)',
              }}
            >
              <div className="font-semibold">
                {llmTestResult.reachable
                  ? `Local AI is ready (${llmTestResult.installed_models.length} model${llmTestResult.installed_models.length === 1 ? '' : 's'} detected)`
                  : 'Local AI app not detected on this device'}
              </div>
              {llmTestResult.installed_models.length > 0 && (
                <div style={{ color: 'var(--text-secondary)' }}>
                  Detected models: {llmTestResult.installed_models.join(', ')}
                </div>
              )}
              {pullHint && (!llmTestResult.reachable || !selectedModelInstalled) && (
                <div className="font-mono text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  To install: {pullHint}
                </div>
              )}
            </div>
          )}

          {/* Collapsed Advanced Server Settings */}
          <details
            data-testid="llm-advanced-settings"
            className="rounded-xl border px-3.5 py-2.5 text-xs group"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <summary className="flex items-center gap-1.5 font-semibold cursor-pointer select-none list-none">
              <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
              <span>Advanced Server Settings</span>
            </summary>

            <div className="mt-3 space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1">Backend Engine</label>
                <select
                  aria-label="Local LLM Provider"
                  data-testid="llm-provider-select"
                  value={llmProvider}
                  onChange={(e) => {
                    const next = e.target.value as 'ollama' | 'openai_compat';
                    setLlmProvider(next);
                    setLastEnabledProvider(next);
                    if (next === 'openai_compat' && llmBaseUrl.includes('11434')) {
                      setLlmBaseUrl('http://127.0.0.1:1234/v1');
                    } else if (next === 'ollama' && llmBaseUrl.includes('1234')) {
                      setLlmBaseUrl('http://127.0.0.1:11434');
                    }
                  }}
                  className="w-full rounded-lg border px-3 py-1.5 text-xs"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                >
                  <option value="ollama">Ollama (Recommended)</option>
                  <option value="openai_compat">LM Studio / llama.cpp / MLX</option>
                </select>
              </div>

              {selectValue !== CUSTOM_MODEL_VALUE && (
                <div>
                  <label className="block text-xs font-medium mb-1">Model Identifier</label>
                  <input
                    type="text"
                    aria-label="Local LLM Model"
                    data-testid="llm-model-input"
                    value={llmModel}
                    onChange={(e) => setLlmModel(e.target.value)}
                    placeholder="gemma3:4b"
                    className="w-full rounded-lg border px-3 py-1.5 text-xs font-mono"
                    style={{
                      borderColor: 'var(--border-strong)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  />
                </div>
              )}

              <div>
                <label className="block text-xs font-medium mb-1">
                  Loopback Endpoint URL (127.0.0.1 / localhost only)
                </label>
                <input
                  type="text"
                  aria-label="Local LLM Base URL"
                  data-testid="llm-base-url-input"
                  value={llmBaseUrl}
                  onChange={(e) => setLlmBaseUrl(e.target.value)}
                  placeholder="http://127.0.0.1:11434"
                  className="w-full rounded-lg border px-3 py-1.5 text-xs font-mono"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                />
              </div>
            </div>
          </details>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs">
          {llmErrorMsg && <span style={{ color: 'var(--status-error)' }}>{llmErrorMsg}</span>}
          {llmStatusMsg && <span style={{ color: 'var(--status-fresh)' }}>{llmStatusMsg}</span>}
        </div>
        <div className="flex items-center gap-2">
          {isEnabled && (
            <button
              type="button"
              data-testid="test-llm-btn"
              disabled={testLlmMutation.isPending}
              onClick={() => testLlmMutation.mutate()}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-60"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            >
              {testLlmMutation.isPending ? 'Checking…' : 'Check Local AI'}
            </button>
          )}
          <button
            type="button"
            data-testid="save-llm-btn"
            disabled={saveLlmMutation.isPending}
            onClick={() => saveLlmMutation.mutate()}
            className="rounded-lg px-3.5 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            {saveLlmMutation.isPending ? 'Saving…' : 'Save Local AI'}
          </button>
        </div>
      </div>
    </section>
  );
}
