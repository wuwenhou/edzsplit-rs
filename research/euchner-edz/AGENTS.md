# Agent handoff: EDZ create research

Read REPORT.vi.md, samples/*.manifest.xml, scripts/build_euc.py and read7.py first. Baseline bcd5fca25a2bc480120feef7e78240079ca6fdd8. Structural PASS 195/195, replay SHA identical; EPLAN import NOT RUN. Do not claim official EPLAN export or production compatibility.

Tasks in order:
1. Replay with original source hash; compare combined SHA and per-part CSV; keep logs. Stop on mismatch; do not overwrite golden.
2. EPLAN scratch DB oracle: sample 105283, 122337_B, 122337_C, 127371, then combined. Test schematic insertion, function templates, image/PDF, reimport, export-back. Record EPLAN version, build, license, screenshots/logs. No production DB edits.
3. Add Rust create CLI separate from split. Reuse writer/model; adapter, asset resolver, deterministic naming, JSONL, atomic writes, explicit errors, bounded archive decode. Preserve source part keys, variant and technical metadata.
4. Regression and security tests: duplicate names differing bytes, case-only paths, missing image legitimate, missing required file invalid, malformed XML, XXE, ZIP bomb, traversal, Unicode, collision, failed-write cleanup. Compare independent libarchive/7z and EPLAN oracle.
5. Deliver code commit, fixture tests, SHA inventory and oracle report or precise blocker. No vendor binary redistribution under MIT; check rights first.

Invariants: manifest 2.0 last; all member paths resolve; payload MD refs resolve separately. groupsymbolmacro != graphicmacro; no synthetic CAD; 122337_B/C stay separate. Manufacturer XML is a hypothesis. Do not use assert in production validation. No unsupported claims.
