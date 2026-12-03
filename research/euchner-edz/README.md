# EUCHNER XML/EMA to EDZ research

- [Vietnamese report](REPORT.vi.md)
- [Agent handoff](AGENTS.md)
- [Converter](scripts/build_euc.py) and [independent libarchive reader](scripts/read7.py)
- [Sample manifests](samples/)

195 single EDZ and combined EDZ structurally verified and reproduced in the original session. Import into EPLAN has NOT been tested. This branch adds research only, no changes to Rust splitter. Obtain the manufacturer ZIP from the link in the report, check SHA-256, run the converter locally to reproduce real EDZ examples. Vendor binaries and user-supplied Siemens reference remain in the separate handover archive; the public repo does not grant a vendor data license. The GitHub script is the same conversion algorithm with a shorter generated README in the outer ZIP, so outer ZIP hash is not expected to match; individual EDZ and combined hashes are the target.