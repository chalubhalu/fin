import { useRef, useState, type DragEvent } from 'react';
import { FileCheck2, Upload, X } from 'lucide-react';

interface FileDropzoneProps {
  accept?: string;
  maxSizeBytes?: number;
  maxFiles?: number;
  multiple?: boolean;
  selectedFile: File | null;
  selectedFiles?: File[];
  onFileSelect: (file: File | null) => void;
  onFilesSelect?: (files: File[]) => void;
  label?: string;
  hint?: string;
  disabled?: boolean;
  testId?: string;
  error?: string | null;
}

export function FileDropzone({
  accept,
  maxSizeBytes = 10 * 1024 * 1024,
  maxFiles = 20,
  multiple = false,
  selectedFile,
  selectedFiles = [],
  onFileSelect,
  onFilesSelect,
  label = 'Drag & drop file here, or click to browse',
  hint,
  disabled = false,
  testId,
  error,
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const dragCounter = useRef(0);
  const [isDragging, setIsDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const validateSingle = (file: File): string | null => {
    if (file.size === 0) return `${file.name}: Selected file is empty.`;
    if (file.size > maxSizeBytes) {
      const mb = Math.round(maxSizeBytes / (1024 * 1024));
      return `${file.name}: Exceeds ${mb} MB maximum size.`;
    }
    if (accept) {
      const allowed = accept
        .split(',')
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      const lowerName = file.name.toLowerCase();
      if (allowed.length > 0 && !allowed.some((ext) => lowerName.endsWith(ext))) {
        return `${file.name}: Unsupported file type. Allowed: ${allowed.join(', ')}`;
      }
    }
    return null;
  };

  const emitFiles = (files: File[]) => {
    setLocalError(null);
    if (!multiple) {
      const file = files[0] ?? null;
      if (!file) {
        onFileSelect(null);
        return;
      }
      const err = validateSingle(file);
      if (err) {
        setLocalError(err);
        return;
      }
      onFileSelect(file);
      return;
    }

    const merged = [...selectedFiles];
    const errors: string[] = [];
    for (const f of files) {
      if (merged.length >= maxFiles) {
        errors.push(`Maximum ${maxFiles} files per batch.`);
        break;
      }
      const err = validateSingle(f);
      if (err) {
        errors.push(err);
        continue;
      }
      if (!merged.some((existing) => existing.name === f.name && existing.size === f.size)) {
        merged.push(f);
      }
    }
    if (errors.length > 0) setLocalError(errors[0] ?? null);
    onFilesSelect?.(merged);
  };

  const handleDragEnter = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (disabled) return;
    dragCounter.current += 1;
    setIsDragging(true);
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (disabled) return;
    e.dataTransfer.dropEffect = 'copy';
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current = Math.max(0, dragCounter.current - 1);
    if (dragCounter.current === 0) {
      setIsDragging(false);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current = 0;
    setIsDragging(false);
    if (disabled) return;
    const dropped = Array.from(e.dataTransfer.files ?? []);
    emitFiles(dropped);
  };

  const shownError = error ?? localError;

  return (
    <div className="space-y-1.5">
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        aria-label={label}
        data-testid={testId}
        data-dragging={isDragging ? 'true' : 'false'}
        onClick={() => !disabled && inputRef.current?.click()}
        onKeyDown={(e) => {
          if (!disabled && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragEnter={handleDragEnter}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-5 text-center text-xs transition-colors ${
          disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'
        }`}
        style={{
          borderColor: shownError
            ? 'var(--status-error)'
            : isDragging
              ? 'var(--brand-primary)'
              : 'var(--border-strong)',
          backgroundColor: isDragging ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
          color: 'var(--text-secondary)',
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept={accept}
          multiple={multiple}
          disabled={disabled}
          className="hidden"
          onChange={(e) => {
            emitFiles(Array.from(e.target.files ?? []));
            e.target.value = '';
          }}
        />

        {!multiple && selectedFile ? (
          <div
            className="inline-flex items-center gap-2 rounded-full border px-3 py-1.5 font-medium"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-primary)',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <FileCheck2 className="h-4 w-4 shrink-0" style={{ color: 'var(--fin-gain)' }} />
            <span className="truncate max-w-[240px]">{selectedFile.name}</span>
            <button
              type="button"
              aria-label={`Clear ${selectedFile.name}`}
              onClick={() => emitFiles([])}
              className="rounded-full p-0.5 cursor-pointer hover:opacity-80"
              style={{ color: 'var(--text-muted)' }}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : (
          <>
            <Upload
              className="h-5 w-5"
              style={{ color: isDragging ? 'var(--brand-primary)' : 'var(--text-muted)' }}
            />
            <div className="font-medium" style={{ color: 'var(--text-primary)' }}>
              {isDragging ? (multiple ? 'Drop files to queue' : 'Drop file to upload') : label}
            </div>
            {hint && (
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                {hint}
              </div>
            )}
          </>
        )}
      </div>

      {multiple && selectedFiles.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-1" data-testid="queued-files-list">
          {selectedFiles.map((f, idx) => (
            <span
              key={`${f.name}-${f.size}-${idx}`}
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <FileCheck2 className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--fin-gain)' }} />
              <span className="truncate max-w-[200px]">{f.name}</span>
              <button
                type="button"
                aria-label={`Remove ${f.name}`}
                onClick={() => onFilesSelect?.(selectedFiles.filter((_, i) => i !== idx))}
                className="rounded-full p-0.5 cursor-pointer hover:opacity-80"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}

      {shownError && (
        <div role="alert" className="text-xs font-medium" style={{ color: 'var(--status-error)' }}>
          {shownError}
        </div>
      )}
    </div>
  );
}
