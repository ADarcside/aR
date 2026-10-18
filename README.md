# Namma Space

Namma Space is a phone-capture-to-browser Gaussian Splat reconstruction and walkthrough pipeline for real spaces.

## Architecture Overview

- **Browser Viewer**: Zero-install web viewer built with Vanilla TypeScript, Three.js, Spark, and Vite.
- **Tools Environment**: Python 3.12 environment (`env-tools`) for validation, frame selection, COLMAP coordinate alignment, RANSAC floor estimation, and navigation grid generation.
- **Training Environment**: Python 3.10 environment (`env-train`) for Nerfstudio Splatfacto training.
- **Data Contracts**: Shared schemas and validators communicating via versioned JSON files (`schema_version: 1`).

## Development & IDE Setup

### Python & WSL Setup

The Python pipeline and tools environment (`env-tools`) run inside **WSL (Windows Subsystem for Linux)**.

> [!NOTE]
> When using VS Code on Windows, open this repository using the **VS Code WSL extension** (`code .` from inside your WSL terminal, or select *WSL: Connect to WSL* in VS Code). This ensures VS Code uses the WSL Python interpreter at `env-tools/bin/python` for IntelliSense, linting, and test discovery without requiring Python tooling installed on the Windows host.

### Running Tests

- **Viewer & Contract Type Tests (Vitest & TypeScript)**:
  ```bash
  cd viewer
  npm run typecheck   # Typecheck both src and tests
  npm test            # Run Vitest test suite
  ```

- **Pipeline Contract Tests (pytest)**:
  Run inside WSL from the repository root:
  ```bash
  ./env-tools/bin/pytest
  ```
