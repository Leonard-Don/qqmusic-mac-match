# qqmusic-mac-match

为 **macOS 版 QQ 音乐** 补齐类似 Windows 端的**手动匹配本地音频**能力。

> **解决什么问题？**
> 歌单里某首歌已下架/无在线音源，但你自己本地已经准备好了合法的原曲音频（`.mp3` / `.flac` / `.m4a` / `.wav`）。
> Windows 版 QQ 音乐支持手动将本地文件绑定到目标歌曲直接播放，而 Mac 版自带的「匹配歌曲」仅支持自动联网匹配，遇到无音源歌曲或标签不全的音频经常匹配失败。
> 本工具让你在 Mac 上也能手动将本地音频关联到歌单里的目标歌曲，保留原有歌单位置、封面、歌词与评论区。

---

## 特点

* **零依赖**：纯 Python 3 标准库实现，macOS 开箱即用。
* **非侵入**：不修改客户端二进制文件、不注入 dylib、不涉及任何加密格式解密。
* **交互友好**：支持交互向导（搜歌 → 选编号 → 把音频直接拖进终端），也支持命令行一键匹配。
* **安全可回滚**：每次写入前自动安全退出 QQ 音乐并备份 `qqmusic.sqlite`，支持 `restore` 一键还原。

---

## 工作原理

macOS 版 QQ 音乐将歌曲元数据和本地文件路径存储在沙盒内的 SQLite 数据库中：

```text
~/Library/Containers/com.tencent.QQMusicMac/Data/Library/Application Support/QQMusicMac/qqmusic.sqlite
```

客户端判断歌单中的歌曲是否可播、以及加载播放路径时，会优先检查 `SONGS` 表的 `file` 字段对应的本地文件是否存在。由于 macOS 沙盒限制，直接填沙盒外的路径在重启后会失去访问权限；本工具将你指定的本地音频复制到 QQ 音乐沙盒内的独立目录 `LocalMatched/<id>-13.<ext>`（脱离客户端自动管理的 `iMusic/` 缓存目录，避免更新或缓存清理误删），并更新 `SONGS` 表的 `file` 与 `filesize` 字段，从而稳定生效。

---

## 使用方法

> **前置条件**：目标歌曲需先存在于你的 QQ 音乐歌单中（并在 Mac 客户端里打开过该歌单，让它同步到本地数据库）。

### 方式一：交互向导（最简单，推荐）

直接运行脚本，按提示输入歌名关键词、选编号，再把本地音频文件直接从 Finder 拖进终端窗口回车即可：

```bash
python3 qqmusic_match.py
```

### 方式二：命令行子命令

```bash
# 1. 搜索本地数据库中的目标歌曲，获取 song_id
python3 qqmusic_match.py search "歌名关键词"

# 或者列出自建歌单中尚无本地文件的歌曲
python3 qqmusic_match.py list

# 2. 将本地音频匹配到指定 song_id（支持 .mp3 / .flac / .m4a / .wav）
python3 qqmusic_match.py match <song_id> "/path/to/your-song.flac"

# 查看所有已手动匹配的普通音频歌曲
python3 qqmusic_match.py list --matched

# 解除匹配并清理沙盒内的副本
python3 qqmusic_match.py unmatch <song_id>

# 如需回滚，从自动备份中恢复数据库
python3 qqmusic_match.py restore
```

---

## 注意事项

1. **仅对当前 Mac 生效**：本地音频关联存储在当前 Mac 的数据库与沙盒目录中，不会同步到手机端或其他设备。
2. **保留原文件备份**：本工具采用**复制**而非移动，不会改动你的原音频文件；建议保留原文件，避免以后重装 QQ 音乐或在设置中清理全部本地缓存后需要重新匹配。
3. **支持格式**：`.mp3`、`.flac`、`.m4a`、`.wav`。
4. **退出重开**：修改数据库期间脚本会自动安全退出 QQ 音乐并在完成后重新打开，以防客户端内存缓存覆盖修改。

---

## 免责声明

本项目仅用于辅助管理用户**自有合法本地音频文件**与 macOS 版 QQ 音乐本地数据库的关联，不提供任何音频下载、版权绕过、加密文件解密或会员功能破解。修改本地数据库存在因客户端版本升级导致字段变化的风险，请妥善保留自动生成的数据库备份。

---

## License

[MIT](./LICENSE)
