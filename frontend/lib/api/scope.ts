/**
 * Client-side tenant/branch scope guard (S02, T11, IDN17).
 *
 * Ensures:
 * - Every scope switch or logout aborts in-flight requests.
 * - Responses carrying an older scopeVersion are discarded and never rendered.
 * - In-memory query caches are cleared before switching to another branch.
 */

export interface ScopedState<T> {
  scopeVersion: number;
  activeOrgId: string | null;
  activeBranchId: string | null;
  data: T | null;
}

export class ScopeController<T> {
  private scopeVersion = 0;
  private activeOrgId: string | null = null;
  private activeBranchId: string | null = null;
  private cache: Map<string, T> = new Map();
  private inFlight: AbortController | null = null;

  get currentVersion(): number {
    return this.scopeVersion;
  }

  get currentOrgId(): string | null {
    return this.activeOrgId;
  }

  get currentBranchId(): string | null {
    return this.activeBranchId;
  }

  beginRequest(): { signal: AbortSignal; capturedVersion: number } {
    if (this.inFlight !== null) {
      this.inFlight.abort();
    }
    this.inFlight = new AbortController();
    return {
      signal: this.inFlight.signal,
      capturedVersion: this.scopeVersion,
    };
  }

  /**
   * Apply a response only if its scopeVersion matches the active scope.
   * Returns false and discards the payload if it came from an older scope.
   */
  applyResponse(capturedVersion: number, key: string, payload: T): boolean {
    if (capturedVersion !== this.scopeVersion) {
      return false;
    }
    this.cache.set(key, payload);
    return true;
  }

  readCache(key: string): T | null {
    return this.cache.get(key) ?? null;
  }

  /**
   * Switch active organization/branch: abort in-flight calls, clear all cached
   * sensitive data, and advance scopeVersion so late old-scope responses are dropped.
   */
  switchScope(nextOrgId: string | null, nextBranchId: string | null, serverScopeVersion: number): void {
    if (this.inFlight !== null) {
      this.inFlight.abort();
      this.inFlight = null;
    }
    this.cache.clear();
    this.activeOrgId = nextOrgId;
    this.activeBranchId = nextBranchId;
    this.scopeVersion = Math.max(this.scopeVersion + 1, serverScopeVersion);
  }

  /** Clear all state on logout, 401, 403, or inaccessible 404. */
  clearAll(): void {
    this.switchScope(null, null, this.scopeVersion + 1);
  }
}
