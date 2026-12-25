#!/usr/bin/env python3
"""Recompute every existing rag/**/SHA256SUMS and verify all entries."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
RAG = PROJECT / "rag"
OUT = RAG / "h5j" / "h5j_hashes.json"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_line(line):
    parts = line.strip().split(None, 1)
    if len(parts) != 2:
        return None
    digest, rel = parts
    rel = rel.strip()
    if rel.startswith("*"):
        rel = rel[1:]
    return digest, rel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    sums_files = sorted(RAG.glob("**/SHA256SUMS"))
    file_results = []
    total = passed = changed = missing = 0
    for sums_path in sums_files:
        base = sums_path.parent
        lines = sums_path.read_text(encoding="utf-8").splitlines()
        rewritten = []
        item_changed = 0
        item_missing = 0
        for line in lines:
            parsed = parse_line(line)
            if parsed is None:
                rewritten.append(line)
                continue
            old, rel = parsed
            target = (base / rel).resolve()
            total += 1
            if not target.is_file():
                item_missing += 1
                missing += 1
                rewritten.append(f"{old}  {rel}")
                continue
            new = sha256(target)
            if new != old:
                item_changed += 1
                changed += 1
            rewritten.append(f"{new}  {rel}")
            passed += 1
        if args.write and item_changed:
            tmp = sums_path.with_name(sums_path.name + ".rehash")
            tmp.write_text("\n".join(rewritten) + "\n", encoding="utf-8")
            os.replace(tmp, sums_path)
        file_results.append({
            "path": str(sums_path.relative_to(PROJECT)),
            "entries": sum(1 for line in lines if parse_line(line)),
            "changed": item_changed,
            "missing": item_missing,
        })
    result = {
        "sums_files": len(sums_files),
        "entries": total,
        "verified_existing": passed,
        "missing": missing,
        "changed_on_rehash": changed,
        "pass": missing == 0 and total == passed,
        "files": file_results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_name(OUT.name + ".rehash")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, OUT)
    print(json.dumps({key: result[key] for key in (
        "sums_files", "entries", "verified_existing", "missing",
        "changed_on_rehash", "pass")}, ensure_ascii=False))
    if not result["pass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
