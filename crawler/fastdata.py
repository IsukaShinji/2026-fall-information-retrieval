"""把 SQLite 主库放到快速盘（ext4 的 /tmp）上跑，绕开 E: 盘（9p）的写入延迟。

为什么需要（笔记 §27 的实测数据，同一份 315MB 库 + 同一段写库代码 + 32 线程）：

    ext4(/tmp)  739 页/s   p50 37ms
    9p  (E: 盘)  17 页/s   p50 2102ms        <- 现场 17 页/s 的瓶颈 100% 在这里

9p 的痛点是每次元数据 / 小 IO 往返要几十毫秒，而 SQLite 写一页（页面行 + 33 条边 +
状态）要执行几十条语句、碰几十个 B-tree 页；库越大越慢（实测 11:20 开局每页 17ms，
13:00 库到 300MB 后每页 59ms）。纯 pragma 调参只能把 9p 从 17 提到 46 页/s，
搬到 ext4 才是数量级的差别。

所以只搬**主库**（crawl.sqlite 及其 -wal/-shm；SQLite 会跟着符号链接把日志文件也放到
/tmp，已实测）。HTML 留在仓库目录：9p 上写 HTML 实测 292 文件/s，不是瓶颈，不必折腾；
交付物 CSV / 报告本来就只有几 MB，也留在仓库里（/tmp 被清也不会丢交付物）。

用法（对抓取代码零侵入，所有路径照旧写 `crawler/data/crawl.sqlite`）：

    仓库里放标记文件 `crawler/.fast_data`（内容为快速目录，留空则用 config.FAST_DATA_DIR）
    `crawler.run` 每次启动都会调用本模块：
      - 库已经是符号链接且目标在 -> 什么都不做（幂等）
      - 库还是 9p 上的真文件 -> 确认没有别的写者（BEGIN IMMEDIATE）、checkpoint 后
        把主库搬到 /tmp，仓库里留一份 .slow_backup，再建符号链接
      - 符号链接悬空（/tmp 被清理过）-> 从 .slow_backup 恢复到 /tmp
    收尾把库搬回仓库：python3 工具/restore_data_from_fast.py

任何一步失败都只是打日志并继续用原库，绝不让抓取跑不起来。
"""
from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import time
from pathlib import Path

from . import config

log = logging.getLogger("crawler.fastdata")

SUFFIXES = ("", "-wal", "-shm")


def backup_path(db: Path) -> Path:
    """仓库里的保险副本（快速盘被清 / 误删时用来恢复）。"""
    return Path(str(db) + ".slow_backup")


def fast_dir(marker: Path | None = None) -> Path | None:
    """标记文件存在则返回快速目录；不存在（或没写内容）返回 None / 默认目录。"""
    path = Path(marker or config.FAST_DATA_MARKER)
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        text = ""
    return Path(text) if text else Path(config.FAST_DATA_DIR)


def is_active(db_path: Path | None = None, marker: Path | None = None) -> bool:
    """主库现在是否真的落在快速盘上（符号链接 + 目标存在）。"""
    db = Path(db_path or config.CRAWL_DB)
    root = fast_dir(marker)
    if root is None or not db.is_symlink():
        return False
    return Path(str(root / db.name)).exists() or db.exists()


def _count(db: Path) -> int | None:
    """读一次 url 行数：搬完对不上就回滚（宁可慢，不可丢）。"""
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=15.0)
    except sqlite3.Error:
        return None
    try:
        return int(conn.execute("SELECT COUNT(*) FROM url").fetchone()[0])
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def refresh_backup(db: Path, max_age: float = 3 * 3600) -> bool:
    """刷新仓库里的保险副本（最多落后 max_age 秒）。

    每轮抓取开始时会调一次：副本最多落后"一轮"，/tmp 被清掉时不会连整轮都白抓。
    用 SQLite 的在线备份接口取一致快照，不需要停写。
    """
    backup = backup_path(db)
    try:
        if backup.exists() and time.time() - backup.stat().st_mtime < max_age:
            return True
    except OSError:
        pass
    tmp = backup.with_name(backup.name + ".tmp")
    try:
        src = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=15.0)
        dst = sqlite3.connect(str(tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        os.replace(tmp, backup)
        log.info("已刷新仓库保险副本 %s（%.0fMB，最多落后一轮）",
                 backup.name, backup.stat().st_size / 1e6)
        return True
    except sqlite3.Error:
        log.exception("刷新保险副本失败（不影响抓取）")
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


def _is_only_writer(db: Path, busy_ms: int = 1500) -> bool:
    """拿一次写锁：成功说明此刻只有我们在用这个库（上一个爬虫确实退出了）。"""
    try:
        conn = sqlite3.connect(str(db), timeout=0.5, isolation_level=None)
    except sqlite3.Error:
        return False
    try:
        conn.execute("PRAGMA busy_timeout=%d" % busy_ms)
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return False
        conn.execute("COMMIT")
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass                       # checkpoint 失败不致命：-wal 会跟着一起搬
        return True
    finally:
        conn.close()


def checkpoint_hard(db: Path, tries: int = 3, wait: float = 5.0) -> int:
    """尽量把 -wal 折回主库，返回折完剩下的 -wal 字节数。

    抓取时 `wal_autocheckpoint=0`（9p 时代留下的设置）会让 WAL 长到十几 GB，
    收尾搬库前必须先折掉，否则备份/搬回来的只有主库那一小部分。
    """
    for i in range(tries):
        try:
            conn = sqlite3.connect(str(db), timeout=30, isolation_level=None)
            try:
                conn.execute("PRAGMA busy_timeout=120000")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                conn.close()
        except sqlite3.Error:
            log.exception("wal_checkpoint 失败（第 %d 次）", i + 1)
        size = _wal_size(db)
        if size < 5 * 1024 * 1024:
            break
        log.warning("%s 的 -wal 还有 %.1fMB，等 %.0fs 再折一次", db.name, size / 1e6, wait)
        time.sleep(wait)
    return _wal_size(db)


def _wal_size(db: Path) -> int:
    wal = Path(str(db) + "-wal")
    try:
        return wal.stat().st_size if wal.exists() else 0
    except OSError:
        return 0


def _wal_is_cold(db: Path, quiet: float = 15.0) -> bool:
    """库是否已经安静下来（没有别的爬虫在写）。

    `BEGIN IMMEDIATE` 只能在"两次批量提交之间的空隙"里抢到锁，所以光靠它不够：
    真有个爬虫在跑时，量一下 -wal 的写入时间更可靠（爬虫每提交一批就写它）。
    """
    wal = Path(str(db) + "-wal")
    try:
        return not wal.exists() or (time.time() - wal.stat().st_mtime) > quiet
    except OSError:
        return True


def _move(db: Path, target: Path) -> None:
    """主库及其 -wal/-shm 跨文件系统搬家（覆盖已存在的目标）。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in SUFFIXES:
        src = Path(str(db) + suffix)
        if not src.exists():
            continue
        dst = Path(str(target) + suffix)
        if dst.exists():
            dst.unlink()
        shutil.move(str(src), str(dst))


def _valid_db(path: Path) -> bool:
    """副本能不能当库用：打得开、读得到 sqlite_master 就算（不做全库 quick_check，太慢）。"""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=15.0)
        try:
            conn.execute("PRAGMA busy_timeout=15000")
            return conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] > 0
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def _restore_from_backup(target: Path, root: Path, backup: Path) -> bool:
    """快速盘上主库没了：从仓库保险副本恢复。

    2026-09-27 主库写坏（笔记 §42）就出在这里：旧代码在**可能已被别的进程打开**的
    路径上直接 `copy2` 覆盖、并顺手 `unlink` 掉 `-wal`/`-shm`，把主库变成
    "旧库 + 外来 WAL"的缝合怪（page 1 被一页索引覆盖 → `file is not a database`）。
    现在的规矩：
      1. 副本自己先自检，不自检通过就不拿它恢复；
      2. 孤儿 `-wal`/`-shm` 一律改名留档，绝不 `unlink`；
      3. 先复制到 `.restoring`，自检通过才 `os.replace` 上位，失败不动任何原件。
    """
    if not backup.exists():
        log.error("符号链接悬空、仓库里也没有 %s：先删掉这个符号链接再重跑", backup.name)
        return False
    log.warning("快速盘上没有主库（%s 被清理过？），准备从 %s 恢复", target, backup.name)
    if not _valid_db(backup):
        log.error("%s 本身打不开/不完整，拒绝拿它恢复；请人工处理", backup.name)
        return False

    root.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for suffix in ("-wal", "-shm"):
        stale = Path(str(target) + suffix)
        if stale.exists():
            try:
                stale.rename(Path(f"{stale}.orphan-{stamp}"))
                log.warning("孤儿日志 %s 已改名留档（不删）", stale.name)
            except OSError:
                log.exception("改名 %s 失败", stale.name)

    tmp = Path(str(target) + ".restoring")
    try:
        shutil.copy2(backup, tmp)
        if not _valid_db(tmp):
            raise sqlite3.DatabaseError("复制出来的副本自检不通过")
        for suffix in ("-wal", "-shm"):
            orphan = Path(str(tmp) + suffix)
            if orphan.exists():
                orphan.unlink()
        os.replace(tmp, target)
    except Exception:
        log.exception("从 %s 恢复失败；主库保持缺失，%s 仍在仓库里", backup.name, backup.name)
        for suffix in ("", "-wal", "-shm"):
            junk = Path(str(tmp) + suffix)
            if junk.exists():
                try:
                    junk.unlink()
                except OSError:
                    pass
        return False
    log.warning("已从 %s 恢复到 %s（副本时间 %s）", backup.name, target,
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(backup.stat().st_mtime)))
    return True


def _rollback(db: Path, target: Path) -> None:
    """搬家出错：把符号链接换回真文件。"""
    try:
        if db.is_symlink():
            db.unlink()
        _move(target, db)
        log.warning("已回滚：主库仍在 %s", db)
    except Exception:
        log.exception("回滚也失败了，仓库里还有 %s 可以手工恢复", backup_path(db).name)


def switch_if_needed(db_path: Path | None = None, marker: Path | None = None,
                     target_dir: Path | None = None) -> bool:
    """主库搬到快速盘；返回 True 表示"主库现在在快速盘上"。异常一律吞掉（只记日志）。"""
    try:
        return _switch(Path(db_path or config.CRAWL_DB), marker, target_dir)
    except Exception:
        log.exception("切换数据库到快速盘失败，继续用原库（不影响抓取）")
        return False


def _switch(db: Path, marker: Path | None, target_dir: Path | None) -> bool:
    root = Path(target_dir) if target_dir else fast_dir(marker)
    if root is None:
        return False                       # 没启用
    target = root / db.name
    backup = backup_path(db)

    if db.is_symlink():
        if target.exists():
            log.info("主库已在快速盘：%s -> %s", db, target)
            refresh_backup(db)
            return True
        return _restore_from_backup(target, root, backup)

    if not db.exists():
        # 全新库：直接把符号链接建好（SQLite 会顺着它把库建到快速盘）
        root.mkdir(parents=True, exist_ok=True)
        db.symlink_to(target)
        log.info("空库：主库位置指向快速盘 %s", target)
        return True

    # 顺序很讲究：先判"有没有别人在写"，再碰库。_count() 和 _is_only_writer() 都会
    # 创建/刷新 -wal，只要先跑了它们，_wal_is_cold() 必然得出"刚动过"，搬库永远失败
    # （§41.12 只记了 _is_only_writer 这一半，§44 实测 _count 同样会触发）。
    if not _wal_is_cold(db):
        log.warning("%s 最近还在被写（-wal 刚动过），像是别的爬虫在跑，本次不切换", db)
        return False
    if not _is_only_writer(db):
        log.warning("还有别的进程在写 %s（别的爬虫在跑？），本次不切换", db)
        return False

    before = _count(db)
    if before is None:
        log.warning("打不开 %s（不是 SQLite 库？），本次不切换", db)
        return False

    if not backup.exists():
        log.info("仓库里先留一份保险副本 %s（%.0fMB）", backup.name, db.stat().st_size / 1e6)
        shutil.copy2(db, backup)
    log.info("把主库搬到快速盘：%.0fMB -> %s", db.stat().st_size / 1e6, target)
    _move(db, target)
    db.symlink_to(target)
    after = _count(target)
    if after != before:
        log.error("搬完行数对不上（%s -> %s），回滚", before, after)
        _rollback(db, target)
        return False
    log.info("主库已在快速盘：%s -> %s（%d 条 url；仓库备份 %s；收尾用 "
             "工具/restore_data_from_fast.py 搬回）", db, target, before, backup.name)
    return True


def restore_to_repo(db_path: Path | None = None, marker: Path | None = None,
                    keep_backup: bool = False) -> bool:
    """收尾：把快速盘上的主库搬回仓库目录（必须在爬虫停止后跑）。"""
    db = Path(db_path or config.CRAWL_DB)
    if not db.is_symlink():
        log.info("主库本来就在仓库目录：%s", db)
        return True
    target = Path(os.path.realpath(db))
    if not target.exists():
        log.error("快速盘上没有主库 %s，仓库里有 %s 可恢复", target, backup_path(db).name)
        return False
    if not _is_only_writer(target):
        log.warning("还有进程在写 %s（爬虫没停？），先停下来再搬", target)
        return False
    left = checkpoint_hard(target)
    if left >= 5 * 1024 * 1024:
        log.error("还有 %.1fMB 没折回主库（有别的读连接在拦着？），放弃搬回；"
                  "先关掉所有读库的程序再重跑本脚本", left / 1e6)
        return False
    before = _count(target)
    tmp = Path(str(db) + ".restoring")
    # 用 SQLite 在线备份接口取一致快照（比 copy 文件稳：库可能还在被读）
    try:
        src = sqlite3.connect(f"file:{target}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(str(tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    except sqlite3.Error:
        log.exception("备份 %s 失败，放弃搬回", target)
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    if _count(tmp) != before:
        tmp.unlink()
        log.error("复制出来的库行数对不上，放弃搬回")
        return False
    os.replace(tmp, db)                    # rename 替换的是符号链接本身，不是 /tmp 里的文件
    for suffix in ("-wal", "-shm"):        # _count(tmp) 会留下 .restoring 的日志文件
        orphan = Path(str(tmp) + suffix)
        if orphan.exists():
            orphan.unlink()
    after = _count(db)
    if after != before:
        log.error("搬回后行数对不上（%s -> %s）", before, after)
        return False
    log.info("主库已搬回仓库：%s（%d 条 url）", db, before)
    if not keep_backup:
        for suffix in ("-wal", "-shm"):
            stale = Path(str(db) + suffix)
            if stale.exists():
                stale.unlink()
        backup = backup_path(db)
        if backup.exists():
            backup.unlink()
            log.info("已删除保险副本 %s", backup.name)
    return True
