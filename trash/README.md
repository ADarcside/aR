# trash/

Files taken out of the live code but kept on purpose, so nothing is lost. Nothing here is built, tested or shipped.

| File | Was | Why it moved |
|---|---|---|
| `viewer-layout/proof.ts` | `viewer/src/layout/proof.ts`, loaded by `?rearrange=proof` in dev builds | Phase 0 test harness for moving furniture. All rearrange phases are live now and nothing used it. To bring it back, move it to `viewer/src/layout/` and restore the dev-only hook in `main.ts` from git history. |
| `docs/ui-audit.md` | `docs/ui-audit.md` | Round 2 UI audit from 1 Nov. All its fixes are done and nothing links to it. |
