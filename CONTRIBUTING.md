# Contributing to ForgeAgent

Thank you for contributing to ForgeAgent. Because security is our primary focus, all contributions must undergo linting, typing checks, and secret scanning prior to pull requests.

## Workflow Rules

### 1. Code Standards
- **Linting & Formatting**: Check your files with Ruff:
  ```bash
  ruff check .
  ruff format .
  ```
- **Type Checking**: Verify type safety using MyPy:
  ```bash
  mypy src/
  ```

### 2. Conventional Commits
All commit messages must follow the Conventional Commits specification:
- `feat: add new notepad tool`
- `fix: correct domain redirect validation`
- `docs: update security policies`
- `test: add policy symlink unit tests`

### 3. Secret Checking
Run Gitleaks locally prior to committing:
- Gitleaks scans are integrated into the pre-commit configuration and CI runner.
- Make sure secrets are not added to configuration or environment templates.
