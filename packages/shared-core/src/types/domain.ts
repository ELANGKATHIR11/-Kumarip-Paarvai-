export type Lang = 'ta' | 'en';

export type UserRole = 'DRDA_ADMIN' | 'BLOCK_ENGINEER' | 'FIELD_STAFF';

export type AssetClass =
  | 'RURAL_ROAD'
  | 'OHT'
  | 'DRAIN'
  | 'PUBLIC_BUILDING'
  | 'POND_TANK'
  | 'STREETLIGHT';

export type ConditionBand = 'GOOD' | 'FAIR' | 'POOR' | 'CRITICAL';

export type SchemeCode = string;

export interface PointGeometry {
  type: 'Point';
  coordinates: [number, number];
}

export interface LineStringGeometry {
  type: 'LineString';
  coordinates: [number, number][];
}

export interface PolygonGeometry {
  type: 'Polygon';
  coordinates: [number, number][][];
}

export type AssetGeometry = PointGeometry | LineStringGeometry | PolygonGeometry;

export interface TenantSummary {
  id: string;
  nameTa: string;
  nameEn: string;
  districtLgdCode: string;
}

export interface AuthUser {
  userId: string;
  email: string;
  fullName: string;
  role: UserRole;
  tenantId: string;
  assignedBlockCode: string | null;
}

export interface AuthLoginPayload {
  email: string;
  password: string;
  tenantId: string;
}

export interface AuthLoginResponse {
  accessToken: string;
  expiresInSeconds: number;
  user: AuthUser;
}

export interface BlockMetadata {
  code: string;
  nameTa: string;
  nameEn: string;
  bbox: [number, number, number, number];
  center: [number, number];
  zoom: number;
}

export interface SchemeMetadata {
  code: string;
  nameTa: string;
  nameEn: string;
}

export interface AciBandConfig {
  band: ConditionBand;
  minAci: number;
  maxAci: number;
  hexColor: string;
  labelTa: string;
  labelEn: string;
}

export interface TenantCapabilities {
  monsoonBudgetAgent: boolean;
  securitySentinel: boolean;
  vectorTiles: boolean;
  kkh18Import: boolean;
  kkh36Webhook: boolean;
}

export interface TenantBootstrapConfig {
  tenantId: string;
  districtNameTa: string;
  districtNameEn: string;
  govtBannerTa: string;
  govtBannerEn: string;
  mapBbox: [number, number, number, number];
  defaultCenter: [number, number];
  defaultZoom: number;
  vectorTileUrlTemplate: string;
  blocks: BlockMetadata[];
  schemes: SchemeMetadata[];
  aciBands: AciBandConfig[];
  snapshotYears: number[];
  capabilities: TenantCapabilities;
  syncedAt?: string;
}

export interface WorkRecord {
  id: string;
  scheme: SchemeCode;
  year: number;
  titleTa: string;
  titleEn: string;
  costLakhs: number;
  contractor: string;
  contractorId: string;
  dlpYears: number;
  dlpExpiryDate: string;
  billStatus: 'PAID' | 'FINAL_BILL_PENDING' | 'PART_PAID';
  completedDate: string;
}

export interface AciSnapshot {
  year: number;
  aci: number;
}

export interface ShapFactor {
  key: string;
  labelTa: string;
  labelEn: string;
  contribution: number;
}

export interface Inspection {
  id: string;
  assetUid: string;
  inspectorRole: UserRole;
  timestamp: string;
  observedAci: number;
  voiceNoteTa: string;
  photoDataUrl?: string;
  originalSizeKb?: number;
  compressedSizeKb?: number;
  blurScore?: number;
  brightnessScore?: number;
  lat: number | null;
  lng: number | null;
  status: 'QUEUED' | 'UPLOADING' | 'SYNCED' | 'FAILED';
  errorDetail?: string;
  idempotencyKey: string;
}

export interface Asset {
  uid: string;
  qrToken: string;
  assetClass: AssetClass;
  nameTa: string;
  nameEn: string;
  blockCode: string;
  blockTa: string;
  blockEn: string;
  panchayatTa: string;
  panchayatEn: string;
  habitationTa: string;
  habitationEn: string;
  geometry: AssetGeometry;
  centroid: [number, number];
  currentAci: number;
  verifiedByHuman?: boolean;
  verifiedNote?: string;
  monsoonFailureRisk: number;
  coastalExposure: boolean;
  estimatedRepairLakhs: number;
  citizensServed: number;
  lengthOrCapacityTa: string;
  lengthOrCapacityEn: string;
  photoUrl: string | null;
  lastInspectedDate: string | null;
  aciHistory: AciSnapshot[];
  shapFactors: ShapFactor[];
  workHistory: WorkRecord[];
  importedFrom?: 'KKH-18' | 'KKH-36';
}

export interface ActiveDlpInfo {
  isActive: boolean;
  workRecord: WorkRecord | null;
  remainingDays: number;
}

export type ClearanceStatus = 'RED_DLP_LOCKOUT' | 'AMBER_DUPLICATE_RISK' | 'GREEN_CLEARED';

export interface ClearanceVerdict {
  status: ClearanceStatus;
  assetUid: string;
  proposedScheme: SchemeCode;
  conflictingWork?: WorkRecord;
  conflictingAssetUid?: string;
  remainingDlpDays: number;
  overlapDistanceMeters?: number;
  potentialSavingsLakhs: number;
  reasonTa: string;
  reasonEn: string;
}

export interface BudgetPlanItem {
  asset: Asset;
  costLakhs: number;
  riskReductionPoints: number;
  citizensImpacted: number;
  priorityScore: number;
}

export interface BudgetPlan {
  budgetLakhs: number;
  allocatedLakhs: number;
  remainingLakhs: number;
  selectedItems: BudgetPlanItem[];
  skippedDlpAssets: Asset[];
  totalRiskReductionPct: number;
  totalCitizensImpacted: number;
  solverEngine?: string;
}

export interface CitizenReport {
  id: string;
  trackingId: string;
  assetUid: string;
  qrToken: string;
  issueType: string;
  description: string;
  photoDataUrl?: string;
  lat: number | null;
  lng: number | null;
  createdAt: string;
  status: 'SUBMITTED' | 'QUEUED_OFFLINE';
}

export interface PublicAssetCardResponse {
  asset: Asset;
  recentReports: CitizenReport[];
  govtBannerTa?: string;
  govtBannerEn?: string;
}

export interface HabitationGapRecord {
  id: string;
  blockTa: string;
  blockEn: string;
  habitationTa: string;
  habitationEn: string;
  population: number;
  missingClass: AssetClass;
  distanceToNearestMeters: number;
  gapSeverity: 'HIGH' | 'MEDIUM' | 'LOW';
  recommendedScheme: SchemeCode;
}

export interface ContractorDurabilityRecord {
  contractorId: string;
  contractorName: string;
  worksCompleted: number;
  totalValueLakhs: number;
  avgAciAfter24Months: number;
  activeDlpCount: number;
  dlpBreaches: number;
  durabilityGrade: 'A' | 'B' | 'C' | 'D';
}

export interface AgentToolTrace {
  toolName: string;
  durationMs: number;
  status: 'OK' | 'ERROR';
  inputSummary: string;
  outputSummary: string;
}

export interface AgentRun {
  id: string;
  agentName: string;
  status: 'COMPLETED' | 'RUNNING' | 'FAILED';
  initiatedBy: string;
  startedAt: string;
  completedAt?: string | null;
  latencyMs: number;
  budgetCapLakhs?: number | null;
  summaryTa: string;
  summaryEn: string;
  toolTraces: AgentToolTrace[];
}

export interface SecurityThreatEvent {
  id: string;
  eventType:
    | 'PHASH_REPLAY'
    | 'GPS_TELEPORT'
    | 'ISOLATION_FOREST_ANOMALY'
    | 'BLOCK_SCOPE_DENIED'
    | 'RATE_LIMIT';
  severity: 'HIGH' | 'MEDIUM' | 'LOW';
  actorEmail?: string | null;
  assetUid?: string | null;
  anomalyScore?: number | null;
  detectedAt: string;
  detailsTa: string;
  detailsEn: string;
  blocked: boolean;
}

export interface AuditChainVerification {
  valid: boolean;
  verifiedEntries: number;
  headHash: string;
  checkedAt: string;
  brokenAtIndex?: number | null;
  messageTa: string;
  messageEn: string;
}

export interface ModelRegistryEntry {
  modelId: string;
  name: string;
  version: string;
  task: string;
  rocAuc: number;
  f1Score?: number | null;
  trainedAt: string;
  status: 'ACTIVE' | 'SHADOW' | 'DEPRECATED';
}

export interface ProblemDetails {
  type?: string;
  title: string;
  status: number;
  detail?: string;
  instance?: string;
  code?: string;
  requestId?: string;
}

export interface BlockSnapshotResponse {
  blockCode: string;
  syncedAt: string;
  assets: Asset[];
}

export interface Kkh18ImportResponse {
  importedCount: number;
  updatedCount: number;
  assets: Asset[];
}

export interface Kkh36WebhookResponse {
  logId: string;
  assetUid: string;
  status: string;
  receivedAt: string;
}

export interface GisDashboardProps {
  lang: Lang;
  user: AuthUser;
  bootstrap: TenantBootstrapConfig | null;
  apiBaseUrl: string;
  getAccessToken: () => string | null;
  onRefreshToken: () => Promise<string | null>;
  initialAssetUid?: string | null;
  isOnline: boolean;
  cachedAssets: Asset[];
  onAssetsLoaded?: (assets: Asset[]) => void;
  onNavigateToField: (assetUid: string) => void;
  onNavigateToCitizenCard: (qrToken: string) => void;
  onNavigateToReports?: () => void;
  onToast: (message: string, tone: 'info' | 'success' | 'warning' | 'error') => void;
}

export interface MountedGisApp {
  updateProps: (next: GisDashboardProps) => void;
  unmount: () => void;
}
