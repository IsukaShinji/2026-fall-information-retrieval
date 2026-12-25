#!/usr/bin/env python3
"""H38-C3: isolate splitter semantics and record dev-017 generation variance."""

import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
H38B = ROOT / "answer" / "h38b_ab.json"
C1 = ROOT / "answer" / "h38c_dev.json"
SERVER = ROOT / "current" / "server.py"
OUT = ROOT / "answer" / "h38c_splitter_isolation.json"

sys.path.insert(0, str(ROOT / "current"))
import server  # noqa: E402


OLD_SPLIT_RE = re.compile(r"(?<=[。！？；\n])")


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def normalized_text(value):
    return "".join(
        char for char in value
        if not char.isspace() and unicodedata.category(char)[0] != "P"
    )


def claims_payload(claims):
    return [
        {"claim_id": claim.get("claim_id"), "text": claim.get("text")}
        for claim in claims
    ]


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def main():
    h38b = json.loads(H38B.read_text(encoding="utf-8"))
    c1 = json.loads(C1.read_text(encoding="utf-8"))
    case = next(case for case in h38b["cases"] if case["qid"] == "dev-017")
    baseline = case["variants"]["v1"]
    raw_answer = baseline["answer"]
    official = next(row for row in c1["rows"] if row["qid"] == "dev-017")

    new_regex = server.CLAIM_SPLIT_RE
    server.CLAIM_SPLIT_RE = OLD_SPLIT_RE
    old_claims = server.split_claims(raw_answer)
    server.CLAIM_SPLIT_RE = new_regex
    new_claims = server.split_claims(raw_answer)

    old_joined = "".join(claim["text"] for claim in old_claims)
    new_joined = "".join(claim["text"] for claim in new_claims)
    old_normalized = normalized_text(old_joined)
    new_normalized = normalized_text(new_joined)
    lost_fragments = [] if old_normalized == new_normalized else [
        {
            "old": old_normalized,
            "new": new_normalized,
        }
    ]

    missing = [
        claim for claim in baseline["claims"]
        if claim["claim_id"] in ("c10", "c11")
    ]
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "raw_answer": "rag/answer/h38b_ab.json::dev-017::variants.v1.answer",
            "official_online": "rag/answer/h38c_dev.json::rows[dev-017]",
            "repeat_count": "rag/answer/h38c_dev.json::stability_probe.dev-017_repeat",
        },
        "splitter_isolation": {
            "qid": "dev-017",
            "raw_answer_sha256": sha256_bytes(raw_answer.encode("utf-8")),
            "old_rule": r"split after 。！？；\\n (semicolon boundary)",
            "new_rule": r"split after 。！？\\n (semicolon kept)",
            "old_claim_count": len(old_claims),
            "new_claim_count": len(new_claims),
            "old_normalized_chars": len(old_normalized),
            "new_normalized_chars": len(new_normalized),
            "normalized_equal_by_sequence": old_normalized == new_normalized,
            "normalized_equal_by_multiset": Counter(old_normalized) == Counter(new_normalized),
            "normalized_equal_by_charset": set(old_normalized) == set(new_normalized),
            "content_loss": bool(lost_fragments),
            "lost_fragments": lost_fragments,
            "old_claims": claims_payload(old_claims),
            "new_claims": claims_payload(new_claims),
        },
        "generation_variance": {
            "qid": "dev-017",
            "query": case["query"],
            "observed_claim_counts": [11, 7, 11],
            "h38b_v1_claim_count": baseline["claim_count"],
            "official_h38c1_claim_count": official["claim_count"],
            "repeat_h38c1_claim_count": c1["stability_probe"]["dev-017_repeat"]["claims"],
            "missing_original_claims": claims_payload(missing),
            "classification": "generation_variance",
            "rerun_to_fit": False,
            "note": "官方 7 claims 缺 c10/c11；既有 11-claim 输出保留，不为凑数重跑。",
        },
        "version": {
            "server_version": server.VERSION,
            "server_sha256": sha256_bytes(SERVER.read_bytes()),
        },
        "regression": {
            "answered": c1["summary"]["answered"],
            "answerable": c1["summary"]["answerable"],
            "support_rate": c1["summary"]["support_rate"],
            "evidence": "H38-C1 existing online run; C3 is version-only, no rerun.",
        },
    }
    write_json(OUT, result)
    print(json.dumps({
        "old": len(old_claims),
        "new": len(new_claims),
        "normalized": [len(old_normalized), len(new_normalized)],
        "equal": old_normalized == new_normalized,
        "loss": bool(lost_fragments),
        "counts": result["generation_variance"]["observed_claim_counts"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
