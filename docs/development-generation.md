# Development generation and source custody — 0.9.0

## Integrity contract

The existing generation record retains its exact archive/content/verification
schema. Development-generation is a separate kind with explicit development or
development-final-sha256 policy, assembly_result, package bindings and a real
content-addressed inventory JSON artifact. No rootfs.tar, dummy hash, automatic
historical archive rehash, or claim of archive or installed byte verification is
required. Graph validation checks assembly success, artifact production, package
bindings and the exact development policy. Conversely full generation rejects
explicit development assembly policy or the development inventory format.
Historical full records lacking those declarations remain valid, and existing
record IDs are unchanged. Full-only audit/compare/snapshot contracts remain full
only. Reference closure, declared gaps, artifact byte checks and filesystem
content verification are separate facts. Final SHA256 capture is publication-time
evidence, not later revalidation; inspection always reports
filesystem_contents_verified=false for this kind.

## Shared compilation exposure

Reviewed image-build PR43 74e59773a46df3ee206b250c09ac530cbb9c85d9
and PR44 0cf9a46997e786f2d16b501bd260fb594efbcbe6:
SharedCompilation.input_fields returns the ordered accumulated prefix before
the next package executes. integrate appends a package, accepted result identity
and integration-receipt identity only after the terminal integrated receipt.
Provenance.prepare retains that list as canonical JSON in build-input options,
along with compilation_environment=shared and the owner input digest. It describes
accumulated shared-root exposure, including earlier outputs not declared as
dependencies. It is not a claim that a command used every exposed package,
that declared dependencies changed, or that filesystem contents were verified.
Canonical dependencies remain the producer's original declared dependency
bindings. No graph edges are inferred from opaque option strings or from owner
result/receipt digests. Preserve ordering and exact identity; refuse over-limit
records, never truncate. The producer must retain the actual receipt/owner
evidence and associated canonical roots separately. Native controller integration
and isolation acceptance remain independent gates.

## Verification precedence — image-build handoff

Reviewed PR44 provenance.py _verify (lines 130–161) and _source_artifact
(lines 105–119). The current archive skip is by digest, so it can unintentionally
suppress mandatory metadata verification when identical bytes appear in multiple
roles. Classify each reference occurrence before merging by digest. Required
verification always wins over an optional historical archive exemption. Pins,
recipes, patches, materials, inventories, checks and other required evidence
remain hashed. A large archive may be skipped only if *all* references to its
digest qualify for the selected policy. An assembly-output occurrence of the
same historical full rootfs archive may inherit that exemption only when the
verified assembly relationship and exact artifact descriptor establish that
role; do not treat arbitrary package outputs or names as exempt. If ambiguous,
hash. Full policy always verifies all supplied artifacts. Keep the library's
verify_artifacts unchanged; the producer selects paths and records explicit
not-provided/skipped status separately from verified, preserving all graph
and size-conflict checks. Regression: same digest as archive and required
material/pin; change bytes without changing size; development must reject.
Also exercise ordinary historical archive-only reuse and full verification.

Retained source reuse by digest name and matching regular-file size is
availability evidence, not proof of retained byte integrity. It is acceptable
in development only under trusted, serialized custody with independently
validated source acquisition. Ensure no linked or mutable aliases, stable
regular descriptors, and directory durability before publishing a reference
(including interrupted-publication retry). Test same-size corruption detected
by explicit full verification; do not silently repair retained historical
evidence from today's cache. Acquisition continues independently hashing the
pinned cache/download. Initial retained capture hashes and durably publishes
bytes. No current physical store merge or migration.

## Deferred immutable CAS custody design (not XCB admission)

Image-build owns physical objects, acquisition and owner references.
Build-record owns immutable records, typed references and artifact descriptors;
Store never deletes objects or records on its own. Proposed single Project-local
object per digest, with no cross-Project dedup. Maintain original byte digest
and size identities. Private unique staging; hash while writing, validate
expected digest and size, fsync file, atomic no-clobber publish and fsync
directory, then durably bind owner/cache/record reference. Use trusted
nonlinked parents, no-follow regular descriptors, identity/size checks and
writer exclusion. Never extract or change permissions through an object alias.
No hardlink/symlink migration between the independently mutable stores.

Retention roots must include *all retained canonical records*, not just
selected generations. Validate records and traverse typed references, using
artifact_references for every retained record (including pin, standalone source
archive, patch, material, output inventory, verification and relationship
artifacts). A record remaining queryable must not lose its promised retained
object through cache eviction. Include owner roots not represented by graph
edges: active/retained pipeline pins and source specs, failed attempts, retries,
historical snapshots, package reuse/rollback, shared-prefix receipts, pending
acquisition/staging/import/export and interrupted publication/record intents.
An explicit record-retirement policy needs separate owner approval. Missing,
ambiguous or unenumerated roots, size conflicts and uncertain writers block
deletion. Do not infer roots from names, timestamps or link count.

Serialize acquisition, publication and mark/sweep under the same Project writer
lock, with reader exclusion or leases and durable pending-object references.
Plan dry-run reclamation against an immutable root inventory, revalidate at
apply, record deletion intent and fsync with idempotent recovery; unknown custody
or corruption means HOLD for explicit repair, not silent overwrite. Cache
reference eviction is different from object reclamation. Preserve retained
canonical records and published outputs. Report logical and allocated bytes.

Before any migration, independently verify both stores against digest/size,
create authoritative object and durable references before retiring copies,
validate every retained root and full export/recovery, retain rollback until
accepted. Disposable tests: two roots sharing a digest; cache eviction with
retained graph; retired pipeline with retained record; failed/pending acquisition;
crashes before record/owner pointer and during GC; concurrent reader/writer
refusal; missing/tampered/linked objects; size conflict; rollback/full audit.
Obtain agreement of both owners before implementation or live migration.

The source archive dedup redesign is deferred; it is not required for the
next XCB compilation or the one compiler-root import objective. No current
Fonts environment change. XCB remains held until combined PR41/42/43/44 and
controller tuple are reviewed and disposable native acceptance succeeds.
