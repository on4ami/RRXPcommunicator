RRXP communicator 1.2.3 documentation update
============================================

Word documents
--------------
- RRXP Communicator what is.docx
  Dutch overview and 25+ user setup summary.
- RRXP_communicator_Installation_Guide.docx
  English installation, central deployment and security guide.
- RRXP_communicator_1.2.3_Release_Notes.docx
  English release notes for release 1.2.3.

Generators
----------
- docs_gen/whatis.js
- docs_gen/guide.js
- docs_gen/release_notes.js
- docs_gen/lib.js

Generate documents
------------------
From docs_gen, with the Node.js package "docx" installed:

  node whatis.js 1.2.3 "16 oktober 2026" "../RRXP Communicator what is.docx"
  node guide.js 1.2.3 "16 October 2026" "../RRXP_communicator_Installation_Guide.docx"
  node release_notes.js 1.2.3 "16 October 2026" "../RRXP_communicator_1.2.3_Release_Notes.docx"

Coverage
--------
- minimum 25 and default 32 simultaneous CAT users;
- supported range 25-256 and backlog 128;
- 32-client burst test and 500 polling cycles over 25 concurrent clients;
- central ws/wss endpoint selection in rrx.js;
- bind address, exact Origin, firewall and reverse-proxy guidance;
- shared-rig / last-accepted-write behavior;
- /cat/status verification and troubleshooting;
- compatibility with release 1.2.2.

QA
--
All three Word files were rendered with the DOCX skill renderer. All 20 pages were visually inspected; no clipping, overlap, broken tables, missing glyphs or header/footer defects were found. Generator syntax and content checks passed. Accessibility audits found no high-severity issue; medium notices concern the intentional note/code layout tables without header rows.
