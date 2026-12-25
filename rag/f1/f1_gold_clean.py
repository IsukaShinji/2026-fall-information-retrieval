#!/usr/bin/env python3
"""F1: map noise key points in the B-task kappa items and recompute coverage."""
import csv, json
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent.parent
E2 = PROJECT / 'rag/e2'
OUT = PROJECT / 'rag/f1'

# Reviewed by hand against the four noise rules. confirm=Y is excluded from the
# cleaned denominator; confirm=N documents a audited non-noise decision.
NOISE = {
    'B-0044': ('short_heading', '仅为章节标题“（二）复试办法及要求”，不含可作答事实'),
    'B-0018': ('operation_tip', '“请关注…正式通知”是操作提示，不是报送方式本身'),
    'B-0055': ('operation_tip', '“电脑端登录…可点击保存”是填报操作提示'),
    'B-0020': ('footer', '页脚院系落款、日期与附件下载计数，不是正文事实'),
    'B-0059': ('footer', '页脚友情链接院系列表'),
    'B-0061': ('footer', '页脚相关附件清单，未给出附件内容'),
    'B-0066': ('footer', '页脚联系人通信地址与邮箱，与年会主题无关'),
    'B-0019': ('promo', '“祝全体考生考试顺利”是宣传语'),
    'B-0058': ('promo', '“期待大家的精彩表现”是宣传语'),
    'B-0074': ('promo', '俱乐部理念与运行原则的宣传性表述'),
    'B-0075': ('promo', '仪式致辞安排，属活动宣传而非业务信息'),
    'B-0067': ('short_heading', '泛化的论文题目示例，缺少业务信息；边界项',
               'N'),
    'B-0012': ('none', '值班电话是作答所需的正规联系方式，保留', 'N'),
    'B-0024': ('none', '标题中含实际面试地点，保留', 'N'),
    'B-0060': ('none', '咨询电话是有效联系方式，保留', 'N'),
    'B-0098': ('none', '附件模板与答案直接相关，保留', 'N'),
}
FIELDS = ['item_id', 'qid', 'point_index', 'rule', 'reason', 'confirm']


def main():
    items = [json.loads(line) for line in open(E2 / 'kappa_items.jsonl', encoding='utf-8')]
    labels = {row['item_id']: row['label']
              for row in json.load(open(E2 / 'kappa_labels.json', encoding='utf-8'))}
    b_items = [item for item in items if item['task'] == 'B']
    rows = []
    for item in b_items:
        spec = NOISE.get(item['item_id'])
        if not spec:
            continue
        rule, reason = spec[0], spec[1]
        confirm = spec[2] if len(spec) > 2 else 'Y'
        rows.append({'item_id': item['item_id'], 'qid': item['qid'],
                     'point_index': item['point_index'], 'rule': rule,
                     'reason': reason, 'confirm': confirm})
    rows.sort(key=lambda row: row['item_id'])
    with open(OUT / 'gold_noise_map.csv', 'w', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    drop = {row['item_id'] for row in rows if row['confirm'] == 'Y'}
    kept = [item for item in b_items if item['item_id'] not in drop]
    human_before = sum(labels.get(i['item_id']) == 'covered' for i in b_items)
    human_after = sum(labels.get(i['item_id']) == 'covered' for i in kept)
    judge_before = sum(bool(i['judge_covered']) for i in b_items)
    judge_after = sum(bool(i['judge_covered']) for i in kept)
    out = {
        'source': str(E2 / 'kappa_items.jsonl'),
        'b_points_total': len(b_items),
        'noise_confirmed': len(drop),
        'noise_per_rule': {},
        'b_points_after_clean': len(kept),
        'human_coverage': {
            'before': {'covered': human_before, 'denominator': len(b_items),
                       'rate': round(human_before / len(b_items), 4)},
            'after': {'covered': human_after, 'denominator': len(kept),
                      'rate': round(human_after / len(kept), 4)},
        },
        'judge_coverage': {
            'before': {'covered': judge_before, 'denominator': len(b_items),
                       'rate': round(judge_before / len(b_items), 4)},
            'after': {'covered': judge_after, 'denominator': len(kept),
                      'rate': round(judge_after / len(kept), 4)},
        },
        'reviewed_not_noise': sorted(i['item_id'] for i in b_items
                                     if i['item_id'] in NOISE
                                     and NOISE[i['item_id']][0] == 'none'),
    }
    for row in rows:
        if row['confirm'] == 'Y':
            key = row['rule']
            out['noise_per_rule'][key] = out['noise_per_rule'].get(key, 0) + 1
    tmp = OUT / 'gold_clean_metrics.json.tmp'
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(OUT / 'gold_clean_metrics.json')
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main()
