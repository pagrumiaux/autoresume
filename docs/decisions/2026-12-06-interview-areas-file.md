# The interview lens comes from an optional interview_areas.yaml in the data dir
- Date: 2026-12-06
- Area: agents, cli
- Status: accepted
- Source: Q-interview-areas

## Context
The add-experience interview asks about a job through a list of areas (context, data, method, deployment, evaluation, ...). Users who share the project want their own list without editing code.

## Decision
An optional `interview_areas.yaml` (a YAML list of non-empty strings) in `$AUTORESUME_DATA_DIR` is read by `load_interview_areas` (`agents/interview_areas.py`; None when missing). The caller passes the result to `next_question` as `areas`; None falls back to the built-in `DEFAULT_INTERVIEW_AREAS`. `next_question` does no disk I/O.

## Rejected options
- A constant only: others must edit code to change it.
- Reading the file inside `next_question`: the user-owned core would do disk I/O and tests would need the file system.

## Consequences
The `add experience` / `add project` CLI (P1.S15) must call `load_interview_areas` and pass the result as `areas`. `examples/interview_areas.yaml` is the template users copy and edit.
