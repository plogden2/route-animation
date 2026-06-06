<!--
Sync Impact Report
- Version change: (none) → 1.0.0
- Modified principles: N/A (initial ratification)
- Added sections: Core Principles (5), Technical Constraints, Quality Standards & Non-Goals, Governance
- Removed sections: none
- Templates:
  - .specify/templates/constitution-template.md ✅ created (baseline copy)
  - .specify/templates/plan-template.md ✅ updated (Constitution Check gates)
  - .specify/templates/spec-template.md ✅ created (baseline, aligned)
  - .specify/templates/tasks-template.md ✅ created (baseline, aligned)
  - .specify/templates/commands/*.md ⚠ pending (directory not present; run `specify init` or copy from spec-kit)
  - README.md ✅ updated (governance link)
- Deferred TODOs: none
-->

# Route Animation Constitution

## Core Principles

### Spec-First Development

Every feature MUST begin with a written specification and implementation plan before
production code changes. Plans MUST include a Constitution Check that passes or
documents justified exceptions in the Complexity Tracking table.

**Rationale**: Route animation involves timing, geospatial data, and UX tradeoffs
that are expensive to reverse without upfront agreement.

### Smooth, Geospatially Faithful Animation

Route playback MUST maintain perceptually smooth motion (target 60 fps on reference
hardware) and MUST NOT distort geographic relationships unless distortion is an
explicit, documented product requirement.

**Rationale**: The project's core value is believable route visualization; jank or
incorrect paths undermine trust.

### Incremental, Story-Scoped Delivery

Work MUST be sliced into prioritized user stories that each deliver independently
testable value. P1 (MVP) MUST be implementable and demonstrable without waiting for
lower-priority stories.

**Rationale**: Animation features compound quickly; independent stories reduce
integration risk and enable early feedback.

### Simplicity & Minimal Dependencies

Implementations MUST prefer the smallest dependency set that meets requirements. New
libraries, build tools, or services MUST be justified in plan Complexity Tracking
before adoption.

**Rationale**: Map and animation stacks are already heavy; unnecessary dependencies
increase bundle size, maintenance, and debugging cost.

### Accessible, Browser-First Experience

Primary delivery MUST target modern browsers. Visual and motion design MUST respect
`prefers-reduced-motion` and MUST provide non-animation fallbacks or controls where
motion is decorative. Interactive controls MUST be keyboard-operable.

**Rationale**: Route animations are often shared widely; accessibility and web reach
are baseline quality, not optional polish.

## Technical Constraints

- **Rendering**: Prefer vector-friendly map layers (SVG/Canvas/WebGL) suitable for
  path interpolation; document the chosen renderer in each feature plan.
- **Geodata**: Route geometry MUST use a documented coordinate reference system;
  reprojection or simplification MUST be called out in specs when applied.
- **Performance budget**: Define per-feature frame-time and bundle-size targets in
  `plan.md` Technical Context; flag NEEDS CLARIFICATION until measured on reference
  hardware.
- **Offline / export**: Not assumed unless specified in the feature spec; do not add
  offline caches or video export pipelines without explicit requirements.

## Quality Standards & Non-Goals

**Done means:**

- Acceptance scenarios in the feature spec pass via manual or automated verification
  as declared in the spec.
- Animation timing and path accuracy match documented success criteria.
- Reduced-motion path verified when motion is present.
- No unexplained constitution violations in the active plan.

**Explicit non-goals (unless a spec overrides):**

- Full GIS editing, turn-by-turn navigation, or live traffic ingestion.
- Native mobile apps (web-first; responsive layout is in scope).
- Backend-heavy platforms when a static or client-only approach suffices.

## Governance

This constitution supersedes ad-hoc agent instructions for governed work. Amendments
MUST be made via `/speckit-constitution` with an updated Sync Impact Report,
semantic version bump, and `LAST_AMENDED_DATE` set to the amendment date.

**Versioning policy:**

- **MAJOR**: Principle removal or backward-incompatible redefinition.
- **MINOR**: New principle or materially expanded guidance.
- **PATCH**: Clarifications and non-semantic wording fixes.

**Compliance review:** Every `plan.md` MUST include Constitution Check gates before
Phase 0 research and MUST re-check after Phase 1 design. `/speckit-analyze` treats
constitution conflicts as CRITICAL.

**Version**: 1.0.0 | **Ratified**: 2026-06-04 | **Last Amended**: 2026-06-04
