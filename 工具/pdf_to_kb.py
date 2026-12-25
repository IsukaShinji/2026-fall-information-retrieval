#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PDF / 课件 PPTX -> 逐页文本，增量更新，供 agent 用 grep 定位后按页精读。

用法:
    python3 工具/pdf_to_kb.py                 # 扫描仓库内所有 PDF，增量提取
    python3 工具/pdf_to_kb.py --force         # 忽略缓存，全部重新提取
    python3 工具/pdf_to_kb.py --list          # 只看清单与状态，不写入
    python3 工具/pdf_to_kb.py --render 阅读材料/xxx.pdf 12   # 渲染第 12 页为 PNG

输出约定:
    课件+材料知识库/原始文本/<与源文件同名的相对路径>.txt   每页以 "===== [p.N] =====" 开头
    课件+材料知识库/manifest.json                           相对路径 -> {sha1, pages, size, mtime, txt}
    课件+材料知识库/页面图/<stem>/pN.png                    按需渲染的页面图

设计要点:
    - 幂等：sha1 未变且输出存在则跳过（打印 SKIP）。
    - 页标记：pdftotext 以 \\f 分页，本脚本转换为显式页标记，便于 grep -n 得到页码。
    - 文本不等于版面：图表/公式可能丢失或错乱，需要时用 --render 看图。
"""

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "课件+材料知识库"
RAW = KB / "原始文本"
IMG = KB / "页面图"
MANIFEST = KB / "manifest.json"


def sha1_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def discover_inputs() -> list:
    """仓库内所有 PDF + `课件/` 下的 PPTX，排除输出目录自身。"""
    out = []
    for p in sorted(ROOT.rglob("*.pdf")):
        if KB in p.parents:
            continue
        out.append(p)
    # 2025 集训里另有演示用 PPTX，不属于课程知识库；这里只纳课程课件目录。
    for p in sorted((ROOT / "课件").rglob("*.pptx")):
        if KB not in p.parents:
            out.append(p)
    return sorted(out)


def load_manifest() -> dict:
    if MANIFEST.exists():
        try:
            return json.loads(MANIFEST.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[warn] manifest 损坏，重建：{e}")
    return {}


def save_manifest(m: dict) -> None:
    KB.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(
        json.dumps(m, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def extract_pptx_text(pptx: Path) -> tuple:
    """按幻灯片顺序提取 DrawingML 文本；图片内文字仍需渲染核验。"""
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    with zipfile.ZipFile(pptx) as zf:
        slides = sorted(
            (n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")),
            key=lambda n: int("".join(ch for ch in Path(n).stem if ch.isdigit())),
        )
        blocks = []
        for i, name in enumerate(slides, 1):
            root = ET.fromstring(zf.read(name))
            lines = []
            for para in root.findall(".//a:p", ns):
                text = "".join(
                    (node.text or "").strip()
                    for node in para.findall(".//a:t", ns)
                ).strip()
                if text:
                    lines.append(text)
            blocks.append(f"===== [p.{i}] =====")
            blocks.append("\n".join(lines))
    return "\n".join(blocks) + "\n", len(slides)


def extract_text(pdf: Path) -> tuple:
    """返回 (带页标记的文本, 页数)。"""
    if pdf.suffix.lower() == ".pptx":
        return extract_pptx_text(pdf)
    res = subprocess.run(
        ["pdftotext", "-q", "-enc", "UTF-8", str(pdf), "-"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "pdftotext 返回非零")
    pages = res.stdout.split("\f")
    while pages and not pages[-1].strip():
        pages.pop()
    blocks = []
    for i, page in enumerate(pages, 1):
        blocks.append(f"===== [p.{i}] =====")
        blocks.append(page.strip("\n"))
    return "\n".join(blocks) + "\n", len(pages)


def txt_path_for(pdf: Path) -> Path:
    return (RAW / pdf.relative_to(ROOT)).with_suffix(".txt")


def render_page(pdf: Path, page: int) -> Path:
    out = IMG / pdf.stem / f"p{page}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["mutool", "draw", "-r", "150", "-o", str(out), str(pdf), str(page)],
        check=True,
        capture_output=True,
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略缓存重新提取")
    ap.add_argument("--list", action="store_true", help="只列清单")
    ap.add_argument("--render", nargs=2, metavar=("PDF", "PAGE"), help="渲染指定页为 PNG")
    args = ap.parse_args()

    if args.render:
        pdf = (ROOT / args.render[0]).resolve()
        out = render_page(pdf, int(args.render[1]))
        print(f"已渲染：{out.relative_to(ROOT)}")
        return 0

    manifest = load_manifest()
    inputs = discover_inputs()
    if not inputs:
        print("未发现 PDF 或课件 PPTX")
        return 0

    stats = {"new": 0, "skipped": 0, "updated": 0, "failed": 0}
    for pdf in inputs:
        rel = str(pdf.relative_to(ROOT))
        entry = manifest.get(rel, {})
        try:
            digest = sha1_of(pdf)
        except Exception as e:
            print(f"[fail] {rel} 读取失败：{e}")
            stats["failed"] += 1
            continue

        target = txt_path_for(pdf)
        up_to_date = entry.get("sha1") == digest and target.exists()

        if args.list:
            state = "OK" if up_to_date else "STALE"
            print(f"{state:5} pages={entry.get('pages', '?'):>4}  {rel}")
            continue

        if up_to_date and not args.force:
            stats["skipped"] += 1
            continue

        try:
            text, pages = extract_text(pdf)
        except Exception as e:
            print(f"[fail] {rel} 提取失败：{e}")
            stats["failed"] += 1
            continue

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        manifest[rel] = {
            "sha1": digest,
            "pages": pages,
            "size": pdf.stat().st_size,
            "mtime": int(pdf.stat().st_mtime),
            "txt": str(target.relative_to(ROOT)),
            "format": pdf.suffix.lower().lstrip("."),
        }
        key = "new" if not entry else "updated"
        stats[key] += 1
        print(f"[{key}] {rel} -> {target.relative_to(ROOT)} ({pages} 页)")

    if not args.list:
        save_manifest(manifest)
        print(
            f"\n新增 {stats['new']} | 更新 {stats['updated']} | "
            f"跳过 {stats['skipped']} | 失败 {stats['failed']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
