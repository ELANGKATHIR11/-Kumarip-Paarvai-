import {getDict} from '../i18n/index';
import type {
  AciBandConfig,
  ActiveDlpInfo,
  AgentRun,
  Asset,
  AuditChainVerification,
  AuthLoginPayload,
  AuthLoginResponse,
  AuthUser,
  BlockSnapshotResponse,
  BudgetPlan,
  CitizenReport,
  ClearanceVerdict,
  ConditionBand,
  ContractorDurabilityRecord,
  HabitationGapRecord,
  Inspection,
  Kkh18ImportResponse,
  Kkh36WebhookResponse,
  Lang,
  ModelRegistryEntry,
  ProblemDetails,
  PublicAssetCardResponse,
  SchemeCode,
  SecurityThreatEvent,
  TenantBootstrapConfig,
  TenantSummary,
} from '../types/domain';

export class ApiProblemError extends Error {
  readonly status: number;
  readonly problem: ProblemDetails;
  readonly requestId: string;

  constructor(problem: ProblemDetails, requestId: string) {
    super(problem.detail || problem.title || `HTTP ${problem.status}`);
    this.name = 'ApiProblemError';
    this.status = problem.status;
    this.problem = problem;
    this.requestId = requestId;
  }
}

export function formatProblemMessage(error: unknown, lang: Lang): string {
  const dict = getDict(lang).errors;
  if (error instanceof ApiProblemError) {
    const detail = error.problem.detail?.trim();
    switch (error.status) {
      case 401:
        return detail ? `${dict.unauthorized}: ${detail}` : dict.unauthorized;
      case 403:
        return detail ? `${dict.forbiddenBlock}: ${detail}` : dict.forbiddenBlock;
      case 409:
        return detail ? `${dict.conflictSpoof}: ${detail}` : dict.conflictSpoof;
      case 429:
        return detail ? `${dict.rateLimited}: ${detail}` : dict.rateLimited;
      case 503:
        return detail ? `${dict.serviceDegraded}: ${detail}` : dict.serviceDegraded;
      default:
        return detail || error.problem.title || dict.genericError;
    }
  }
  if (error instanceof TypeError) {
    return dict.networkError;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return dict.genericError;
}

/**
 * Resolves the condition band dynamically from tenant bootstrap `aciBands`.
 */
export function resolveConditionBand(
  aci: number,
  aciBands?: readonly AciBandConfig[]
): ConditionBand {
  if (aciBands && aciBands.length > 0) {
    const sorted = [...aciBands].sort((a, b) => b.minAci - a.minAci);
    for (const bandCfg of sorted) {
      if (aci >= bandCfg.minAci && aci <= bandCfg.maxAci) {
        return bandCfg.band;
      }
    }
    return sorted[sorted.length - 1].band;
  }
  if (aci >= 80) return 'GOOD';
  if (aci >= 60) return 'FAIR';
  if (aci >= 40) return 'POOR';
  return 'CRITICAL';
}

export function getAciForYear(asset: Asset, year: number): number {
  const hist = asset.aciHistory as unknown;
  if (Array.isArray(hist)) {
    const snap = hist.find((s) => s && s.year === year);
    return snap ? snap.aci : asset.currentAci;
  }
  if (hist && typeof hist === 'object') {
    const val = (hist as Record<string, unknown>)[String(year)];
    if (typeof val === 'number') return val;
  }
  return asset.currentAci;
}

/**
 * Pure WGS84 Haversine distance in meters between two live coordinates.
 */
export function haversineMeters(
  lat1: number,
  lng1: number,
  lat2: number,
  lng2: number
): number {
  const earthRadiusMeters = 6371000;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return Math.round(earthRadiusMeters * c);
}

/**
 * Computes active Defect Liability Period (DLP) status from backend workHistory records.
 */
export function getActiveDlpInfo(
  asset: Asset,
  asOfDate: Date = new Date()
): ActiveDlpInfo {
  const asOfMs = asOfDate.getTime();
  let bestWork: Asset['workHistory'][number] | null = null;
  let maxRemaining = 0;

  for (const work of asset.workHistory) {
    const expiryMs = new Date(`${work.dlpExpiryDate}T23:59:59Z`).getTime();
    if (!Number.isNaN(expiryMs) && expiryMs > asOfMs) {
      const days = Math.ceil((expiryMs - asOfMs) / (1000 * 60 * 60 * 24));
      if (days > maxRemaining) {
        maxRemaining = days;
        bestWork = work;
      }
    }
  }

  return {
    isActive: bestWork !== null && maxRemaining > 0,
    workRecord: bestWork,
    remainingDays: maxRemaining,
  };
}

export function getTotalAssetSpendLakhs(asset: Asset): number {
  return Number(
    asset.workHistory.reduce((sum, w) => sum + w.costLakhs, 0).toFixed(1)
  );
}

/**
 * Validates dynamic backend media URLs to prevent XSS via javascript: or unsafe schemes.
 */
export function sanitizeMediaUrl(url: string | null | undefined): string | null {
  if (!url || typeof url !== 'string') return null;
  const trimmed = url.trim();
  if (!trimmed) return null;
  if (
    trimmed.startsWith('https://') ||
    trimmed.startsWith('http://') ||
    trimmed.startsWith('/') ||
    trimmed.startsWith('blob:') ||
    trimmed.startsWith('data:image/')
  ) {
    return trimmed;
  }
  return null;
}

export interface LiveApiClientOptions {
  apiBaseUrl: string;
  getAccessToken?: () => string | null;
  onRefreshToken?: () => Promise<string | null>;
  fetchImpl?: typeof fetch;
}

function generateRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export class LiveApiClient {
  private readonly apiBaseUrl: string;
  private readonly getAccessToken: () => string | null;
  private readonly onRefreshToken?: () => Promise<string | null>;
  private readonly fetchImpl: typeof fetch;
  private inflightRefresh: Promise<string | null> | null = null;

  constructor(options: LiveApiClientOptions) {
    this.apiBaseUrl = options.apiBaseUrl.replace(/\/+$/, '');
    this.getAccessToken = options.getAccessToken ?? (() => null);
    this.onRefreshToken = options.onRefreshToken;
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
  }

  getVectorTileUrlTemplate(): string {
    return `${this.apiBaseUrl}/api/v1/tiles/{z}/{x}/{y}.pbf`;
  }

  private async triggerSingleFlightRefresh(): Promise<string | null> {
    if (!this.onRefreshToken) return null;
    if (!this.inflightRefresh) {
      this.inflightRefresh = this.onRefreshToken().finally(() => {
        this.inflightRefresh = null;
      });
    }
    return this.inflightRefresh;
  }

  private async request<T>(
    path: string,
    init: {
      method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
      body?: unknown;
      skipAuth?: boolean;
      responseType?: 'json' | 'blob';
      headers?: Record<string, string>;
    } = {},
    allowRefreshRetry = true
  ): Promise<T> {
    const requestId = generateRequestId();
    const headers: Record<string, string> = {
      Accept: init.responseType === 'blob' ? '*/*' : 'application/json, application/problem+json',
      'X-Request-ID': requestId,
      ...(init.headers ?? {}),
    };

    const isFormData = typeof FormData !== 'undefined' && init.body instanceof FormData;
    if (init.body !== undefined && !isFormData) {
      headers['Content-Type'] = 'application/json';
    }

    if (!init.skipAuth) {
      const token = this.getAccessToken();
      if (token) {
        headers['Authorization'] = `Bearer ${token}`;
      }
    }

    const response = await this.fetchImpl(`${this.apiBaseUrl}${path}`, {
      method: init.method ?? 'GET',
      credentials: 'include',
      headers,
      body:
        init.body === undefined
          ? undefined
          : isFormData
            ? (init.body as FormData)
            : JSON.stringify(init.body),
    });

    // Single-flight 401 silent refresh retry
    if (response.status === 401 && !init.skipAuth && allowRefreshRetry && this.onRefreshToken) {
      const nextToken = await this.triggerSingleFlightRefresh();
      if (nextToken) {
        return this.request<T>(path, init, false);
      }
    }

    if (!response.ok) {
      let problem: ProblemDetails = {
        title: response.statusText || `HTTP ${response.status}`,
        status: response.status,
        requestId,
      };
      const contentType = response.headers.get('content-type') ?? '';
      if (contentType.includes('application/problem+json') || contentType.includes('application/json')) {
        try {
          const parsed = (await response.json()) as Partial<ProblemDetails> & {message?: string};
          problem = {
            type: parsed.type,
            title: parsed.title || problem.title,
            status: parsed.status ?? response.status,
            detail: parsed.detail || parsed.message,
            instance: parsed.instance,
            code: parsed.code,
            requestId: parsed.requestId || response.headers.get('x-request-id') || requestId,
          };
        } catch {
          // Keep status-derived ProblemDetails
        }
      }
      throw new ApiProblemError(problem, problem.requestId || requestId);
    }

    if (init.responseType === 'blob') {
      return (await response.blob()) as unknown as T;
    }

    if (response.status === 204) {
      return undefined as unknown as T;
    }

    return (await response.json()) as T;
  }

  // --- Auth & Tenant Discovery ---
  getPublicTenants(): Promise<TenantSummary[]> {
    return this.request<TenantSummary[]>('/api/v1/public/tenants', {skipAuth: true});
  }

  login(payload: AuthLoginPayload): Promise<AuthLoginResponse> {
    return this.request<AuthLoginResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: payload,
      skipAuth: true,
    });
  }

  refreshSession(): Promise<AuthLoginResponse> {
    return this.request<AuthLoginResponse>('/api/v1/auth/refresh', {
      method: 'POST',
      skipAuth: true,
    });
  }

  logout(): Promise<void> {
    return this.request<void>('/api/v1/auth/logout', {method: 'POST'});
  }

  getCurrentUser(): Promise<AuthUser> {
    return this.request<AuthUser>('/api/v1/auth/me');
  }

  // --- Bootstrap & GIS Assets ---
  getBootstrap(): Promise<TenantBootstrapConfig> {
    return this.request<TenantBootstrapConfig>('/api/v1/bootstrap');
  }

  listAssets(params?: {blockCode?: string; assetClass?: string; search?: string}): Promise<Asset[]> {
    const query = new URLSearchParams();
    if (params?.blockCode && params.blockCode !== 'ALL') query.set('block_code', params.blockCode);
    if (params?.assetClass) query.set('asset_class', params.assetClass);
    if (params?.search) query.set('q', params.search);
    const qs = query.toString();
    return this.request<Asset[]>(`/api/v1/assets${qs ? `?${qs}` : ''}`);
  }

  getAsset(uid: string): Promise<Asset> {
    return this.request<Asset>(`/api/v1/assets/${encodeURIComponent(uid)}`);
  }

  verifyAssetAci(uid: string, payload: {aci: number; note?: string}): Promise<Asset> {
    return this.request<Asset>(`/api/v1/assets/${encodeURIComponent(uid)}/verify-aci`, {
      method: 'PATCH',
      body: payload,
    });
  }

  // --- Field Offline Sync ---
  getBlockSnapshot(blockCode: string): Promise<BlockSnapshotResponse> {
    return this.request<BlockSnapshotResponse>(
      `/api/v1/sync/block-snapshot/${encodeURIComponent(blockCode)}`
    );
  }

  syncInspection(payload: Inspection): Promise<{inspectionId: string; asset: Asset}> {
    return this.request<{inspectionId: string; asset: Asset}>('/api/v1/sync/inspection', {
      method: 'POST',
      body: payload,
      headers: {'Idempotency-Key': payload.idempotencyKey},
    });
  }

  // --- Live Guardrail & PuLP Optimization ---
  checkSpatialClearance(payload: {
    assetUid: string;
    proposedScheme: SchemeCode;
  }): Promise<ClearanceVerdict> {
    return this.request<ClearanceVerdict>('/api/v1/guardrail/check-clearance', {
      method: 'POST',
      body: payload,
    });
  }

  optimizeBudget(payload: {
    budgetLakhs: number;
    blockCode?: string;
    assetUids?: string[];
  }): Promise<BudgetPlan> {
    return this.request<BudgetPlan>('/api/v1/analytics/optimize-budget', {
      method: 'POST',
      body: payload,
    });
  }

  // --- LangGraph AI Agents & Security Sentinel ---
  planMonsoonBudgetAgent(payload: {
    budgetLakhs: number;
    blockCode?: string;
    lang: Lang;
  }): Promise<AgentRun> {
    return this.request<AgentRun>('/api/v1/agents/plan-monsoon-budget', {
      method: 'POST',
      body: payload,
    });
  }

  listAgentRuns(): Promise<AgentRun[]> {
    return this.request<AgentRun[]>('/api/v1/agents/runs');
  }

  listSecurityThreats(): Promise<SecurityThreatEvent[]> {
    return this.request<SecurityThreatEvent[]>('/api/v1/security/threats');
  }

  verifyAuditChain(): Promise<AuditChainVerification> {
    return this.request<AuditChainVerification>('/api/v1/security/audit-chain/verify');
  }

  listModelRegistry(): Promise<ModelRegistryEntry[]> {
    return this.request<ModelRegistryEntry[]>('/api/v1/models/registry');
  }

  getFirewallStatus(): Promise<{
    status: string;
    rulesLoaded: number;
    ruleCategories: string[];
    inspectedRequests: number;
    blockedRequests: number;
  }> {
    return this.request('/api/v1/security/firewall/status');
  }

  getBlockchainStatus(): Promise<{
    tenantId: string;
    ledgerType: string;
    blockHeight: number;
    chainValid: boolean;
    merkleRoot: string;
    signatureAlgorithm: string;
  }> {
    return this.request('/api/v1/security/blockchain/status');
  }

  getAgentOpsMetrics(): Promise<{
    status: string;
    registeredAgents: string[];
    totalRuns: number;
    overallSuccessRate: number;
    p50LatencyMs: number;
    p95LatencyMs: number;
  }> {
    return this.request('/api/v1/agents/metrics');
  }

  triggerMlopsRetrain(records: Record<string, unknown>[] = []): Promise<{
    pipelineStatus: string;
    liveMapVersion: string;
    retrainedModel: {modelId: string; version: string; f1: number | null};
  }> {
    return this.request('/api/v1/mlops/ingest-and-retrain', {
      method: 'POST',
      body: JSON.stringify({records}),
    });
  }

  // --- Public Citizen QR Endpoints (Login-Free) ---
  getPublicAsset(qrToken: string): Promise<PublicAssetCardResponse> {
    return this.request<PublicAssetCardResponse>(
      `/api/v1/public/asset/${encodeURIComponent(qrToken)}`,
      {skipAuth: true}
    );
  }

  submitPublicAssetReport(
    qrToken: string,
    payload: {
      issueType: string;
      description: string;
      photoDataUrl?: string;
      lat: number | null;
      lng: number | null;
    }
  ): Promise<CitizenReport> {
    return this.request<CitizenReport>(
      `/api/v1/public/asset/${encodeURIComponent(qrToken)}/report`,
      {
        method: 'POST',
        body: payload,
        skipAuth: true,
      }
    );
  }

  // --- DRDA Ecosystem Interoperability ---
  importKkh18Survey(geojson: Record<string, unknown>): Promise<Kkh18ImportResponse> {
    return this.request<Kkh18ImportResponse>('/api/v1/integrations/kkh18/import-survey', {
      method: 'POST',
      body: geojson,
    });
  }

  submitKkh36WhatsappWebhook(payload: {
    assetUid: string;
    messageTa: string;
    senderPhone?: string;
  }): Promise<Kkh36WebhookResponse> {
    return this.request<Kkh36WebhookResponse>('/api/v1/integrations/kkh36/whatsapp-webhook', {
      method: 'POST',
      body: payload,
    });
  }

  listKkh24HabitationGaps(): Promise<HabitationGapRecord[]> {
    return this.request<HabitationGapRecord[]>('/api/v1/integrations/kkh24/habitation-gaps');
  }

  listKkh27ContractorDurability(): Promise<ContractorDurabilityRecord[]> {
    return this.request<ContractorDurabilityRecord[]>(
      '/api/v1/integrations/kkh27/contractor-durability'
    );
  }

  // --- Official Exports ---
  exportGramSabhaPdf(blockCode?: string): Promise<Blob> {
    const qs = blockCode && blockCode !== 'ALL' ? `?block_code=${encodeURIComponent(blockCode)}` : '';
    return this.request<Blob>(`/api/v1/exports/gram-sabha-pdf${qs}`, {responseType: 'blob'});
  }

  exportSastaAuditPack(format: 'csv' | 'json'): Promise<Blob> {
    return this.request<Blob>(`/api/v1/exports/sasta-audit-pack?format=${format}`, {
      responseType: 'blob',
    });
  }
}

export function createApiClient(options: LiveApiClientOptions): LiveApiClient {
  return new LiveApiClient(options);
}
