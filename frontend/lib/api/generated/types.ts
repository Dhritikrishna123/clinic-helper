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

export interface Account {
  applications: Array<app__modules__identity__workspaces__Entry>;
  sessions: Array<Login>;
}

export interface Activity {
  action: string;
  actor: string | null;
  outcome: string;
  time: string;
}

export interface Application {
  detail: string;
  kind: "CLINIC" | "DOCTOR";
  name: string;
  reference: string;
}

export interface AvailabilityResponse {
  capacity: number;
  feePaise?: number | null;
  mode: "SLOT" | "TOKEN";
  remainingCapacity: number;
  sessionId: string;
  slotStarts: Array<string>;
  status: "OPEN" | "PAUSED" | "CLOSED";
}

export interface BranchInput {
  code: string;
  name: string;
}

export interface BranchProjection {
  branchId: string;
  displayName: string;
  orgId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
}

export interface BranchTeam {
  invitations: Array<InvitationSummary>;
  members: Array<MemberSummary>;
}

export interface BreakInterval {
  endsAt: string;
  startsAt: string;
}

export interface Cancel {
  expectedVersion: number;
  reason: "PATIENT_REQUEST" | "CLINIC_CLOSURE" | "DUPLICATE" | "OTHER" | "LEFT_BEFORE_CALL";
  targetStatus: string;
}

export interface ChangeSession {
  expectedVersion: number;
  status: "OPEN" | "PAUSED" | "CLOSED";
}

export interface Command {
  action: "COLLECT" | "REQUEST" | "APPROVE" | "REJECT" | "CLAIM" | "REVERSE" | "UNCERTAIN" | "RESUME";
  amountPaise: number;
  appointmentVersion: number;
  claimId?: string | null;
  expectedVersion: number;
  method?: "CASH" | "UPI" | null;
  reason?: string | null;
  reference?: string | null;
  verified?: boolean;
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
  platformCapabilities?: Array<string>;
  realm: "platform" | "clinic";
  recentBranchId?: string | null;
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

export interface DeskSession {
  capacity: number;
  delayMinutes: number;
  endsAt: string;
  mode: string;
  practitioner: string;
  remainingCapacity: number;
  sessionId: string;
  startsAt: string;
  status: string;
}

export interface DeskShellResponse {
  branchId: string;
  orgId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
  sessions: Array<DeskSession>;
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

export interface GenerateRequest {
  fromDate: string;
  throughDate: string;
}

export interface GeneratedSessions {
  sessionIds: Array<string>;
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

export interface InvitationSummary {
  expiresAt: string;
  invitationId: string;
  recipient: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
}

export interface Item {
  detail: string;
  id: string;
  name: string;
  status: string;
  version: number;
}

export interface LeaveResponse {
  endsAt: string;
  leaveId: string;
  pausedSessionIds: Array<string>;
  practitionerId: string;
  startsAt: string;
}

export interface Login {
  active: string;
  current: boolean;
  id: string;
  started: string;
  strength: string;
}

export interface LogoutResponse {
  loggedOut: boolean;
}

export interface Lookup {
  key: string;
  operation: "patient.create" | "appointment.create" | "appointment.cancel" | "appointment.move";
}

export interface MemberSummary {
  accountId: string;
  membershipId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
  version: number;
}

export interface Move {
  expectedFeePaise: number;
  expectedVersion: number;
  sessionId: string;
  slotStart?: string | null;
}

export interface MoveResult {
  appointmentId: string;
  feePaise: number;
  previousAppointmentId: string;
  sessionId: string;
  slotStart?: string | null;
  status: "CONFIRMED" | "CANCELLED";
  tokenNumber?: number | null;
  version: number;
}

export interface Outcome {
  redeemUrl?: string | null;
  status: string;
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
  cursor?: string | null;
  query: string;
}

export interface PatientSearchResponse {
  candidates: Array<PatientCandidate>;
  nextCursor?: string | null;
  truncated: boolean;
}

export interface PaymentReceipt {
  action: string;
  id: string;
  version: number;
}

export interface PaymentVisit {
  allowAlternate: boolean;
  appointmentId: string;
  appointmentVersion: number;
  canApprove: boolean;
  canRequest: boolean;
  claimId: string | null;
  collectedAt: string | null;
  displayName: string;
  feePaise: number;
  localRef: string;
  method: "CASH" | "UPI" | null;
  methods: Array<"CASH" | "UPI">;
  practitioner: string;
  reason: string | null;
  receipt: string | null;
  refundReceipt: string | null;
  serviceDay: string;
  state: string;
  status: string;
  timing: string;
  version: number;
}

export interface Policy {
  allowAlternate?: boolean;
  dual?: boolean;
  enabled?: boolean;
  evidence?: boolean;
  methods?: Array<"CASH" | "UPI">;
  ownerOnly?: boolean;
  split?: Split;
  timing?: "BEFORE_CONSULTATION" | "AFTER_CONSULTATION" | "FLEXIBLE";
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

export interface QueueCommand {
  action: "CHECK_IN" | "CALL_NEXT" | "COMPLETE" | "NO_SHOW" | "DELAY";
  appointmentId?: string | null;
  delayMinutes?: number | null;
  expectedVersion: number;
}

export interface QueueItem {
  appointmentId: string;
  canNoShow: boolean;
  displayName: string;
  localRef: string;
  paymentHint?: string | null;
  slotStart?: string | null;
  status: string;
  tokenNumber?: number | null;
  version: number;
}

export interface QueueResult {
  action: "CHECK_IN" | "CALL_NEXT" | "COMPLETE" | "NO_SHOW" | "DELAY";
  status: string;
  version: number;
}

export interface QueueView {
  delayMinutes: number;
  items: Array<QueueItem>;
  sessionId: string;
  status: string;
  version: number;
}

export interface Receipt {
  appointmentId?: string | null;
  code?: string | null;
  patientId?: string | null;
  status?: string | null;
  statusCode: number;
  version?: number | null;
}

export interface Report {
  day: string;
  entries: Array<app__modules__finance__report__Entry>;
  rows: Array<Totals>;
  total: Totals;
}

export interface Reserve {
  expectedFeePaise: number;
  patientId: string;
  sessionId: string;
  slotStart?: string | null;
  source: "PHONE" | "WALK_IN";
}

export interface Result {
  affected: number;
  version: number;
}

export interface Review {
  decision: "APPROVE" | "DECLINE";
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

export interface SessionResult {
  sessionId: string;
  status: string;
  version: number;
}

export interface Settings {
  branch?: Record<string, unknown>;
  clinic?: Policy;
  doctors?: Record<string, unknown>;
  version?: number;
}

export interface Split {
  mode?: "OFF" | "PERCENT" | "DOCTOR_FIXED" | "CLINIC_FIXED";
  value?: number;
}

export interface Summary {
  activity: Array<Activity>;
  branches: number;
  capabilities: Array<string>;
  items: Array<Item>;
  more: boolean;
  organizations: number;
  paused: number;
  pending: number;
  verified: number;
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

export interface Totals {
  bookedPaise?: number;
  clinicPaise?: number;
  collectedPaise?: number;
  completed?: number;
  doctorPaise?: number;
  netPaise?: number;
  outstandingPaise?: number;
  practitioner: string;
  reversedPaise?: number;
  reviewCount?: number;
  unallocatedPaise?: number;
  unearnedPaise?: number;
  visits?: number;
}

export interface ValidationError {
  ctx?: Record<string, unknown>;
  input?: unknown;
  loc: Array<string | number>;
  msg: string;
  type: string;
}

export interface VerifyPractitionerRequest {
  expectedVersion: number;
  linkedAccountId?: string | null;
  status: "VERIFIED" | "SUSPENDED";
}

export interface Visit {
  appointmentId: string;
  feePaise: number;
  sessionId: string;
  slotStart?: string | null;
  status: "CONFIRMED" | "CANCELLED";
  tokenNumber?: number | null;
  version: number;
}

export interface Visits {
  items: Array<PaymentVisit>;
}

export interface app__modules__finance__policy__Change {
  engagementId?: string | null;
  expectedVersion: number;
  scope: "CLINIC" | "BRANCH" | "DOCTOR";
  values: Record<string, unknown> | null;
}

export interface app__modules__finance__report__Entry {
  action: string;
  amountPaise: number;
  collector: string;
  id: string;
  method: string;
  postedAt: string;
  practitioner: string;
}

export interface app__modules__identity__platform__Change {
  action: "pause" | "restore" | "revoke";
  expectedVersion: number;
}

export interface app__modules__identity__workspaces__Entry {
  accountId: string;
  detail: string;
  id: string;
  kind: "CLINIC" | "DOCTOR";
  name: string;
  reference: string;
  resultId: string | null;
  status: string;
}
