"""Reproduce the pinned EUCHNER study, never run its prototype on unknown data.

This gate intentionally does not create or change the Rust CLI. Python -O is
forbidden because the original converter and independent reader use asserts.
Vendor files remain local; the evidence report contains hashes and counts.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile
import io

from lxml import etree as E
from read7 import read7

SOURCE_SHA = "0f7136cd544509d129f3817fb2a664960333ac2c74175e50a3b244bba4e9db5a"
EXPECTED = {
    "105283.edz": (917201, "43f2911216e775b6047480d020c18b8a23ce59458b762ca3ae81c295b8070349"),
    "EUCHNER_MGB_PN_195.edz": (126828947, "6274fc936dffd7548f6942688bea14456e0f49c2c97fe3558cf3d7fbed5c4230"),
}
SYN_SHA = "a04e9a676894a19bb81ffb25746327381daeb1131f1d5b6de064f0d0661c68aa"
HERE = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def xml(data):
    return E.fromstring(data, parser=E.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True))


def check_fixture():
    p = HERE.parent / "samples" / "SYN.001.edz"
    require(p.stat().st_size == 587 and digest(p) == SYN_SHA, "Synthetic fixture hash mismatch")
    members = read7(p)
    require(list(members) == ["items/partxml/SYN.001.part.xml", "manifest.xml"], "Fixture member order")
    pkg = xml(members["manifest.xml"]).find("./packages/package")
    part = xml(members["items/partxml/SYN.001.part.xml"]).find("part")
    require(pkg.get("key") == part.get("P_ARTICLE_PARTNR") == "SYN.001", "Fixture key mismatch")
    require(part.find("variant").get("P_ARTICLE_VARIANT") == "1", "Fixture variant mismatch")
    return {"fixture": p.name, "sha256": digest(p), "status": "STRUCTURAL_PASS"}


def read_original(source):
    records = {}
    with zipfile.ZipFile(source) as outer:
        require(len(outer.infolist()) == 195 and outer.testzip() is None, "Outer ZIP count/CRC")
        for info in outer.infolist():
            with zipfile.ZipFile(io.BytesIO(outer.read(info))) as inner:
                names = inner.namelist()
                require(len(names) == len(set(names)), "Duplicate nested ZIP entry")
                require(inner.testzip() is None, "Nested ZIP CRC")
                docs = [n for n in names if n.endswith(".xml")]
                require(len(docs) == 1, "Expected one part XML")
                root = xml(inner.read(docs[0]))
                part = root.find("part")
                key = part.get("P_ARTICLE_PARTNR")
                require(key and key not in records, "Duplicate or empty source part")
                files = {n: inner.read(n) for n in names if n not in docs}
                records[key] = (root, files)
    return records


def check_part(key, root, files, members, pkg):
    require(pkg.get("key") == pkg.get("name") == key and pkg.get("type") == "part", "Package identity")
    items = pkg.findall("./items/item")
    refs = {}
    for item in items:
        name = item.get("name")
        member = "items/" + item.get("type") + "/" + item.get("locator").replace("\\", "/")
        require(name not in refs and member in members, f"{key}: duplicate item or missing locator")
        refs[name] = member
    new = xml(members[refs["part"]])
    original = root.find("part")
    part = new.find("part")
    require(part.get("P_ARTICLE_PARTNR") == key, f"{key}: changed part identity")
    require(len(new.findall("part")) == 1, f"{key}: part count")
    require(dict(new.attrib) == {k: v for k, v in root.attrib.items() if k != "database"}, f"{key}: root metadata")
    require([E.tostring(e, method="c14n") for e in original] ==
            [E.tostring(e, method="c14n") for e in part], f"{key}: variant/template/child XML changed")
    allowed = {"P_ARTICLE_GROUPSYMBOLMACRO", "P_ARTICLE_PICTUREFILE"}
    pdfs = [n for n in files if n.lower().endswith(".pdf")]
    macros = [n for n in files if n.lower().endswith(".ema")]
    pics = [n for n in files if n.lower().endswith((".jpg", ".gif"))]
    require(len(pdfs) == len(macros) == 1 and len(pics) <= 1, f"{key}: asset count")
    slot = next((i for i in range(1, 11) if not original.get(f"P_ARTICLE_EXTERNAL_DOCUMENT_{i}")), None)
    require(slot is not None, f"{key}: no document slot")
    docprop = f"P_ARTICLE_EXTERNAL_DOCUMENT_{slot}"
    allowed.add(docprop)
    require({k: v for k, v in original.attrib.items() if k not in allowed} ==
            {k: v for k, v in part.attrib.items() if k not in allowed}, f"{key}: technical metadata changed")
    required = [("groupsymbolmacro", macros[0], "P_ARTICLE_GROUPSYMBOLMACRO", "$(MD_MACROS)"),
                (f"externalDocument{slot}", pdfs[0], docprop, "$(MD_DOCUMENTS)")]
    if pics:
        required.append(("picturefile", pics[0], "P_ARTICLE_PICTUREFILE", "$(MD_IMG)"))
    else:
        require("picturefile" not in refs and not part.get("P_ARTICLE_PICTUREFILE"), f"{key}: unexpected/missing image")
    for item, src, prop, token in required:
        path = refs[item]
        require(members[path] == files[src], f"{key}: altered asset {src}")
        value = part.get(prop, "").splitlines()[0]
        require(value.startswith(token), f"{key}: wrong master-data token")
        tail = value[len(token):].lstrip("\\/").replace("\\", "/")
        require(path == "items/" + path.split("/")[1] + "/" + tail, f"{key}: payload locator mismatch")
    return set(refs.values())


def check_run(source, out, records):
    for name, (size, sha) in EXPECTED.items():
        p = out / name
        require(p.stat().st_size == size and digest(p) == sha, f"{name}: baseline size/SHA mismatch")
    singles = out / "euc_edz_work"
    csv_path = singles / "manifest.csv"
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 195 and {r["part_number"] for r in rows} == set(records), "CSV keys/count")
    require(len(list(singles.glob("*.edz"))) == 195, "Single EDZ count")
    combined = read7(out / "EUCHNER_MGB_PN_195.edz")
    manifest = xml(combined["manifest.xml"])
    packages = manifest.findall("./packages/package")
    require(manifest.get("version") == "2.0" and len(packages) == 195 and
            {p.get("key") for p in packages} == set(records), "Combined manifest")
    require(list(combined)[-1] == "manifest.xml", "Combined manifest must be last")
    by_key = {p.get("key"): p for p in packages}
    refs = {"manifest.xml"}
    template_count = picture_count = 0
    for row in rows:
        key = row["part_number"]
        p = singles / (key + ".edz")
        require(row["filename"] == p.name and digest(p) == row["sha256"], f"{key}: CSV hash")
        members = read7(p)
        require(list(members)[-1] == "manifest.xml", f"{key}: manifest order")
        m = xml(members["manifest.xml"])
        ps = m.findall("./packages/package")
        require(m.get("version") == "2.0" and len(ps) == 1, f"{key}: single manifest")
        root, files = records[key]
        expected = check_part(key, root, files, members, ps[0])
        require(expected | {"manifest.xml"} == set(members), f"{key}: extra or missing members")
        require(E.tostring(ps[0], method="c14n") == E.tostring(by_key[key], method="c14n"), f"{key}: combined package differs")
        for member in expected:
            require(combined.get(member) == members[member], f"{key}: combined asset overwrite {member}")
        refs.update(expected)
        templates = len(root.findall(".//functiontemplate"))
        require(int(row["function_templates"]) == templates, f"{key}: template count")
        template_count += templates
        picture_count += bool(row["picture"])
    require(refs == set(combined), "Combined closure")
    require(template_count == 23709 and picture_count == 181, "Corpus template/image counts")
    return {"parts": len(rows), "templates": template_count, "pictures": picture_count,
            "per_part_csv_sha256": digest(csv_path), "artifacts": {n: digest(out / n) for n in EXPECTED}}


def main():
    require(sys.flags.optimize == 0 and not os.getenv("PYTHONOPTIMIZE"), "Python optimization is forbidden")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixture-only", action="store_true")
    p.add_argument("--source", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--golden-csv", type=Path)
    args = p.parse_args()
    evidence = check_fixture()
    if args.fixture_only:
        print(json.dumps(evidence, indent=2))
        return
    require(args.source is not None and args.out is not None, "--source and --out required")
    source = args.source.resolve(strict=True)
    require(source.stat().st_size == 52891431 and digest(source) == SOURCE_SHA, "Original source size/SHA mismatch; converter NOT run")
    if args.golden_csv:
        golden = args.golden_csv.resolve(strict=True)
    out = args.out.resolve()
    require(not out.exists(), "Output directory must not exist; golden data is never overwritten")
    out.mkdir()
    report = {"source_sha256": SOURCE_SHA, "fixture": evidence, "eplan_import": "NOT_RUN", "status": "FAIL"}
    try:
        records = read_original(source)
        for label in ("run1", "run2"):
            target = out / label
            with (out / (label + ".log")).open("w", encoding="utf-8") as log:
                subprocess.run([sys.executable, str(HERE / "build_euc.py"), str(source), "--out", str(target)],
                               stdout=log, stderr=subprocess.STDOUT, check=True)
            report[label] = check_run(source, target, records)
        require(report["run1"] == report["run2"], "Independent replay SHA/count mismatch")
        c1 = out / "run1/euc_edz_work/manifest.csv"
        c2 = out / "run2/euc_edz_work/manifest.csv"
        require(c1.read_bytes() == c2.read_bytes(), "Independent CSV replay mismatch")
        if args.golden_csv:
            require(c1.read_bytes() == golden.read_bytes(), "Historical golden CSV mismatch")
        report["historical_csv"] = "MATCH" if args.golden_csv else "NOT_AVAILABLE"
        report["status"] = "STRUCTURAL_REPLAY_PASS"
    finally:
        (out / "replay-result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
