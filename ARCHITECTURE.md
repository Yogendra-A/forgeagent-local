# ForgeAgent Architecture

ForgeAgent uses a modular, decoupled architecture where planning, policy checking, execution, and audits are strictly isolated from one another.

```
                  +-----------------------+
                  |      User Prompt      |
                  +-----------+-----------+
                              |
                              v
                  +-----------+-----------+
                  |        Planner        |
                  +-----------+-----------+
                              | (Parses as Pydantic Plan)
                              v
                  +-----------+-----------+
                  |     Policy Engine     |
                  +-----------+-----------+
                              | (Enforces Allowlists)
                              v
       +----------------------+----------------------+
       | (Requires Approval)                         | (Safe / Approved)
       v                                             v
+------+------+                              +-------+-------+
|  Dashboard  | (User Confirms / Token Auth) |   Executor    |
+------+------+                              +-------+-------+
       |                                             |
       +----------------------+----------------------+
                              v
                  +-----------+-----------+
                  |     Tool Registry     |
                  +-----+-----------+-----+
                        |           |
        +---------------+           +---------------+
        |                                           |
        v                                           v
+-------+-------+                           +-------+-------+
|   Desktop     |                           |    Browser    |
| (pywinauto)   |                           | (Playwright)  |
+-------+-------+                           +-------+-------+
        |                                           |
        +---------------+-----------+---------------+
                        |
                        v
                  +-----+-----------+-----+
                  |       Verifier        |
                  +-----------+-----------+
                              |
                              v
                  +-----------+-----------+
                  |    SQLite Memory      |
                  +-----------------------+
```

## Key Components

### 1. Planner (`src/forge_agent/agent/planner.py`)
Converts the user command into a series of short, explicit task steps. The output is parsed into Pydantic models. In dry-run mode, the plan is saved and shown without executing actions.

### 2. Policy Engine (`src/forge_agent/policy/engine.py`)
Enforces boundaries on:
- **Filesystem**: Resolves path structures (`Path.resolve()`) and rejects symlinks or junctions that attempt directory escape.
- **Browser Domain Allowlist**: Re-evaluated on every redirect, new tab, and navigation.
- **Action Budgets**: Enforces limits on action counts and per-task elapsed time.
- **Outbound Data**: Forms, downloads, clipboard reads, and external uploads must be approved by the user.

### 3. State-Machine Executor (`src/forge_agent/agent/executor.py`)
Directs the life-cycle of a task using the state transitions:
`queued` -> `planned` -> `awaiting_approval` -> `executing` -> `verified` | `failed` | `cancelled`

### 4. Desktop Automation (`src/forge_agent/desktop/automation.py`)
Directly controls Windows 11 UI (Notepad, File Explorer) natively using `pywinauto`. Disallows coordinate-based inputs unless validated by explicit consent. Monitored by a thread listening for global emergency hotkeys (`Ctrl+Alt+Shift+X` and `Ctrl+Alt+Shift+Q`).

### 5. Persistent Browser (`src/forge_agent/browser/automation.py`)
Keeps a persistent, managed Playwright browser session active throughout the lifecycle of multi-step task execution.

### 6. Verifier (`src/forge_agent/agent/verifier.py`)
Ensures target outcome verification (checking DOM status, file output, or UI control text state) before proceeding or completing a task.
