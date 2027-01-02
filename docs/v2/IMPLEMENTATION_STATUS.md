# V2.0 RC Implementation Status

This page distinguishes implemented code, documented design contracts and environment-dependent acceptance. A schema or architecture document is not an implemented runtime engine.

## Implemented in this branch

- Preserved the DSH plugin entry and existing specialist tools.
- Fixed frontmatter no-match handling (RegExp.exec returns null) and added validation for skill name, empty descriptions, quoted values and folded/literal block descriptions.
- Added a dependency-free, single-user case metadata ledger:
  - workspace initialization and structural validation;
  - fact registration, confirmation guard, conflict marking and explicit conflict resolution;
  - source-to-feature-to-claim/specification disclosure trace registration and review;
  - human decision register;
  - case-local evidence file hashing and metadata registration;
  - SHA-256 integrity snapshot manifests and append-oriented event records.
- Added JSON Schema contracts for case, fact, decision, evidence, disclosure trace, task, quality gate, capability, semantic change and prior-art search records.
- Added frontmatter tests, case-ledger tests, GitHub Actions CI and migration/runtime documentation.

## Documented contracts, not yet executable engines

The following are specified for future implementation but are not claimed as working runtime engines in this release candidate:

- DAG task scheduler, immutable task execution snapshots and stale-output propagation;
- independent Quality Gate Engine with enforceable release blocking;
- Approval Controller and permission-enforced protected operations;
- semantic change-impact analyzer and dependency graph;
- legal-source retrieval, official-source freshness checking and legal applicability engine;
- prior-art search connector and automated novelty/inventive-step analysis;
- signed/trusted tool-execution attestations;
- multi-user concurrency control, distributed locks or database persistence;
- automated backup/restore service and tamper-proof audit log;
- sandboxed external file parsing and least-privilege host enforcement.

Schemas define intended contracts only. They do not make these capabilities available by themselves.

## Environment-dependent acceptance still required

- Install and invoke the bundle in the user's actual DSH version/profile.
- Run a complete real patent case from source intake through accepted deliverables.
- Open/edit/render a representative DOCX in Windows WPS and verify OMML objects and PDF pages.
- Execute CAD/BRep validation in the intended CAD environment.
- Restore a case from the organization's backup process and verify hashes.
- Review access control, unpublished-invention data handling and external-service permissions in the deployment environment.

## Release decision

This is version 2.0.0, released as stable after explicit maintainer approval. Local and remote CI, a real mechanical utility-model case end to end, Windows WPS DOCX/OMML/PDF rendering, security and rollback checks have passed. CAD/BRep validation, organizational backup restore, external-service permissions and multi-user concurrency are environment-dependent and were NOT_RUN in this acceptance; they are not claimed as verified.
