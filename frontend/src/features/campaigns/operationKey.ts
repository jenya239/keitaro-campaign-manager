const STORAGE_KEY = "kcm.create.idempotency";

type StoredKey = { key: string; fingerprint: string };

function mint(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `key-${Date.now()}`;
}

function read(): StoredKey | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed: unknown = JSON.parse(raw);
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      "key" in parsed &&
      "fingerprint" in parsed &&
      typeof parsed.key === "string" &&
      typeof parsed.fingerprint === "string" &&
      parsed.key.length > 0
    ) {
      return { key: parsed.key, fingerprint: parsed.fingerprint };
    }
  } catch {
    return null;
  }
  return null;
}

export function operationKey(body: Record<string, unknown>): string {
  const fingerprint = JSON.stringify(body);
  const stored = read();
  if (stored && stored.fingerprint === fingerprint) {
    return stored.key;
  }
  const key = mint();
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ key, fingerprint }));
  } catch {
    return key;
  }
  return key;
}

export function clearOperationKey(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // A private browsing mode can refuse storage. The next submit mints a key.
  }
}
