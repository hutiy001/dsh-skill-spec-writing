# V2.0 Data Contracts

The JSON Schemas in `schemas/` are normative interchange contracts. `tools/case_manager.py` implements a dependency-free subset validator for the records it writes; it is not a complete JSON Schema 2020-12 validator. Integrations should use a compliant validator when available.

## Workspace layout

```text
CASE-ID/
├── case.json
├── 00_input/                 # immutable user source copies
├── 01_baseline/facts.json    # fact registry
│   └── disclosure-traces.json # source-to-feature-to-claim/specification trace
├── 02_work/                 # working artifacts only
├── 03_evidence/evidence.json
├── 04_review/decisions.json
├── 05_delivery/             # promoted, accepted outputs
└── 06_history/
    ├── events.jsonl
    └── snapshots/            # SHA-256 integrity manifests
```

## Contracts

- `case.schema.json`: application type, technical domains, workflow mode and legal context.
- `fact.schema.json`: fact statement, source references, origin and confirmation/conflict state.
- `decision.schema.json`: pending/approved/rejected/superseded human decisions.
- `evidence.schema.json`: provenance, source hash, producer, tool version and limitations.
- `disclosure-trace.schema.json`: source-to-feature-to-claim/specification support map.
- `task.schema.json`: task state and immutable input manifest.
- `quality-gate.schema.json`: PASS/FAIL/BLOCKED/NOT_RUN/WAIVED results and auditable waiver metadata.
- `capability.schema.json`: adapter availability, tool version, validation level and limitations.
- `change-record.schema.json`: semantic change class, impacted references and revalidation status.
- `prior-art-search.schema.json`: search scope, database/query/date and retrieved publication references.

## Event envelope

Each `events.jsonl` line is one JSON object with `event_id`, `timestamp`, `event_type` and `payload`. Events are operational history, not a cryptographic audit log. Do not store credentials, unpublished full technical text or secrets in event payloads; use IDs and file references.

## Evidence semantics

SHA-256 identifies exact bytes; it does not establish factual truth. `verification_level` describes recorded review, not a guarantee. The `confirmed_by`, `decision_maker` and `reviewer` fields are user-supplied labels in this single-user CLI, not authenticated identities or electronic signatures. A `tool_execution` record requires tool name/version but is not independently attested by this lightweight CLI. Trusted adapters should add execution IDs, signed attestations or CI artifacts.

## Snapshot semantics

A snapshot records relative paths, sizes and SHA-256 digests. It refuses symbolic links. It is not a backup and cannot restore deleted files. Use the organization's approved backup process and periodically test restore.

## Safe usage

- Keep original uploads in `00_input/`; do not edit in place.
- Store drafts in `02_work/`; promote only reviewed deliverables to `05_delivery/`.
- Never confirm an inferred or conflicted fact without an identified human and source references.
- WAIVED does not bypass a non-waivable hard gate.
- Serialize writes to a case workspace. The local CLI is not a concurrent multi-user database.
