#!/bin/bash
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
export no_proxy='*' NO_PROXY='*'
cd "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论" || exit 1
echo "[f10] 0/7 recover $(date +%H:%M:%S)"
python3 -u -c "import sys;sys.path.insert(0,'.');from crawler.store import Store;s=Store();print('归位',s.recover());s.commit();s.close()" 2>&1 | tail -2
echo "[f10] 1/7 补扫未扫页 $(date +%H:%M:%S)"
python3 -u 工具/scan_pages.py --missing --limit 300000 --workers 12 --import 2>&1 | tail -3
echo "[f10] 2/7 CMS 模板标题兜底 $(date +%H:%M:%S)"
python3 -u 工具/fix_cms_titles.py --workers 12 2>&1 | tail -8
echo "[f10] 3/7 重导交付 CSV $(date +%H:%M:%S)"
python3 -u 工具/apply_page_meta.py 2>&1 | tail -8
echo "[f10] 4/7 刷新进度看板 $(date +%H:%M:%S)"
python3 -u 工具/refresh_dashboard.py 2>&1 | tail -2
echo "[f10] 5/7 完整性审计（趁主库还在 ext4，快 60 倍：~33s vs 9p 上 ~32min）$(date +%H:%M:%S)"
python3 -u 工具/audit_data_full.py --quick 2>&1 | tail -14
echo "[f10] 6/7 主库归位 $(date +%H:%M:%S)"
python3 -u 工具/restore_data_from_fast.py --keep-backup 2>&1 | tail -4
echo "[f10] 7/7 冒烟自测 $(date +%H:%M:%S)"
python3 -u -m crawler.smoke_test 2>&1 | tail -4
echo "[f10] 7/7 备份瘦身（只留最近 1 个历史快照，见 §65）$(date +%H:%M:%S)"
python3 -u 工具/prune_backups.py --keep 1 --keep-csv 1 2>&1 | tail -6
echo "[f10] === 收尾完成 $(date +%H:%M:%S) ==="
