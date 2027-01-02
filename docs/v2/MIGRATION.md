# V1.x → V2.0 Foundation Migration

## Compatibility policy

- Keep the DSH bundle entry (`index.js`, `cordis.patch.yml`, locale metadata and `assets/spec-writing/SKILL.md`).
- Preserve the existing specialist script command-line contracts.
- The case ledger is optional; legacy drafting tasks continue to work without a case workspace.
- The ten-claim ceiling remains a user/project rule for compatibility, not a universal statutory limit.
- Do not auto-import old cases. Import requires explicit mapping and source verification.

## Versioning

Version `2.0.0` is the stable release. CI and a real-case end-to-end acceptance run have passed; CAD/BRep validation and organizational backup restore remain environment-dependent checks and are not claimed unless actually executed.

## Migration steps

1. Install/update in an isolated DSH profile.
2. Run `node --check index.js`, `npm run verify`, `python scripts/regression.py`, and `python -m unittest discover -s tests -v`.
3. Create a workspace with `python tools/case_manager.py init ...`.
4. Copy sources into `00_input/` without modifying them; register source evidence and hashes.
5. Populate facts and disclosure traces; unresolved facts remain unverified/conflicted.
6. Run one real mechanical utility-model case end to end. Do not claim WPS/CAD checks unless those tools actually ran.
7. Verify restore from the approved backup process before production use.

## Rollback

The case manager writes only within the specified case directory. Removing the optional ledger does not alter legacy drafting scripts. Reinstall the last stable V1.x bundle to roll back code; retain case workspaces as data.
