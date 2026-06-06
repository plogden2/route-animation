# Implementation Plan: [FEATURE]

**Branch**: `[###-feature-name]` | **Date**: [DATE] | **Spec**: [link]

**Input**: Feature specification from `/specs/[###-feature-name]/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command. See `.specify/templates/plan-template.md` for the execution workflow.

## Summary

[Extract from feature spec: primary requirement + technical approach from research]

## Technical Context

**Language/Version**: [e.g., TypeScript 5.x, Python 3.11 or NEEDS CLARIFICATION]

**Primary Dependencies**: [e.g., map library, animation runtime or NEEDS CLARIFICATION]

**Storage**: [if applicable, e.g., GeoJSON files, IndexedDB or N/A]

**Testing**: [e.g., Playwright, Vitest, manual checklist or NEEDS CLARIFICATION]

**Target Platform**: [e.g., modern browsers (Chrome/Firefox/Safari latest) or NEEDS CLARIFICATION]

**Project Type**: [e.g., web library, SPA, embeddable widget or NEEDS CLARIFICATION]

**Performance Goals**: [e.g., 60 fps route playback, <200ms interaction p95 or NEEDS CLARIFICATION]

**Constraints**: [e.g., bundle size, CRS, prefers-reduced-motion or NEEDS CLARIFICATION]

**Scale/Scope**: [e.g., max route points, concurrent animations or NEEDS CLARIFICATION]

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Gate | Requirement | Status |
|------|-------------|--------|
| Spec-First | `spec.md` exists; this plan references it | ☐ Pass / ☐ Exception |
| Animation Quality | Frame-rate and geospatial accuracy targets stated in Technical Context | ☐ Pass / ☐ Exception |
| Incremental Scope | User stories independently testable; P1 MVP identified | ☐ Pass / ☐ Exception |
| Simplicity | New dependencies listed with justification (or none proposed) | ☐ Pass / ☐ Exception |
| Accessible Web | `prefers-reduced-motion` and keyboard access addressed in design | ☐ Pass / ☐ Exception |

Document any ☐ Exception rows in **Complexity Tracking** below with rationale.

## Project Structure

### Documentation (this feature)

```text
specs/[###-feature]/
├── plan.md              # This file (/speckit-plan output)
├── research.md          # Phase 0 output (/speckit-plan)
├── data-model.md        # Phase 1 output (/speckit-plan)
├── quickstart.md        # Phase 1 output (/speckit-plan)
├── contracts/           # Phase 1 output (/speckit-plan)
└── tasks.md             # Phase 2 output (/speckit-tasks - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
# Option 1: Single project (DEFAULT for route-animation)
src/
├── models/
├── services/
├── animation/
└── lib/

tests/
├── integration/
└── unit/

# Option 2: Web application (when frontend + backend detected)
frontend/
├── src/
└── tests/

backend/
├── src/
└── tests/
```

**Structure Decision**: [Document the selected structure and reference the real directories captured above]

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| [e.g., extra map SDK] | [current need] | [why lighter renderer insufficient] |
