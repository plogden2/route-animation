---
description: "Task list template for feature implementation"
---

# Tasks: [FEATURE NAME]

**Input**: Design documents from `/specs/[###-feature-name]/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: OPTIONAL — include test tasks only when the feature specification explicitly requests them.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- **Single project**: `src/`, `tests/` at repository root
- **Web app**: `frontend/src/`, `backend/src/`
- Paths shown below assume single project — adjust based on plan.md structure

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [ ] T001 Create project structure per implementation plan
- [ ] T002 Initialize [language] project with [framework] dependencies
- [ ] T003 [P] Configure linting and formatting tools

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure that MUST be complete before ANY user story can be implemented

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

Examples of foundational tasks (adjust based on your project):

- [ ] T004 Define route geometry model and CRS handling in src/models/
- [ ] T005 [P] Implement animation clock / timeline service in src/animation/
- [ ] T006 [P] Setup map or canvas rendering baseline in src/
- [ ] T007 Configure error handling and logging infrastructure
- [ ] T008 Implement prefers-reduced-motion detection and fallback behavior
- [ ] T009 Setup environment configuration management

**Checkpoint**: Foundation ready — user story implementation can now begin in parallel

---

## Phase 3: User Story 1 - [Title] (Priority: P1) 🎯 MVP

**Goal**: [Brief description of what this story delivers]

**Independent Test**: [How to verify this story works on its own]

### Tests for User Story 1 (OPTIONAL — only if tests requested) ⚠️

- [ ] T010 [P] [US1] Integration test for [user journey] in tests/integration/test_[name].ts
- [ ] T011 [P] [US1] Visual or timing check per quickstart.md (manual if unspecified)

### Implementation for User Story 1

- [ ] T012 [P] [US1] Create [Entity1] model in src/models/[entity1].ts
- [ ] T013 [US1] Implement route playback in src/animation/[service].ts
- [ ] T014 [US1] Wire playback to renderer in src/[location]/[file].ts
- [ ] T015 [US1] Add validation and error handling
- [ ] T016 [US1] Verify reduced-motion fallback for story 1

**Checkpoint**: User Story 1 fully functional and independently demonstrable

---

## Phase 4: User Story 2 - [Title] (Priority: P2)

**Goal**: [Brief description of what this story delivers]

**Independent Test**: [How to verify this story works on its own]

### Implementation for User Story 2

- [ ] T020 [P] [US2] [Task description with file path]
- [ ] T021 [US2] [Task description with file path]

**Checkpoint**: User Stories 1 AND 2 work independently

---

## Phase N: Polish & Cross-Cutting Concerns

**Purpose**: Improvements that affect multiple user stories

- [ ] TXXX [P] Documentation updates in docs/
- [ ] TXXX Performance profiling against plan.md frame-rate targets
- [ ] TXXX Accessibility pass (keyboard, reduced motion)
- [ ] TXXX Run quickstart.md validation

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories
- **User Stories (Phase 3+)**: Depend on Foundational; proceed P1 → P2 → P3 or in parallel if staffed
- **Polish (Final Phase)**: Depends on desired user stories being complete

### Within Each User Story

- Models before services
- Services before UI wiring
- Core playback before polish
- Story complete before moving to next priority

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Each user story MUST be independently completable per constitution
- Commit after each task or logical group
- Stop at any checkpoint to validate story independently
