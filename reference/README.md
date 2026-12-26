# OAIF reference tooling and verification

The executable edition 5 authoring, SDK-generation, migration and test modules
are hosted here. Their source snapshot is zarc-labs/OAIF@00648fe2fa0188dc3cc40f82aca0386821b2eebf.
The OAIF standard alone owns the contracts and schema. These programs provide
project reference evidence only. They cannot grant normative status or independent approval.

For regression tests check out that immutable OAIF revision in a disposable
directory. Overlay reference/edition5 onto its edition5 directory. Use Python
3.12 with the snapshot's requirements.txt and run python -m unittest discover
-s edition5 -v from the staging root. This retains the complete prior collection,
fixtures, CLI, SDK and native campaigns as versioned inputs without making
their implementation part of a specification distribution.

The reference report generator describes the source snapshot only.
Use the separate interface audit to evaluate the new declarative repository.
