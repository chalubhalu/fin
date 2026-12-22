import { useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, ChevronRight, Copy, Download, ExternalLink, RefreshCw, Sparkles } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  LlmDiscoverResponseSchema,
  LlmPullStatusResponseSchema,
  LlmRestartResponseSchema,
  LlmSettingsResponseSchema,
  LlmTestResponseSchema,
  type LlmPullStatusResponse,
  type LlmTestResponse,
} from '../../types/api';

const PRESET_MODELS: Array<{ id: string; label: string }> = [
  { id: 'gemma4:e4b', label: 'Gemma 4 E4B — Default On-Device (~9.6 GB, 128K)' },
  { id: 'gemma4:e2b', label: 'Gemma 4 E2B — Lighter On-Device (~7.2 GB)' },
  { id: 'gemma3:4b', label: 'Gemma 3 4B — Compact Legacy (~3.3 GB)' },
  { id: 'qwen2.5:7b', label: 'Qwen 2.5 7B — Balanced' },
];

const CUSTOM_MODEL_VALUE = '__custom__';

export function LocalLlmCard() {
  const queryClient = useQueryClient();
  const [llmProvider, setLlmProvider] = useState('ollama');
  const [lastEnabledProvider, setLastEnabledProvider] = useState<'ollama' | 'openai_compat'>(
    'ollama',
  );
  const [llmBaseUrl, setLlmBaseUrl] = useState('http://127.0.0.1:11434');
  const [llmModel, setLlmModel] = useState('gemma4:e4b');
  const [customModelMode, setCustomModelMode] = useState(false);
  const [llmStatusMsg, setLlmStatusMsg] = useState<string | null>(null);
  const [llmErrorMsg, setLlmErrorMsg] = useState<string | null>(null);
  const [llmTestResult, setLlmTestResult] = useState<LlmTestResponse | null>(null);
  const [pullStatus, setPullStatus] = useState<LlmPullStatusResponse | null>(null);
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null);
  const [ollamaCliInstalled, setOllamaCliInstalled] = useState<boolean | null>(null);
  const userTouchedRef = useRef(false);
  const autoDiscoveredRef = useRef(false);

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
    (llmModel || 'gemma4:e4b');

  const formatSaveOrMethodError = (err: unknown, fallback: string): string => {
    if (err instanceof ApiError && (err.status === 404 || err.status === 405)) {
      return 'Your running Fin backend is outdated — restart Fin (./start.sh) to enable Local AI settings.';
    }
    return err instanceof ApiError ? err.message : fallback;
  };

  const saveLlmMutation = useMutation({
    mutationFn: (override?: { provider?: string; base_url?: string; model?: string }) =>
      apiRequest('/api/v1/system/llm', {
        method: 'PUT',
        body: {
          provider: override?.provider ?? llmProvider,
          base_url: override?.base_url ?? llmBaseUrl,
          model: override?.model ?? (llmModel || 'gemma4:e4b'),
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
      setLlmErrorMsg(formatSaveOrMethodError(err, 'Failed to update Local AI settings.'));
    },
  });

  const testLlmMutation = useMutation({
    mutationFn: (override?: { provider?: string; base_url?: string; model?: string }) =>
      apiRequest('/api/v1/system/llm/test', {
        method: 'POST',
        body: {
          provider:
            override?.provider ?? (llmProvider === 'disabled' ? lastEnabledProvider : llmProvider),
          base_url: override?.base_url ?? llmBaseUrl,
          model: override?.model ?? (llmModel || 'gemma4:e4b'),
        },
        schema: LlmTestResponseSchema,
      }),
    onSuccess: (res) => {
      setLlmTestResult(res);
      setLlmErrorMsg(res.reachable ? null : res.error ?? 'Local AI app did not respond.');
    },
    onError: (err) => {
      setLlmTestResult(null);
      setLlmErrorMsg(formatSaveOrMethodError(err, 'Failed to check local AI status.'));
    },
  });

  const discoverMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/discover', {
        schema: LlmDiscoverResponseSchema,
      }),
    onSuccess: (res) => {
      setOllamaCliInstalled(res.ollama_cli_installed);
      if (res.detected_provider === 'ollama' || res.detected_provider === 'openai_compat') {
        const nextProv = res.detected_provider;
        const nextUrl = res.detected_base_url ?? llmBaseUrl;
        setLlmProvider(nextProv);
        setLastEnabledProvider(nextProv);
        setLlmBaseUrl(nextUrl);
        setLlmTestResult({
          reachable: res.reachable,
          provider: nextProv,
          base_url: nextUrl,
          model: llmModel || 'gemma4:e4b',
          installed_models: res.installed_models,
          model_available: res.installed_models.some(
            (m) => m === llmModel || m.split(':')[0] === llmModel.split(':')[0],
          ),
          error: null,
          install_hint: null,
        });
        setLlmErrorMsg(null);
      }
    },
  });

  const pullMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/pull', {
        method: 'POST',
        body: {
          model: llmModel || 'gemma4:e4b',
          base_url: llmBaseUrl,
        },
        schema: LlmPullStatusResponseSchema,
      }),
    onSuccess: (res) => {
      setPullStatus(res);
      if (res.status === 'error') {
        setLlmErrorMsg(res.error ?? 'Could not download model from local Ollama server.');
      } else {
        setLlmErrorMsg(null);
      }
    },
    onError: (err) => {
      setLlmErrorMsg(formatSaveOrMethodError(err, 'Failed to start local model download.'));
    },
  });

  const restartMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/restart', {
        method: 'POST',
        schema: LlmRestartResponseSchema,
      }),
    onSuccess: (res) => {
      setLlmTestResult(res.status);
      if (res.status.inference_ok === false || !res.status.reachable) {
        setLlmStatusMsg(null);
        setLlmErrorMsg(res.status.error ?? res.message);
      } else {
        setLlmErrorMsg(null);
        setLlmStatusMsg(res.message);
      }
    },
    onError: (err) => {
      setLlmStatusMsg(null);
      setLlmErrorMsg(formatSaveOrMethodError(err, 'Failed to restart Local AI.'));
    },
  });

  const disableOfflineMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/privacy-egress', {
        method: 'PUT',
        body: { strict_offline_mode: false },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['system', 'privacy-egress'] });
      testLlmMutation.mutate(undefined);
    },
    onError: (err) => {
      setLlmErrorMsg(formatSaveOrMethodError(err, 'Failed to turn off Strict Offline Mode.'));
    },
  });

  // Poll live download progress while pulling
  useEffect(() => {
    if (pullStatus?.status !== 'pulling') return;
    const timer = window.setInterval(async () => {
      try {
        const next = await apiRequest('/api/v1/system/llm/pull-status', {
          schema: LlmPullStatusResponseSchema,
        });
        setPullStatus(next);
        if (next.status === 'completed') {
          window.clearInterval(timer);
          testLlmMutation.mutate();
          saveLlmMutation.mutate();
        } else if (next.status === 'error') {
          window.clearInterval(timer);
          setLlmErrorMsg(next.error ?? 'Model download failed.');
        }
      } catch {
        window.clearInterval(timer);
      }
    }, 900);
    return () => window.clearInterval(timer);
  }, [pullStatus?.status]);

  const handleCopyCommand = (cmd: string) => {
    if (navigator?.clipboard?.writeText) {
      void navigator.clipboard.writeText(cmd);
    }
    setCopiedCmd(cmd);
    window.setTimeout(() => setCopiedCmd((cur) => (cur === cmd ? null : cur)), 2000);
  };

  const selectedModelInstalled = Boolean(
    llmTestResult?.reachable &&
      llmTestResult.installed_models.some(
        (m) => m === llmModel || m.split(':')[0] === llmModel.split(':')[0],
      ),
  );
  const canOneClickPull = Boolean(
    llmTestResult?.reachable &&
      llmProvider === 'ollama' &&
      !selectedModelInstalled &&
      pullStatus?.status !== 'pulling',
  );
  const pullCmd = `ollama pull ${llmModel || 'gemma4:e4b'}`;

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
            setLlmErrorMsg(null);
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
            setLlmErrorMsg(null);
            if (!autoDiscoveredRef.current) {
              autoDiscoveredRef.current = true;
              discoverMutation.mutate();
            }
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
                placeholder="gemma4:e4b"
                className="w-full rounded-lg border px-3 py-1.5 text-sm font-mono"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              />
            )}
          </div>

          {/* 1-Click Download Bar (when Ollama is running & chosen model isn't installed) */}
          {canOneClickPull && (
            <div
              data-testid="llm-one-click-pull"
              className="rounded-xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--brand-subtle)',
              }}
            >
              <div>
                <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                  Ollama is running — download {llmModel} in one click
                </div>
                <div style={{ color: 'var(--text-secondary)' }}>
                  Downloads locally via Ollama and enables your assistant automatically.
                </div>
              </div>
              <button
                type="button"
                data-testid="pull-llm-btn"
                disabled={pullMutation.isPending}
                onClick={() => pullMutation.mutate()}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold text-white cursor-pointer disabled:opacity-60"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download {llmModel}</span>
              </button>
            </div>
          )}

          {/* Live Pull Progress Bar */}
          {pullStatus?.status === 'pulling' && (
            <div
              data-testid="llm-pull-progress"
              className="rounded-xl border px-3.5 py-2.5 space-y-1.5 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex items-center justify-between font-semibold">
                <span>Downloading {pullStatus.model ?? llmModel}…</span>
                <span className="tabular-nums">{pullStatus.progress_pct}%</span>
              </div>
              <div
                className="h-2 w-full rounded-full overflow-hidden"
                style={{ backgroundColor: 'var(--border-subtle)' }}
              >
                <div
                  className="h-full transition-all duration-300"
                  style={{
                    width: `${Math.max(4, pullStatus.progress_pct)}%`,
                    backgroundColor: 'var(--brand-primary)',
                  }}
                />
              </div>
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                {pullStatus.detail || 'Downloading weights cleanly on 127.0.0.1…'}
              </div>
            </div>
          )}

          {/* Guided Quick-Setup Box when Local AI app is not running yet */}
          {(!llmTestResult || !llmTestResult.reachable) && (
            <div
              data-testid="llm-guided-setup"
              className="rounded-xl border px-3.5 py-3 space-y-2.5 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">
                  {ollamaCliInstalled
                    ? 'Ollama CLI detected — start the Ollama app, then click Check Local AI'
                    : '2-Minute Guided Local Setup (100% Free & Offline)'}
                </span>
                <a
                  href="https://ollama.com/download"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-semibold underline"
                  style={{ color: 'var(--brand-primary)' }}
                >
                  <span>Download Ollama</span>
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div
                  className="flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 font-mono text-[11px]"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <span className="truncate">brew install --cask ollama</span>
                  <button
                    type="button"
                    aria-label="Copy brew install command"
                    onClick={() => handleCopyCommand('brew install --cask ollama')}
                    className="shrink-0 p-1 cursor-pointer"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    {copiedCmd === 'brew install --cask ollama' ? (
                      <Check className="h-3.5 w-3.5" style={{ color: 'var(--status-fresh)' }} />
                    ) : (
                      <Copy className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>

                <div
                  className="flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 font-mono text-[11px]"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <span className="truncate">{pullCmd}</span>
                  <button
                    type="button"
                    aria-label="Copy model pull command"
                    onClick={() => handleCopyCommand(pullCmd)}
                    className="shrink-0 p-1 cursor-pointer"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    {copiedCmd === pullCmd ? (
                      <Check className="h-3.5 w-3.5" style={{ color: 'var(--status-fresh)' }} />
                    ) : (
                      <Copy className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>
              </div>
            </div>
          )}

          {llmTestResult && (() => {
            const inferenceFailed = llmTestResult.reachable && llmTestResult.inference_ok === false;
            const isHealthy = llmTestResult.reachable && selectedModelInstalled && !inferenceFailed;
            const action = llmTestResult.resolution_action;
            const showCta = !llmTestResult.reachable || inferenceFailed || !selectedModelInstalled;
            return (
              <div
                data-testid="llm-test-result"
                className="rounded-lg border px-3 py-2.5 text-xs space-y-2"
                style={{
                  borderColor: inferenceFailed ? 'var(--status-error)' : 'var(--border-subtle)',
                  backgroundColor: isHealthy
                    ? 'var(--status-fresh-bg)'
                    : inferenceFailed
                      ? 'var(--status-error-bg)'
                      : 'var(--status-stale-bg)',
                }}
              >
                <div className="font-semibold">
                  {inferenceFailed
                    ? 'Local AI server responded, but inference failed'
                    : llmTestResult.reachable
                      ? `Local AI is ready (${llmTestResult.installed_models.length} model${llmTestResult.installed_models.length === 1 ? '' : 's'} detected)`
                      : 'Local AI app not detected on this device'}
                </div>
                {llmTestResult.error && (
                  <div style={{ color: 'var(--status-error)' }}>{llmTestResult.error}</div>
                )}
                {llmTestResult.installed_models.length > 0 && (
                  <div style={{ color: 'var(--text-secondary)' }}>
                    Detected models: {llmTestResult.installed_models.join(', ')}
                  </div>
                )}
                {showCta && (
                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    {action === 'restart_ollama' ? (
                      <button
                        type="button"
                        data-testid="llm-restart-btn"
                        disabled={restartMutation.isPending}
                        onClick={() => restartMutation.mutate()}
                        className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
                        style={{ backgroundColor: 'var(--brand-primary)' }}
                      >
                        <RefreshCw className={`h-3 w-3 ${restartMutation.isPending ? 'animate-spin' : ''}`} />
                        <span>
                          {restartMutation.isPending
                            ? 'Restarting Local AI…'
                            : llmTestResult.resolution_label || 'Restart Local AI'}
                        </span>
                      </button>
                    ) : action === 'pull_model' ? (
                      <button
                        type="button"
                        data-testid="llm-resolution-pull-btn"
                        disabled={pullMutation.isPending}
                        onClick={() => pullMutation.mutate()}
                        className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
                        style={{ backgroundColor: 'var(--brand-primary)' }}
                      >
                        <Download className="h-3 w-3" />
                        <span>{llmTestResult.resolution_label || `Download ${llmModel}`}</span>
                      </button>
                    ) : action === 'disable_offline_mode' ? (
                      <button
                        type="button"
                        data-testid="llm-disable-offline-btn"
                        disabled={disableOfflineMutation.isPending}
                        onClick={() => disableOfflineMutation.mutate()}
                        className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
                        style={{ backgroundColor: 'var(--brand-primary)' }}
                      >
                        <span>{llmTestResult.resolution_label || 'Turn Off Strict Offline Mode'}</span>
                      </button>
                    ) : (
                      <>
                        <button
                          type="button"
                          data-testid="llm-retry-check-btn"
                          disabled={testLlmMutation.isPending}
                          onClick={() => testLlmMutation.mutate(undefined)}
                          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold cursor-pointer"
                          style={{
                            borderColor: 'var(--border-strong)',
                            backgroundColor: 'var(--bg-surface)',
                          }}
                        >
                          <RefreshCw className="h-3 w-3" />
                          <span>Retry Check</span>
                        </button>
                        {llmProvider === 'ollama' && (
                          <button
                            type="button"
                            data-testid="llm-restart-btn"
                            disabled={restartMutation.isPending}
                            onClick={() => restartMutation.mutate()}
                            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
                            style={{ backgroundColor: 'var(--brand-primary)' }}
                          >
                            <RefreshCw className={`h-3 w-3 ${restartMutation.isPending ? 'animate-spin' : ''}`} />
                            <span>
                              {restartMutation.isPending ? 'Restarting Local AI…' : 'Restart Local AI'}
                            </span>
                          </button>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })()}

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
                    placeholder="gemma4:e4b"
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
              onClick={() => {
                discoverMutation.mutate();
                testLlmMutation.mutate(undefined);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-60"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            >
              <RefreshCw className="h-3 w-3" />
              <span>{testLlmMutation.isPending ? 'Checking…' : 'Check Local AI'}</span>
            </button>
          )}
          <button
            type="button"
            data-testid="save-llm-btn"
            disabled={saveLlmMutation.isPending}
            onClick={() => saveLlmMutation.mutate(undefined)}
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
