# ForgeAgent Security Policy

ForgeAgent enforces strict safety guarantees to protect your local environment and prevent malicious actions.

## Core Rules

### 1. Default-Deny Policy
No destructive action, code invocation, or outbound data request is allowed unless it satisfies the following policies:
- Folder actions must reside within allowlisted directories.
- Browser traffic must resolve to allowlisted domains.
- Native applications must be on the allowed application registry.

### 2. Approval Expiry and Binding
- approvals expire after 5 minutes of inactivity, moving the task to `cancelled` or `failed`.
- Approvals are tied to a cryptographic hash of:
  `task_id` + `action_name` + `arguments` + `current screenshot`.
  Any change to these values invalidates the approval, requesting a new consent screen.

### 3. Outbound Data & Downloads
- All external uploads, clipboard reads, form submissions, and external sending of local files require explicit confirmation.
- Webpage redirects, navigation, and downloads are validated at runtime.
- Downloads are disabled by default, and files are never auto-opened or executed.

### 4. Filesystem Traversal Protections
- All file paths are fully resolved with `pathlib.Path.resolve()`.
- Symlinks, junctions, and reparse points pointing outside approved folders are blocked.

### 5. Local Dashboard Hardening
- Auth token: Generated at server boot. API routes require authorization header validation.
- Host header validation to mitigate DNS rebinding.
- CORS disabled to block cross-origin requests from malicious local browser contexts.

### 6. Logging and Masking
- All passwords, API keys, credentials, cookies, and tokens are scanned and replaced with `[MASKED]` before writing logs or recording database rows.
