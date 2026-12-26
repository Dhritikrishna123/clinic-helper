// GENERATED FILE — DO NOT EDIT MANUALLY.
// Regenerate via: backend/.venv/Scripts/python backend/scripts/export_openapi.py

export interface AcceptInvitationRequest {
  token: string;
}

export interface AcceptInvitationResponse {
  branchIds: Array<string>;
  membershipId: string;
  organizationId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
  scopeVersion: number;
}

export interface AvailabilityResponse {
  capacity: number;
  mode: "SLOT" | "TOKEN";
  remainingCapacity: number;
  sessionId: string;
  slotStarts: Array<string>;
  status: "OPEN" | "PAUSED" | "CLOSED";
}

export interface BranchProjection {
  branchId: string;
  displayName: string;
  orgId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
}

export interface BreakInterval {
  endsAt: string;
  startsAt: string;
}

export interface ContextResponse {
  absoluteExpiresAt: string;
  accountId: string;
  activeBranchId: string | null;
  activeOrgId: string | null;
  availableBranches: Array<BranchProjection>;
  csrfToken: string;
  idleExpiresAt: string;
  mfaStrength: "phishing_resistant" | "standard";
  mfaVerifiedAt: string;
  realm: "platform" | "clinic";
  scopeVersion: number;
}

export interface ContextSelectRequest {
  branchId: string;
  orgId: string;
}

export interface CreateEngagementRequest {
  branchIds: Array<string>;
  defaultMode: "SLOT" | "TOKEN";
  feePaise: number;
  practitionerId: string;
}

export interface CreateLeaveRequest {
  endsAt: string;
  practitionerId: string;
  reason: string;
  startsAt: string;
}

export interface CreatePatientRequest {
  birthYear?: number | null;
  displayName: string;
  noPhoneReason?: string | null;
  phone?: string | null;
}

export interface CreatePractitionerRequest {
  displayName: string;
  registrationAuthority: string;
  registrationNumber: string;
}

export interface CreateSessionRequest {
  breaks?: Array<BreakInterval>;
  capacity: number;
  endsAt: string;
  engagementId: string;
  mode: "SLOT" | "TOKEN";
  slotMinutes?: number | null;
  startsAt: string;
}

export interface CreateTemplateRequest {
  capacity: number;
  endTimeLocal: string;
  engagementId: string;
  mode: "SLOT" | "TOKEN";
  slotMinutes?: number | null;
  startTimeLocal: string;
  weekday: number;
}

export interface DeskShellResponse {
  branchId: string;
  orgId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
  sessions: Array<Record<string, unknown>>;
}

export interface EngagementResponse {
  branchIds: Array<string>;
  defaultMode: "SLOT" | "TOKEN";
  displayName: string;
  engagementId: string;
  feePaise?: number | null;
  orgId: string;
  practitionerId: string;
  status: "ACTIVE" | "INACTIVE";
  version: number;
}

export interface EntitlementsInput {
  appointmentsEnabled?: boolean;
}

export interface HTTPValidationError {
  detail?: Array<ValidationError>;
}

export interface HealthResponse {
  status: string;
}

export interface InitialBranchInput {
  code: string;
  displayName: string;
}

export interface InitialOwnerInput {
  displayName: string;
  intendedRecipientHint: string;
}

export interface InvitationIssueRequest {
  branchIds: Array<string>;
  intendedRecipientHint: string;
  resendOfInvitationId?: string | null;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
}

export interface InvitationIssuedResponse {
  expiresAt: string;
  invitationId: string;
  replayed?: boolean;
  status?: string;
  token?: string | null;
}

export interface LeaveResponse {
  endsAt: string;
  leaveId: string;
  pausedSessionIds: Array<string>;
  practitionerId: string;
  startsAt: string;
}

export interface LogoutResponse {
  loggedOut: boolean;
}

export interface PatientCandidate {
  birthYear: number | null;
  displayName: string;
  localRef: string;
  patientId: string;
  phoneMasked: string | null;
}

export interface PatientResponse {
  birthYear: number | null;
  displayName: string;
  localRef: string;
  noPhoneReason: string | null;
  patientId: string;
  phoneMasked: string | null;
  version: number;
}

export interface PatientSearchRequest {
  query: string;
}

export interface PatientSearchResponse {
  candidates: Array<PatientCandidate>;
  truncated: boolean;
}

export interface PractitionerResponse {
  displayName: string;
  linkedAccountId: string | null;
  practitionerId: string;
  registrationAuthority: string;
  registrationNumber: string;
  verificationStatus: "PENDING" | "VERIFIED" | "SUSPENDED";
  version: number;
}

export interface ProvisionOrganizationRequest {
  displayName: string;
  entitlements: EntitlementsInput;
  initialBranch: InitialBranchInput;
  initialOwner: InitialOwnerInput;
  timezone?: string;
}

export interface ProvisionOrganizationResponse {
  branchId: string;
  invitationExpiresAt: string;
  invitationId: string;
  organizationId: string;
  redeemUrl?: string | null;
  replayed?: boolean;
}

export interface RevokeInvitationRequest {
  reason: string;
}

export interface RevokeInvitationResponse {
  invitationId: string;
  status?: string;
}

export interface RevokeMemberRequest {
  expectedVersion: number;
  reason: string;
  scope: "BRANCH" | "ORGANIZATION";
}

export interface RevokeMemberResponse {
  membershipId: string;
  revokedBranchIds: Array<string>;
  status: "ACTIVE" | "REVOKED";
  version: number;
}

export interface SessionResponse {
  branchId: string;
  capacity: number;
  endsAt: string;
  engagementId: string;
  mode: "SLOT" | "TOKEN";
  orgId: string;
  placeCount: number;
  serviceDate: string;
  sessionId: string;
  slotMinutes: number | null;
  slotStarts: Array<string>;
  startsAt: string;
  status: "OPEN" | "PAUSED" | "CLOSED";
  timezone: string;
  version: number;
}

export interface TemplateResponse {
  capacity: number;
  endTimeLocal: string;
  engagementId: string;
  mode: "SLOT" | "TOKEN";
  revision: number;
  slotMinutes: number | null;
  startTimeLocal: string;
  templateId: string;
  weekday: number;
}

export interface ValidationError {
  loc: Array<string | number>;
  msg: string;
  type: string;
}

export interface VerifyPractitionerRequest {
  expectedVersion: number;
  linkedAccountId?: string | null;
  status: "VERIFIED" | "SUSPENDED";
}
