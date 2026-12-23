async function fetchAuthenticatedDocumentBlob(docId: string): Promise<Blob> {
  const url = `/api/v1/documents/${encodeURIComponent(docId)}/content`;
  const res = await fetch(url, { credentials: 'include' });
  if (res.status === 401) {
    throw new Error('Session expired — please unlock vault again.');
  }
  if (!res.ok) {
    throw new Error(`Unable to load document (${res.status}).`);
  }
  return res.blob();
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = blobUrl;
  a.download = filename || 'document';
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => {
    URL.revokeObjectURL(blobUrl);
  }, 5000);
}

/**
 * Fetches an encrypted document with credentials: 'include' and triggers a local Blob download.
 */
export async function downloadAuthenticatedDocument(docId: string, filename: string): Promise<void> {
  const blob = await fetchAuthenticatedDocumentBlob(docId);
  triggerBlobDownload(blob, filename);
}

/**
 * Fetches an encrypted document with credentials: 'include' and opens via Web Share Level 2
 * (on mobile PWA when supported) or a Blob URL / download fallback — never raw Custom Tab navigation.
 */
export async function openOrShareAuthenticatedDocument(
  docId: string,
  filename: string,
  title?: string,
): Promise<void> {
  const blob = await fetchAuthenticatedDocumentBlob(docId);
  const safeName = filename || 'document';
  if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
    try {
      const file = new File([blob], safeName, {
        type: blob.type || 'application/octet-stream',
      });
      if (typeof navigator.canShare === 'function' && navigator.canShare({ files: [file] })) {
        await navigator.share({
          files: [file],
          title: title || safeName,
        });
        return;
      }
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') {
        return;
      }
      // Fall through to Blob URL / download fallback
    }
  }

  const blobUrl = URL.createObjectURL(blob);
  const opened = typeof window !== 'undefined' ? window.open(blobUrl, '_blank', 'noopener,noreferrer') : null;
  if (!opened) {
    triggerBlobDownload(blob, safeName);
  } else {
    window.setTimeout(() => {
      URL.revokeObjectURL(blobUrl);
    }, 60_000);
  }
}
