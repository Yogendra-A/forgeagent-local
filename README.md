# ForgeAgent

ForgeAgent is a production-grade, local-first Windows desktop AI agent. It allows natural-language command execution on a Windows 11 host (controlling approved apps like Notepad, File Explorer, and Playwright browsers) while maintaining absolute user control and security boundaries.

## Core Tenets
1. **Local-First & Private**: All tasks, databases, screenshots, logs, and reasoning models run locally on your machine. External web searches and Git sync remain strictly controlled.
2. **Untrusted Planner Isolation**: Any LLM-generated plan is strictly validated against a hardcoded schema and dynamic policy engine prior to running.
3. **Continuous Approval & Takeover**: Outbound traffic, clipboard reads, and file mutations request explicit authorization. Control can be immediately cancelled using the emergency stop chord (`Ctrl+Alt+Shift+X` or `Ctrl+Alt+Shift+Q`).

---

## Getting Started

### Prerequisites
- **Windows 11**
- **Python 3.12+**
- **Ollama**: Download and install [Ollama for Windows](https://ollama.com/). Pull models:
  ```bash
  ollama pull llama3.2
  ollama pull llava
  ```

### Installation
1. Clone this repository (ensure it is private).
2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
3. Install the dependencies and library components:
   ```bash
   pip install -e .
   ```
4. Setup Playwright dependencies:
   ```bash
   playwright install chromium
   ```

### Configuration
1. Copy the environment variables template:
   ```powershell
   copy .env.example .env
   ```
2. Configure settings inside your `.env` and `configs/config.yaml`. Set your approved workspace folder paths.

### Running the Dashboard
Start the local dashboard server:
```bash
python -m uvicorn apps.dashboard.main:app --host 127.0.0.1 --port 8000
```
Upon startup, a unique **Session Token** will be printed to the console. Copy this token to authenticate with the dashboard at `http://127.0.0.1:8000`.

---

## Development & Security
See the following for guidelines and details:
- [ARCHITECTURE.md](ARCHITECTURE.md) for module interactions and state machines.
- [SECURITY.md](SECURITY.md) for data flow safety policies and secret masking.
- [CONTRIBUTING.md](CONTRIBUTING.md) for formatting and conventional commits.
