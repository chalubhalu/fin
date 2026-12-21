export function base64urlToArrayBuffer(value: string): ArrayBuffer {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/');
  const padLen = (4 - (padded.length % 4)) % 4;
  const base64 = padded + '='.repeat(padLen);
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

export function arrayBufferToBase64url(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]!);
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

export async function isBiometricsSupported(): Promise<boolean> {
  if (typeof window === 'undefined' || !window.isSecureContext) {
    return false;
  }
  if (
    typeof PublicKeyCredential === 'undefined' ||
    typeof navigator === 'undefined' ||
    !navigator.credentials
  ) {
    return false;
  }
  try {
    if (typeof PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable === 'function') {
      return await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
    }
    return true;
  } catch {
    return false;
  }
}

export function detectDeviceName(): string {
  if (typeof navigator === 'undefined') return 'This Device';
  const ua = navigator.userAgent || '';
  if (/iPhone/i.test(ua)) return 'iPhone · Face ID / Touch ID';
  if (/iPad/i.test(ua)) return 'iPad · Face ID / Touch ID';
  if (/Android/i.test(ua)) return 'Android · Biometrics';
  if (/Macintosh|Mac OS X/i.test(ua)) return 'Mac · Touch ID';
  if (/Windows/i.test(ua)) return 'Windows · Hello';
  return 'This Device';
}

type PrfExtensionResults = {
  prf?: {
    results?: {
      first?: ArrayBuffer;
    };
  };
};

function extractPrfOutput(credential: PublicKeyCredential): string | null {
  try {
    const ext = credential.getClientExtensionResults() as PrfExtensionResults;
    const first = ext?.prf?.results?.first;
    if (first instanceof ArrayBuffer && first.byteLength > 0) {
      return arrayBufferToBase64url(first);
    }
  } catch {
    // PRF extension unavailable on this browser/authenticator
  }
  return null;
}

export async function registerBiometricPasskey(
  options: Record<string, unknown>,
  prfSalt: string,
): Promise<{ credential: Record<string, unknown>; prfOutput: string | null }> {
  const challenge = base64urlToArrayBuffer(String(options['challenge'] ?? ''));
  const userObj = (options['user'] ?? {}) as Record<string, unknown>;
  const excludeList = Array.isArray(options['excludeCredentials'])
    ? (options['excludeCredentials'] as Array<Record<string, unknown>>)
    : [];

  const publicKey: PublicKeyCredentialCreationOptions = {
    ...(options as unknown as PublicKeyCredentialCreationOptions),
    challenge,
    user: {
      ...(userObj as unknown as PublicKeyCredentialUserEntity),
      id: base64urlToArrayBuffer(String(userObj['id'] ?? '')),
    },
    excludeCredentials: excludeList.map((item) => ({
      ...(item as unknown as PublicKeyCredentialDescriptor),
      id: base64urlToArrayBuffer(String(item['id'] ?? '')),
    })),
    extensions: {
      ...((options['extensions'] as Record<string, unknown> | undefined) ?? {}),
      prf: {
        eval: {
          first: base64urlToArrayBuffer(prfSalt),
        },
      },
    } as AuthenticationExtensionsClientInputs,
  };

  const cred = (await navigator.credentials.create({
    publicKey,
  })) as PublicKeyCredential | null;

  if (!cred) {
    throw new Error('Biometric registration was cancelled.');
  }

  const response = cred.response as AuthenticatorAttestationResponse;
  const serialized: Record<string, unknown> = {
    id: cred.id,
    rawId: arrayBufferToBase64url(cred.rawId),
    type: cred.type,
    authenticatorAttachment: cred.authenticatorAttachment ?? 'platform',
    response: {
      clientDataJSON: arrayBufferToBase64url(response.clientDataJSON),
      attestationObject: arrayBufferToBase64url(response.attestationObject),
      transports:
        typeof response.getTransports === 'function' ? response.getTransports() : ['internal'],
    },
  };

  return {
    credential: serialized,
    prfOutput: extractPrfOutput(cred),
  };
}

export async function authenticateBiometricPasskey(
  options: Record<string, unknown>,
  prfSalts: Record<string, string>,
): Promise<{ credential: Record<string, unknown>; prfOutput: string | null }> {
  const challenge = base64urlToArrayBuffer(String(options['challenge'] ?? ''));
  const allowList = Array.isArray(options['allowCredentials'])
    ? (options['allowCredentials'] as Array<Record<string, unknown>>)
    : [];

  const evalByCredential: Record<string, { first: ArrayBuffer }> = {};
  for (const [credId, salt] of Object.entries(prfSalts)) {
    evalByCredential[credId] = { first: base64urlToArrayBuffer(salt) };
  }

  const publicKey: PublicKeyCredentialRequestOptions = {
    ...(options as unknown as PublicKeyCredentialRequestOptions),
    challenge,
    allowCredentials: allowList.map((item) => ({
      ...(item as unknown as PublicKeyCredentialDescriptor),
      id: base64urlToArrayBuffer(String(item['id'] ?? '')),
    })),
    ...(Object.keys(evalByCredential).length > 0
      ? {
          extensions: {
            ...((options['extensions'] as Record<string, unknown> | undefined) ?? {}),
            prf: { evalByCredential },
          } as AuthenticationExtensionsClientInputs,
        }
      : {}),
  };

  const cred = (await navigator.credentials.get({
    publicKey,
  })) as PublicKeyCredential | null;

  if (!cred) {
    throw new Error('Biometric unlock was cancelled.');
  }

  const response = cred.response as AuthenticatorAssertionResponse;
  const serialized: Record<string, unknown> = {
    id: cred.id,
    rawId: arrayBufferToBase64url(cred.rawId),
    type: cred.type,
    authenticatorAttachment: cred.authenticatorAttachment ?? 'platform',
    response: {
      clientDataJSON: arrayBufferToBase64url(response.clientDataJSON),
      authenticatorData: arrayBufferToBase64url(response.authenticatorData),
      signature: arrayBufferToBase64url(response.signature),
      userHandle: response.userHandle ? arrayBufferToBase64url(response.userHandle) : null,
    },
  };

  return {
    credential: serialized,
    prfOutput: extractPrfOutput(cred),
  };
}
