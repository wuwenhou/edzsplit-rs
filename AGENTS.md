# AGENTS.md — edzsplit-rs research handoff

This repository is separate from the OUMIJIA Telegram Production runtime. Preserve the existing split CLI. The research branch is research/euchner-edz-create. Read research/euchner-edz/AGENTS.md, REPORT.vi.md, INTAKE-20261203.md and CI-REPLAY-20261203.md before making changes. The original Python replay gate and existing Rust regression passed in GitHub Actions on 2026-12-03. Do not claim Rust create exists or EPLAN import is verified.

This is a parked research task: do not start further implementation, merge to master, publish manufacturer assets, release a new executable or change the installed production splitter unless the owner explicitly asks. On a future request, implement create separately with bounded input decoding, strict XML/asset closure, conflict-safe paths, deterministic output, atomic writes, tests and independent verification. EPLAN scratch database import remains a separate mandatory compatibility gate. Preserve part keys and variants, function templates, original asset bytes and manufacturer assumptions. Do not commit vendor assets or credentials. Record evidence and blockers; no force push.

See the operational handover in the OUMIJIA EDZ Python repository for production maintenance. A CI pass here is not an authorization to change production.
