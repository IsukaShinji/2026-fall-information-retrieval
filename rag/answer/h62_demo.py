#!/usr/bin/env python3
"""H62: run the eight demo cases against demo.md expectations."""
import importlib.util, os, sys
from pathlib import Path
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
spec = importlib.util.spec_from_file_location('h62_demo_base', PROJECT / 'rag/h6/h6_demo_run.py')
mod = importlib.util.module_from_spec(spec); sys.modules['h62_demo_base'] = mod; spec.loader.exec_module(mod)
mod.OUT_DIR = PROJECT / 'rag/answer/h62_demo'
mod.G2_PATH = PROJECT / 'rag/answer/h62_demo/expected_demo.json'
mod.CASES = [
    (1, 'dev-001', 8765, 'answered', '多引用', '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'),
    (2, 'dev-018', 8765, 'answered', 'gold doc miss 但答对', '以同等学力申请硕士学位，课程考试有什么要求？'),
    (3, 'test-007', 8765, 'answered', '2021 截止 + 过期 badge', '农业经济管理类专业教指委“本科教学质量与教学改革工程”项目的申报截止时间是什么时候？'),
    (4, 'test-010', 8765, 'answered', '历史学年同年份', '2013-2014学年第一学期本科生选课的时间安排是什么？'),
    (5, 'dev-019', 8765, 'refused', 'time_sensitive', '2030年中国人民大学本科招生简章什么时候发布？'),
    (6, 'dev-024', 8765, 'refused', 'corpus_gap', '智能信息检索导论 教学大纲 考核方式'),
    (7, 'dev-004', 8765, 'answered', '邻段扩展后覆盖报到细则', '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？'),
    (8, 'dev-001', 8766, 'degraded', '坏 base_url 降级', '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'),
]
mod.main()

# The shared demo writer defaults to H6; this run is the H62 artifact.
report = PROJECT / 'rag/answer/h62_demo/demo_final.md'
text = report.read_text(encoding='utf-8')
text = text.replace('# H6 demo final', '# H62 demo final', 1)
text = text.replace(
    '~/search3_venv/bin/python rag/h6/h6_demo_run.py',
    '~/search3_venv/bin/python -B rag/answer/h62_demo.py', 1)
tmp = report.with_suffix('.md.tmp')
tmp.write_text(text, encoding='utf-8')
os.replace(tmp, report)
