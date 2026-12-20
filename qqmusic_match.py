#!/usr/bin/env python3
"""
qqmusic-mac-match: macOS QQ 音乐本地音频匹配工具

原理：
macOS 版 QQ 音乐内置的「匹配歌曲」仅支持自动联网识别，无法像 Windows 版那样手动指定
要关联的目标歌曲（对已下架/无音源歌曲经常匹配失败）。
但在播放与灰歌状态判断时，客户端仍会优先读取沙盒内 `qqmusic.sqlite` 的 `SONGS.file`
字段；将用户自备的本地普通音频（.mp3/.flac/.m4a/.wav）复制到沙盒内独立目录 `LocalMatched/`
并更新数据库记录后，歌单中的目标歌曲即可直接关联该本地音频播放，且不会被 `iMusic/` 缓存清理误删。
"""

import argparse
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = (
    Path.home()
    / "Library/Containers/com.tencent.QQMusicMac/Data/Library/Application Support/QQMusicMac"
)
DB_PATH = BASE_DIR / "qqmusic.sqlite"
BACKUP_DIR = Path(__file__).resolve().parent / "backups"
SUPPORTED_EXTS = {".mp3", ".flac", ".m4a", ".wav"}


def ensure_db() -> None:
    if not DB_PATH.exists():
        sys.exit(
            f"未找到 macOS 版 QQ 音乐数据库：\n  {DB_PATH}\n"
            "请确认已安装并至少登录运行过一次 Mac 版 QQ 音乐。"
        )


def open_ro() -> sqlite3.Connection:
    ensure_db()
    return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)


def is_qqmusic_running() -> bool:
    return subprocess.run(["pgrep", "-x", "QQMusic"], capture_output=True).returncode == 0


def quit_qqmusic() -> None:
    if not is_qqmusic_running():
        return
    print("正在安全退出 QQ 音乐...")
    subprocess.run(["osascript", "-e", 'quit app "QQMusic"'], check=False)
    for _ in range(30):
        if not is_qqmusic_running():
            time.sleep(0.3)
            return
        time.sleep(0.3)
    sys.exit("QQ 音乐未能自动退出，请先手动按 Cmd+Q 完全退出后再重试。")


def launch_qqmusic() -> None:
    print("正在重新打开 QQ 音乐...")
    subprocess.run(["open", "-a", "QQMusic"], check=True)


def backup_db() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    dst = BACKUP_DIR / f"qqmusic.sqlite.bak.{ts}"
    shutil.copy2(DB_PATH, dst)
    print(f"已自动备份数据库到: {dst}")
    return dst


def format_singer(singer: str) -> str:
    return (singer or "").replace("\n", " / ")


def get_playlists_for_song(con: sqlite3.Connection, song_id: int, song_type: int) -> str:
    rows = con.execute(
        """
        SELECT nf.folderName
        FROM NEWFOLDERSONGS f
        JOIN NEWFOLDERS nf ON f.seq = nf.seq
        WHERE f.id = ? AND f.type = ? AND nf.foldertype = 1
        """,
        (song_id, song_type),
    ).fetchall()
    return ", ".join(r[0] for r in rows) if rows else "-"


def parse_dragged_path(raw: str) -> Path:
    """解析终端中手动输入或从 Finder 拖入的文件路径（自动处理引号与反斜杠转义）。"""
    text = raw.strip()
    if not text:
        return Path("")
    try:
        parts = shlex.split(text)
        if parts:
            text = parts[0]
    except ValueError:
        text = text.strip("'\"")
    return Path(text).expanduser().resolve()


def do_match(
    song_id: int,
    audio_path: Path,
    song_type: int = 13,
    no_relaunch: bool = False,
    relaunch: bool = False,
) -> None:
    ensure_db()
    src = audio_path.expanduser().resolve()
    if not src.is_file():
        sys.exit(f"音频文件不存在: {src}")

    ext = src.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        sys.exit(f"不支持的音频格式: {ext}（目前支持: {', '.join(sorted(SUPPORTED_EXTS))}）")

    con_ro = open_ro()
    row = con_ro.execute(
        "SELECT id, type, name, singer, file FROM SONGS WHERE id = ? AND type = ?",
        (song_id, song_type),
    ).fetchone()
    con_ro.close()
    if not row:
        sys.exit(
            f"在 SONGS 表中找不到 id={song_id}, type={song_type}。\n"
            "提示：请先在 QQ 音乐中打开包含该歌曲的歌单，再用 `search` 确认 song_id。"
        )

    sid, stype, name, singer, old_file = row
    print(f"目标歌曲: {name} - {format_singer(singer)} (id={sid}, type={stype})")
    print(f"本地音频: {src}")

    was_running = is_qqmusic_running()
    quit_qqmusic()
    backup_db()

    rel_path = f"/LocalMatched/{sid}-{stype}{ext}"
    dst = BASE_DIR / rel_path.lstrip("/")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o644)
    fsize = dst.stat().st_size

    # 若之前关联过不同路径/后缀的普通音频副本，清理旧副本
    if old_file and old_file != rel_path and (
        old_file.startswith("/LocalMatched/") or old_file.startswith("/iMusic/")
    ):
        old_dst = BASE_DIR / old_file.lstrip("/")
        if old_dst.exists() and old_dst.suffix.lower() in SUPPORTED_EXTS:
            old_dst.unlink()

    con = sqlite3.connect(DB_PATH)
    con.execute(
        "UPDATE SONGS SET file = ?, filesize = ? WHERE id = ? AND type = ?",
        (rel_path, fsize, sid, stype),
    )
    con.commit()
    con.close()

    print(f"已复制音频到沙盒: {dst} ({fsize:,} bytes)")
    print(f"已更新数据库记录: file={rel_path}, filesize={fsize}")

    if not no_relaunch and (was_running or relaunch):
        launch_qqmusic()
    print("匹配完成！")


def cmd_search(args) -> None:
    con = open_ro()
    kw = f"%{args.keyword}%"
    rows = con.execute(
        """
        SELECT id, type, name, singer, album, file, filesize
        FROM SONGS
        WHERE type = 13 AND (name LIKE ? OR singer LIKE ? OR album LIKE ?)
        ORDER BY id DESC
        LIMIT ?
        """,
        (kw, kw, kw, args.limit),
    ).fetchall()
    if not rows:
        print(f"未在本地数据库中找到包含「{args.keyword}」的歌曲。")
        print("提示：请先在 QQ 音乐里把目标歌曲加入歌单并打开过该歌单，使其缓存到本地数据库。")
        con.close()
        return

    print(f"找到 {len(rows)} 首歌曲：\n")
    for sid, stype, name, singer, album, fpath, fsize in rows:
        playlists = get_playlists_for_song(con, sid, stype)
        status = f"已关联: {fpath}" if fpath else "未关联本地文件"
        print(f"  ID: {sid}  |  {name} - {format_singer(singer)}")
        print(f"      歌单: {playlists}  |  状态: {status}")
    con.close()


def cmd_list(args) -> None:
    con = open_ro()
    if args.matched:
        rows = con.execute(
            """
            SELECT id, type, name, singer, file, filesize
            FROM SONGS
            WHERE type = 13 AND (
                file LIKE '%.mp3' OR file LIKE '%.flac' OR file LIKE '%.m4a' OR file LIKE '%.wav'
            )
            ORDER BY name
            """
        ).fetchall()
        title = "已手动匹配普通音频的歌曲"
    else:
        rows = con.execute(
            """
            SELECT DISTINCT s.id, s.type, s.name, s.singer, s.file, s.filesize
            FROM SONGS s
            JOIN NEWFOLDERSONGS f ON s.id = f.id AND s.type = f.type
            JOIN NEWFOLDERS nf ON f.seq = nf.seq
            WHERE nf.foldertype = 1 AND s.type = 13 AND s.file = ''
            ORDER BY s.name
            """
        ).fetchall()
        title = "自建歌单中尚无本地文件的歌曲（无音源灰歌通常会出现在这里）"

    if not rows:
        print(f"{title}：无")
        con.close()
        return

    print(f"{title}（共 {len(rows)} 首）：\n")
    for sid, stype, name, singer, fpath, fsize in rows:
        playlists = get_playlists_for_song(con, sid, stype)
        extra = f" -> {fpath}" if fpath else ""
        print(f"  ID: {sid:<12} | {name} - {format_singer(singer)}  [{playlists}]{extra}")
    con.close()


def cmd_match(args) -> None:
    do_match(
        song_id=args.song_id,
        audio_path=Path(args.audio_file),
        song_type=args.song_type,
        no_relaunch=args.no_relaunch,
        relaunch=args.relaunch,
    )


def cmd_unmatch(args) -> None:
    ensure_db()
    con_ro = open_ro()
    row = con_ro.execute(
        "SELECT id, type, name, singer, file FROM SONGS WHERE id = ? AND type = ?",
        (args.song_id, args.song_type),
    ).fetchone()
    con_ro.close()
    if not row:
        sys.exit(f"找不到 id={args.song_id}, type={args.song_type}")

    sid, stype, name, singer, old_file = row
    if not old_file:
        print(f"歌曲「{name}」当前未绑定本地文件。")
        return

    was_running = is_qqmusic_running()
    quit_qqmusic()
    backup_db()

    con = sqlite3.connect(DB_PATH)
    con.execute(
        "UPDATE SONGS SET file = '', filesize = 0 WHERE id = ? AND type = ?",
        (sid, stype),
    )
    con.commit()
    con.close()

    if old_file.startswith("/LocalMatched/") or old_file.startswith("/iMusic/"):
        target_file = BASE_DIR / old_file.lstrip("/")
        if target_file.exists() and target_file.suffix.lower() in SUPPORTED_EXTS:
            target_file.unlink()
            print(f"已删除沙盒副本: {target_file}")

    print(f"已解除歌曲「{name}」({sid}) 的本地匹配。")
    if not args.no_relaunch and was_running:
        launch_qqmusic()


def cmd_restore(args) -> None:
    ensure_db()
    if args.backup_file:
        src = Path(args.backup_file).expanduser().resolve()
        if not src.is_file():
            sys.exit(f"备份文件不存在: {src}")
    else:
        if not BACKUP_DIR.exists():
            sys.exit(f"没有找到任何备份（目录不存在: {BACKUP_DIR}）")
        backups = sorted(BACKUP_DIR.glob("qqmusic.sqlite.bak.*"), reverse=True)
        if not backups:
            sys.exit(f"备份目录为空: {BACKUP_DIR}")
        print("可用的数据库备份（从新到旧）：")
        for idx, b in enumerate(backups, 1):
            size_kb = b.stat().st_size / 1024
            print(f"  [{idx}] {b.name} ({size_kb:.1f} KB)")
        choice = input("\n输入编号恢复（直接回车取消）: ").strip()
        if not choice:
            print("已取消。")
            return
        try:
            src = backups[int(choice) - 1]
        except (ValueError, IndexError):
            sys.exit("无效编号。")

    was_running = is_qqmusic_running()
    quit_qqmusic()
    shutil.copy2(src, DB_PATH)
    print(f"已从 {src} 恢复数据库。")
    if not args.no_relaunch and was_running:
        launch_qqmusic()


def cmd_interactive(_args) -> None:
    """交互式向导：支持关键词搜索 + 直接将音频文件拖入终端完成匹配。"""
    con = open_ro()
    print("=== Mac 版 QQ 音乐本地音频匹配向导 ===\n")
    kw = input("1) 输入歌名或歌手关键词（直接回车列出歌单中未关联本地文件的歌曲）: ").strip()

    if kw:
        like = f"%{kw}%"
        rows = con.execute(
            """
            SELECT id, type, name, singer, file
            FROM SONGS
            WHERE type = 13 AND (name LIKE ? OR singer LIKE ? OR album LIKE ?)
            ORDER BY (file = '') DESC, id DESC
            LIMIT 20
            """,
            (like, like, like),
        ).fetchall()
    else:
        rows = con.execute(
            """
            SELECT DISTINCT s.id, s.type, s.name, s.singer, s.file
            FROM SONGS s
            JOIN NEWFOLDERSONGS f ON s.id = f.id AND s.type = f.type
            JOIN NEWFOLDERS nf ON f.seq = nf.seq
            WHERE nf.foldertype = 1 AND s.type = 13 AND s.file = ''
            ORDER BY s.name
            LIMIT 30
            """
        ).fetchall()

    if not rows:
        print("未找到匹配的歌曲，请先在 QQ 音乐中打开包含该歌曲的歌单后再试。")
        con.close()
        return

    print()
    for idx, (sid, stype, name, singer, fpath) in enumerate(rows, 1):
        playlists = get_playlists_for_song(con, sid, stype)
        tag = f" [已关联: {Path(fpath).name}]" if fpath else ""
        print(f"  [{idx}] {name} - {format_singer(singer)}  (ID: {sid}, 歌单: {playlists}){tag}")
    con.close()

    sel = input("\n2) 输入要匹配的歌曲编号（直接回车退出）: ").strip()
    if not sel:
        return
    try:
        sid, stype, name, singer, _ = rows[int(sel) - 1]
    except (ValueError, IndexError):
        sys.exit("无效编号。")

    raw_path = input("\n3) 把本地音频文件直接拖进终端窗口，然后按回车: ").strip()
    if not raw_path:
        print("已取消。")
        return
    audio_path = parse_dragged_path(raw_path)
    print()
    do_match(song_id=sid, audio_path=audio_path, song_type=stype)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Mac 版 QQ 音乐本地音频匹配工具（直接运行进入交互向导）"
    )
    sub = parser.add_subparsers(dest="command")

    p_search = sub.add_parser("search", help="按歌名/歌手搜索本地数据库里的歌曲 ID")
    p_search.add_argument("keyword", help="搜索关键词")
    p_search.add_argument("-n", "--limit", type=int, default=20, help="最多显示条数")
    p_search.set_defaults(func=cmd_search)

    p_list = sub.add_parser("list", help="列出歌单中未关联本地文件的歌曲，或已手动匹配的歌曲")
    p_list.add_argument("--matched", action="store_true", help="查看所有已手动匹配的普通音频歌曲")
    p_list.set_defaults(func=cmd_list)

    p_match = sub.add_parser("match", help="将本地音频绑定到指定 song_id")
    p_match.add_argument("song_id", type=int, help="目标歌曲的 song_id（可用 search 查看）")
    p_match.add_argument("audio_file", help="本地音频文件路径 (.mp3/.flac/.m4a/.wav)")
    p_match.add_argument("--song-type", type=int, default=13, help="歌曲 type（默认 13）")
    p_match.add_argument("--no-relaunch", action="store_true", help="完成后不自动重开 QQ 音乐")
    p_match.add_argument("--relaunch", action="store_true", help="即使原本未运行也自动打开 QQ 音乐")
    p_match.set_defaults(func=cmd_match)

    p_unmatch = sub.add_parser("unmatch", help="解除指定 song_id 的本地音频绑定")
    p_unmatch.add_argument("song_id", type=int, help="目标歌曲的 song_id")
    p_unmatch.add_argument("--song-type", type=int, default=13, help="歌曲 type（默认 13）")
    p_unmatch.add_argument("--no-relaunch", action="store_true", help="完成后不自动重开 QQ 音乐")
    p_unmatch.set_defaults(func=cmd_unmatch)

    p_restore = sub.add_parser("restore", help="从备份恢复 qqmusic.sqlite")
    p_restore.add_argument("backup_file", nargs="?", help="指定备份文件路径（省略则交互选择）")
    p_restore.add_argument("--no-relaunch", action="store_true", help="恢复后不自动重开 QQ 音乐")
    p_restore.set_defaults(func=cmd_restore)

    args = parser.parse_args()
    if not args.command:
        cmd_interactive(args)
    else:
        args.func(args)


if __name__ == "__main__":
    main()
