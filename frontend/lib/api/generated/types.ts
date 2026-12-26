// GENERATED FILE — DO NOT EDIT MANUALLY.
// Regenerate via: backend/.venv/Scripts/python backend/scripts/export_openapi.py

export interface BranchProjection {
  branchId: string;
  displayName: string;
  orgId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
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

export interface DeskShellResponse {
  branchId: string;
  orgId: string;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
  sessions: Array<Record<string, unknown>>;
}

export interface HTTPValidationError {
  detail?: Array<ValidationError>;
}

export interface HealthResponse {
  status: string;
}

export interface InvitationIssueRequest {
  branchIds: Array<string>;
  intendedRecipientHint: string;
  resendOfInvitationId?: string | null;
  role: "OWNER" | "RECEPTION" | "DOCTOR";
}

export interface LogoutResponse {
  loggedOut: boolean;
}

export interface ValidationError {
  loc: Array<string | number>;
  msg: string;
  type: string;
}
