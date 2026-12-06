# -*- coding: utf-8 -*-
"""两台电脑共用一个库：网盘文件夹在哪、找网盘里的库、建链接、认网盘冲突副本、各台电脑的登记。

只用 Python 自带的库。

做法：
- 库放在网盘的同步文件夹里；每台电脑的 ~/AI记忆库 是指向它的链接，所以各家看到的路径哪台都一样。
- 版本记录（git）不放网盘，每台电脑各存各的，在 ~/.ai-memory-hub/history.git。
- 库里 接入/<电脑>/ 一台电脑一个文件夹：本机.json 记这台接了哪几家；<AI>.md 是那台电脑上那家开工读的文件，
  那家的开工文件就是指向它的链接。哪台整理，都会把所有电脑的这几个文件重算一遍，网盘一同步，另一台就读到新卡。
- 收件箱按电脑分：收件箱/<AI>@<电脑>.md，两台电脑不会同时改同一个文件。
"""
import json
import os
import re
from pathlib import Path

HOME = Path.home()
IS_WIN = os.name == "nt"

REG = "接入"              # 库里放各台电脑登记和开工文件的文件夹
REG_FILE = "本机.json"


# ───────────────────────── 网盘文件夹 ─────────────────────────

def _label_cloudstorage(name):
    low = name.lower()
    if low.startswith("onedrive"):
        return "OneDrive"
    if low.startswith("dropbox"):
        return "Dropbox"
    if low.startswith("googledrive"):
        return "Google 云端硬盘"
    if low.startswith("box"):
        return "Box"
    if "nutstore" in low or "坚果云" in name:
        return "坚果云"
    return name


def cloud_roots():
    """这台电脑上的网盘同步文件夹：[(给人看的名字, 路径)]，只列存在的。"""
    out = []

    def add(label, p):
        p = Path(p)
        try:
            if not p.is_dir():
                return
            rp = p.resolve()
        except OSError:
            return
        if all(rp != q.resolve() for _, q in out):
            out.append((label, p))

    if IS_WIN:
        add("iCloud 云盘", HOME / "iCloudDrive")
        add("iCloud 云盘（Obsidian）", HOME / "iCloudDrive" / "iCloud~md~obsidian")
        for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            v = os.environ.get(var)
            if v:
                add("OneDrive", v)
        add("OneDrive", HOME / "OneDrive")
    else:
        mobile = HOME / "Library" / "Mobile Documents"
        add("iCloud 云盘", mobile / "com~apple~CloudDocs")
        add("iCloud 云盘（Obsidian）", mobile / "iCloud~md~obsidian" / "Documents")
        cs = HOME / "Library" / "CloudStorage"
        try:
            subs = sorted(cs.iterdir()) if cs.is_dir() else []
        except OSError:
            subs = []
        for d in subs:
            if _isdir(d) and not d.name.startswith("."):
                add(_label_cloudstorage(d.name), d)
        add("OneDrive", HOME / "OneDrive")
    add("Dropbox", HOME / "Dropbox")
    for n in ("坚果云", "我的坚果云", "Nutstore Files", "Nutstore"):
        add("坚果云", HOME / n)
    # 百度网盘"同步空间"：在选的位置下建一个 BaiduSyncdisk 文件夹（Mac 上翻过 8.7.9 版的程序；Windows 常放某个盘的根上）
    add("百度网盘同步空间", HOME / "BaiduSyncdisk")
    if IS_WIN:
        for drv in "CDEFG":
            add("百度网盘同步空间", Path("%s:/BaiduSyncdisk" % drv))
    return out


def cloud_of(path):
    """path 在哪个网盘文件夹里：返回 (名字, 网盘根)；不在就 (None, None)。"""
    try:
        rp = Path(path).resolve()
    except OSError:
        return None, None
    for label, root in cloud_roots():
        rr = root.resolve()
        if rp == rr or rr in rp.parents:
            return label, root
    return None, None


LIB_MARKS = ("核心卡.md", "MEMORY.md")


def _isfile(p):
    try:
        return Path(p).is_file()
    except OSError:          # 没权限（比如没给读 iCloud 云盘的授权）
        return False


def _exists(p):
    try:
        return Path(p).exists()
    except OSError:
        return False


def _isdir(p):
    try:
        return Path(p).is_dir()
    except OSError:
        return False


def looks_like_lib(d):
    """'ok'＝是库；'没下载'＝网盘里有，但还是占位文件（老系统的 .xxx.icloud）；None＝不是（或者读不了）。"""
    d = Path(d)
    if all(_isfile(d / m) for m in LIB_MARKS):
        return "ok"
    if all(_isfile(d / m) or _exists(d / (".%s.icloud" % m)) for m in LIB_MARKS):
        return "没下载"
    return None


def find_libs(max_depth=3, roots=None, max_dirs=20000):
    """在网盘文件夹里找记忆库（往下最多找 3 层，一个网盘最多看 2 万个文件夹）。返回 [(网盘名字, 库路径, 状态)]。"""
    found, seen = [], set()
    for label, root in (roots if roots is not None else cloud_roots()):
        stack = [(root, 0)]
        visited = 0
        while stack and visited < max_dirs:
            d, depth = stack.pop()
            visited += 1
            st = looks_like_lib(d)
            if st:
                try:
                    key = d.resolve()
                except OSError:
                    key = d
                if key not in seen:
                    seen.add(key)
                    found.append((label, d, st))
                continue
            if depth >= max_depth:
                continue
            try:
                subs = [p for p in d.iterdir() if _isdir(p) and not p.name.startswith(".")
                        and p.name not in ("node_modules", "Library")]
            except OSError:
                continue
            if len(subs) > 3000:
                continue
            for p in sorted(subs, reverse=True):
                stack.append((p, depth + 1))
    return found


# ───────────────────────── 链接 ─────────────────────────

def link_target(p):
    """p 是链接（Windows 上包括目录联接）就返回它指向哪；不是返回 None。"""
    try:
        return os.readlink(str(p))
    except (OSError, ValueError, NotImplementedError):
        return None


def is_link(p):
    return link_target(p) is not None


def make_link(link, target, is_dir=False):
    """建链接。Windows 上建文件夹用"目录联接"（不用开发者模式）；建文件链接要开发者模式，建不了就抛 OSError。"""
    link, target = str(link), str(target)
    if target.startswith("\\\\?\\"):      # Windows 读出来的目录联接带这个前缀，建的时候去掉
        target = target[4:]
    try:
        os.symlink(target, link, target_is_directory=is_dir)
        return "链接"
    except (OSError, NotImplementedError):
        if IS_WIN and is_dir:
            import _winapi  # noqa: 只在 Windows 上有
            _winapi.CreateJunction(target, link)
            return "目录联接"
        raise


def remove_link(p):
    p = str(p)
    if IS_WIN and os.path.isdir(p) and is_link(p):
        os.rmdir(p)          # 目录联接/目录链接要用 rmdir，不能 unlink
    else:
        os.unlink(p)


# ───────────────────────── 网盘冲突副本 ─────────────────────────
# 两台电脑同时改了同一个文件，网盘会多出一份：
#   iCloud：MEMORY 2.md　　Google 云端硬盘：MEMORY (1).md
#   Dropbox：MEMORY (某某's conflicted copy 2026-12-06).md　　OneDrive：MEMORY-DESKTOP-AB12CD.md
#   坚果云：MEMORY-冲突.md（Windows）、MEMORY-NSConflict.md（Mac）　　百度网盘等：括号里带"冲突"的
_CONFLICT_SUFFIX = re.compile(
    r" \d{1,3}"                                                    # iCloud：MEMORY 2.md
    r"| \(\d{1,3}\)"                                               # Google 云端硬盘：MEMORY (1).md
    r"| ?[(（][^()（）]*(?:conflicted copy|冲突)[^()（）]*[)）]"      # Dropbox、百度网盘等：括号里带"冲突"
    r"|-(?:冲突|NSConflict)(?:-[^/\\]+)?"                          # 坚果云：-冲突、-NSConflict（共享文件夹后面带昵称）
    r"|-(?:DESKTOP|LAPTOP)-[A-Z0-9]{4,}"                            # OneDrive：-电脑名
)


def conflict_base(name, existing):
    """name（带 .md）像不像 existing 里某个文件的网盘冲突副本；像就返回原文件名。
    原文件得真的在，才算副本（免得把正常条目当成副本）。"""
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    tail = "." + ext if ext else ""
    for i in range(len(stem) - 1, 0, -1):
        base = stem[:i] + tail
        if base in existing and base != name and _CONFLICT_SUFFIX.fullmatch(stem[i:]):
            return base
    return None


def conflict_copies(folder):
    """一个文件夹里的网盘冲突副本：[(副本, 原文件名)]。"""
    folder = Path(folder)
    try:
        names = {p.name for p in folder.iterdir() if p.is_file()}
    except OSError:
        return []
    out = []
    for n in sorted(names):
        b = conflict_base(n, names)
        if b:
            out.append((folder / n, b))
    return out


# ───────────────────────── 各台电脑的登记 ─────────────────────────

def safe_name(s):
    """电脑名用在文件名里：只留字母、数字、汉字、横线、下划线。"""
    s = re.sub(r"[^\w一-鿿-]+", "-", (s or "").strip()).strip("-")
    return s[:24]


def registry(lib):
    """库里登记过的电脑：{名字: 本机.json 的内容}。"""
    out = {}
    root = Path(lib) / REG
    try:
        subs = sorted(root.iterdir()) if root.is_dir() else []
    except OSError:
        subs = []
    for d in subs:
        f = d / REG_FILE
        if d.is_dir() and f.is_file():
            try:
                info = json.loads(f.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            info.setdefault("名字", d.name)
            out[d.name] = info
    return out


def next_name(lib):
    used = set(registry(lib))
    i = 1
    while "电脑%d" % i in used:
        i += 1
    return "电脑%d" % i
