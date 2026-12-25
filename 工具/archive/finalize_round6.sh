#!/bin/bash
# 第六轮收尾（2026-09-28 晚）。原则：只读的合并、只改名不删。
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
export no_proxy="*" NO_PROXY="*"
cd "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论" || exit 1

echo "[final6] -1/7 等爬虫自然跑完（队列空会自己退） $(date +%H:%M:%S)"
for i in $(seq 1 90); do pgrep -f "pull_pending.p[y]" >/dev/null || break; sleep 5; done
if pgrep -f "pull_pending.p[y]" >/dev/null; then
  echo "[final6] 队列还没空，主动停爬虫"
  for p in $(pgrep -f "pull_pending.p[y]"); do kill "$p" 2>/dev/null; done
  for i in $(seq 1 40); do pgrep -f "pull_pending.p[y]" >/dev/null || break; sleep 2; done
fi
sleep 3
echo "[final6] 爬虫已停 $(date +%H:%M:%S)"

echo "[final6] 0/7 遗留 in_progress 归位"
python3 -u -c "import sys;sys.path.insert(0,'.');from crawler.store import Store;s=Store();print('归位',s.recover());s.commit();s.close()" 2>&1 | tail -2

echo "[final6] 1/7 导入夜间补扫 TSV"
python3 -u /tmp/import_meta.py /tmp/page_meta_night.tsv 2>&1 | tail -2

echo "[final6] 2/7 补扫未扫页"
python3 -u 工具/scan_pages.py --missing --limit 300000 --workers 12 --import 2>&1 | tail -3

echo "[final6] 2.5/7 CMS 模板标题兜底（div.tit>div.t）"
python3 -u 工具/fix_cms_titles.py --workers 12 2>&1 | tail -8

echo "[final6] 3/7 重导交付 CSV"
python3 -u 工具/apply_page_meta.py 2>&1 | tail -8

echo "[final6] 5/7 主库归位回仓库"
python3 -u 工具/restore_data_from_fast.py --keep-backup 2>&1 | tail -4

echo "[final6] 6/7 完整性审计"
python3 -u 工具/audit_data_full.py --quick 2>&1 | tail -12

echo "[final6] 7/7 冒烟自测"
python3 -u -m crawler.smoke_test 2>&1 | tail -6
echo "[final6] === 收尾完成 $(date +%H:%M:%S) ==="
