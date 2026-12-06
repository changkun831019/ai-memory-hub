#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 跨平台记忆库 · 命令行。只用 Python 自带的库（3.8 以上）。

  python3 memhub.py detect                         电脑上装了哪些 AI、各读哪个文件、接没接
  python3 memhub.py init [--admin claude]          建库（默认 ~/AI记忆库），已有的文件不覆盖
  python3 memhub.py import claude --from <记忆文件夹>  把 Claude 的记忆一条条搬进库
  python3 memhub.py import workbuddy|dsh|codex|gemini  把这家记下的"你"导进收件箱
  python3 memhub.py inbox                          看收件箱里有什么
  python3 memhub.py set <条目> 可见=全部 级别=核心 一句话="……" 核心分组=……
  python3 memhub.py build [-m 说明] [--clear-inbox] 整理：重算核心卡和副本、发给各家、记日志、存一版
  python3 memhub.py check [--quotes 20]            体检
  python3 memhub.py connect workbuddy dsh ...      接上（改文件前先备份）
  python3 memhub.py connect claude --link-memory <Claude 记忆文件夹>
  python3 memhub.py disconnect <AI>|all [--exact]  断开
  python3 memhub.py backups | restore <备份号>      看备份 / 一键恢复
  python3 memhub.py guard <文件>                   查文件里有没有手机号、身份证号、密钥、密码
  python3 memhub.py status

两台电脑共用（库放网盘）：
  python3 memhub.py init --lib <网盘>/AI记忆库 [--name 家里]   新库直接建在网盘里
  python3 memhub.py move <网盘文件夹> [--name 家里]            已有的库挪进网盘
  python3 memhub.py find                                     找这台电脑网盘里的库
  python3 memhub.py join [--from <网盘里的库>] [--name 笔记本]  另一台电脑接上网盘里的库（再 connect 各家）
  python3 memhub.py sync                                     这台电脑各家的开工文件对上库里现在的核心卡

库的位置：--lib 指定，或者环境变量 AI_MEMORY_HUB_LIB，或者上次用过的，默认 ~/AI记忆库。
备份和状态放在 ~/.ai-memory-hub/（不在库里，库删了也能恢复）。
"""
import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hub_guard  # noqa: E402
import hub_platforms as P  # noqa: E402
import hub_share as S  # noqa: E402

try:  # Windows 控制台默认不是 UTF-8
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

HOME = Path.home()
STATE_DIR = Path(os.environ.get("AI_MEMORY_HUB_HOME", str(HOME / ".ai-memory-hub")))
STATE_FILE = STATE_DIR / "state.json"
BACKUP_DIR = STATE_DIR / "backups"
TEMPLATES = HERE.parent / "templates"
LOCAL_GIT = "history.git"     # 库放网盘时，版本记录放本机这里（不放网盘，免得同步出冲突）
DEFAULT_NAME = "AI记忆库"

CORE = "核心卡.md"
INDEX = "MEMORY.md"
README = "读我.md"
LOG = "整理记录.md"
SPECIAL = {CORE, INDEX, README, LOG}
INBOX, ARCHIVE, REPLICA = "收件箱", "归档", "副本"
REG = S.REG                  # 接入/<电脑>/：各台电脑的登记和各家开工读的那份

CORE_LIMIT = 3000            # 核心卡上限（字）
INDEX_LINES, INDEX_CHARS = 200, 25000   # Claude Code 开工读 MEMORY.md 的上限
VIS_ALL, VIS_LOCAL = "全部", "只给本机"
LEVELS = ("核心", "常用", "偶尔")
BLOCK_START = "<!-- ai-memory-hub:start -->"
BLOCK_END = "<!-- ai-memory-hub:end -->"
RULES_START = "<!-- hub:rules:start -->"
RULES_END = "<!-- hub:rules:end -->"
PLACEHOLDER = "（在这里写"


# ───────────────────────── 小工具 ─────────────────────────

def _tz():
    """整理记录、备份号用哪个时区：环境变量 AI_MEMORY_HUB_TZ，或 state.json 里的 "tz"（比如 Asia/Shanghai）。
    电脑时区和人不在一个地方时（比如机器设成美西、人在北京）用得上；没设就用电脑的时区。"""
    name = os.environ.get("AI_MEMORY_HUB_TZ")
    if not name and STATE_FILE.exists():
        try:
            name = json.loads(STATE_FILE.read_text(encoding="utf-8")).get("tz")
        except ValueError:
            name = None
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return None


def now():
    tz = _tz()
    return _dt.datetime.now(tz).replace(tzinfo=None) if tz else _dt.datetime.now()


def stamp():
    return now().strftime("%Y%m%d-%H%M%S")


def today():
    return now().strftime("%Y-%m-%d")


def sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def read(p):
    return Path(p).read_text(encoding="utf-8")


def write(p, text):
    p = Path(p)
    if os.path.islink(str(p)):           # 链接：写到它指向的文件里，链接本身留着
        p = Path(os.path.realpath(str(p)))
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".hubtmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(p))


def write_if_changed(p, text):
    """内容一样就不写（库在网盘里时，少改一个文件就少一次同步、少一分冲突）。返回写没写。"""
    try:
        if Path(p).is_file() and read(p) == text:
            return False
    except (OSError, UnicodeDecodeError):
        pass
    write(p, text)
    return True


def show(p):
    """路径给人看：主目录写成 ~。"""
    s = str(p)
    h = str(HOME)
    return "~" + s[len(h):] if s.startswith(h) else s


def say(*a):
    print(*a)


def die(msg):
    print("✗ " + msg, file=sys.stderr)
    sys.exit(1)


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(read(STATE_FILE))
        except ValueError:
            pass
    return {"lib": None, "admin": None, "connected": {}}


def save_state(st):
    write(STATE_FILE, json.dumps(st, ensure_ascii=False, indent=2))


def lib_path(args, st, must_exist=True):
    cand = getattr(args, "lib", None) or os.environ.get("AI_MEMORY_HUB_LIB") or st.get("lib") or str(HOME / "AI记忆库")
    lib = Path(os.path.abspath(os.path.expanduser(cand)))
    if must_exist and not (lib / INDEX).exists():
        to = S.link_target(lib)
        if to:
            die("%s 指向 %s，现在打不开（网盘没登录、没同步下来，或者库被挪走了）。" % (show(lib), to))
        die("没找到记忆库 %s（里面要有 MEMORY.md）。先跑 init。" % show(lib))
    return lib


def local_git_dir(lib):
    """库自己里面有 .git 就用它（返回 None）；库放网盘的，版本记录在本机 ~/.ai-memory-hub/history.git。"""
    if (Path(lib) / ".git").exists():
        return None
    gd = load_state().get("git_dir")
    return Path(gd) if gd and Path(gd).is_dir() else None


def has_git(lib):
    return (Path(lib) / ".git").exists() or local_git_dir(lib) is not None


def git(lib, *a, **kw):
    if not shutil.which("git"):
        return None
    gd = kw.get("gd") or local_git_dir(lib)
    real = os.path.realpath(str(lib))
    pre = ["--git-dir", str(gd), "--work-tree", real] if gd else []
    try:
        return subprocess.run(["git", "-c", "user.name=AI记忆库", "-c", "user.email=ai-memory-hub@localhost",
                               "-c", "core.quotepath=false"] + pre + list(a),
                              cwd=real, capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None


GIT_EXCLUDE = ".DS_Store\nIcon?\n*.icloud\n.~*\ndesktop.ini\n*.hubtmp\n.obsidian/workspace*\n.obsidian/cache\n"


def init_local_git(lib, st, src_git=None):
    """库放网盘：版本记录建在本机（src_git 是原来库里的 .git，就接着它的历史）。"""
    if not shutil.which("git"):
        return None
    gd = STATE_DIR / LOCAL_GIT
    if gd.exists():
        gd = STATE_DIR / ("history-%s.git" % stamp())
    gd.parent.mkdir(parents=True, exist_ok=True)
    if src_git and Path(src_git).is_dir():
        shutil.copytree(str(src_git), str(gd), symlinks=True)
        git(lib, "config", "core.bare", "false", gd=gd)
        git(lib, "config", "--unset", "core.worktree", gd=gd)
    else:
        git(lib, "init", "-q", gd=gd)
    write(gd / "info" / "exclude", GIT_EXCLUDE)
    st["git_dir"] = str(gd)
    return gd


def git_commit(lib, msg):
    """存一版。存之前先拦一遍：收件箱里的敏感信息打码；条目、核心卡、目录里要是有，这次不存，免得进了版本记录。"""
    if not has_git(lib):
        return False
    for p in sorted((lib / INBOX).glob("*.md")):
        txt, hits = hub_guard.redact(read(p))
        if hits:
            write(p, txt)
    bad = [p.name for p in [e.path for e in entries(lib)] + [lib / CORE, lib / INDEX, lib / LOG]
           if p.exists() and hub_guard.scan(read(p))]
    if bad:
        say("  ⚠ %s 里有手机号、密钥这类，这次没存版本。先删掉，再整理一次。" % "、".join(bad[:5]))
        return False
    git(lib, "add", "-A")
    r = git(lib, "commit", "-q", "-m", msg)
    return bool(r and r.returncode == 0)


# ───────────────────────── 条目（一条记忆一个文件） ─────────────────────────

FM_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


def _unq(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        try:
            return json.loads(v)
        except ValueError:
            return v[1:-1]
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def _q(v):
    v = str(v)
    if not v or re.search(r"[:#\"'\[\]{}]|^\s|\s$|^[-?|>!&*%@`]", v):
        return json.dumps(v, ensure_ascii=False)
    return v


def parse_fm(text):
    m = FM_RE.match(text)
    if not m:
        return {}, None
    fm, parent = {}, None
    for line in m.group(1).splitlines():
        if not line.strip():
            continue
        if line[:1] in (" ", "\t"):
            if parent:
                k, sep, v = line.strip().partition(":")
                if sep:
                    fm.setdefault(parent + "." + k.strip(), _unq(v))
            continue
        k, sep, v = line.partition(":")
        if not sep:
            continue
        k, v = k.strip(), v.strip()
        if v == "":
            parent = k
            continue
        parent = None
        fm[k] = _unq(v)
    return fm, m


def set_fields(text, fields):
    """在开头的卡片信息里加上或改掉几栏（顶层的）。没有卡片信息就新建一段。"""
    m = FM_RE.match(text)
    if not m:
        head = "".join("%s: %s\n" % (k, _q(v)) for k, v in fields.items())
        return "---\n" + head + "---\n\n" + text
    lines = m.group(1).splitlines()
    for k, v in fields.items():
        newline = "%s: %s" % (k, _q(v))
        for i, line in enumerate(lines):
            if line[:1] not in (" ", "\t") and line.partition(":")[0].strip() == k:
                lines[i] = newline
                break
        else:
            lines.append(newline)
    return "---\n" + "\n".join(lines) + "\n---\n" + text[m.end():]


def first_word(v):
    return (v or "").replace("　", " ").split("#")[0].strip().split(" ")[0] if v else ""


class Entry(object):
    def __init__(self, path):
        self.path = Path(path)
        self.text = read(path)
        self.fm, _ = parse_fm(self.text)
        self.name = self.fm.get("name") or self.path.stem

    @property
    def type(self):
        return self.fm.get("type") or self.fm.get("metadata.type") or self.path.stem.split("-")[0]

    @property
    def visible(self):
        v = first_word(self.fm.get("可见"))
        return VIS_ALL if v == VIS_ALL else VIS_LOCAL

    @property
    def level(self):
        v = first_word(self.fm.get("级别"))
        return v if v in LEVELS else "常用"

    @property
    def line(self):
        return (self.fm.get("一句话") or self.fm.get("description") or "").strip()

    @property
    def group(self):
        return (self.fm.get("核心分组") or "").strip() or "其他"


def entries(lib):
    out = []
    files = sorted(Path(lib).glob("*.md"))
    names = {p.name for p in files}
    shared_lib = (Path(lib) / REG).is_dir()
    for p in files:
        if p.name in SPECIAL or p.name.startswith("."):
            continue
        if shared_lib and S.conflict_base(p.name, names):
            continue      # 网盘里的共用库：冲突副本（"xxx 2.md" 这种）不当条目用，体检会报
        try:
            out.append(Entry(p))
        except (OSError, UnicodeDecodeError):
            pass
    return out


def index_order(lib):
    """MEMORY.md 里出现的先后（用来给核心卡排顺序）。"""
    try:
        txt = read(Path(lib) / INDEX)
    except OSError:
        return {}
    order = {}
    for i, m in enumerate(re.finditer(r"\(([^()\s]+?)\.md\)|\[\[([^\]]+)\]\]", txt)):
        n = m.group(1) or m.group(2)
        order.setdefault(n, i)
    return order


# ───────────────────────── 备份和恢复 ─────────────────────────

class Backup(object):
    def __init__(self, reason):
        self.id = stamp()
        n = 1
        while (BACKUP_DIR / self.id).exists():
            n += 1
            self.id = "%s-%d" % (stamp(), n)
        self.dir = BACKUP_DIR / self.id
        self.dir.mkdir(parents=True)
        self.manifest = {"id": self.id, "created": now().isoformat(timespec="seconds"),
                         "reason": reason, "items": []}

    def _slot(self, target):
        k = len(self.manifest["items"])
        return "%02d_%s" % (k, Path(target).name or "root")

    def save(self, target, move_dir=False):
        """记下 target 现在的样子。move_dir=True 时把整个文件夹挪进备份（不复制）。"""
        target = Path(target)
        item = {"target": str(target), "existed": False, "type": None, "saved": None,
                "link_to": None, "sha256": None}
        if S.is_link(target):
            item.update(existed=True, type="symlink", link_to=S.link_target(target),
                        sha256=sha(target.read_bytes()) if target.is_file() else None)
        elif target.is_dir():
            slot = self._slot(target)
            if move_dir:
                shutil.move(str(target), str(self.dir / slot))
            else:
                shutil.copytree(str(target), str(self.dir / slot), symlinks=True)
            item.update(existed=True, type="dir", saved=slot)
        elif target.is_file():
            slot = self._slot(target)
            shutil.copy2(str(target), str(self.dir / slot))
            item.update(existed=True, type="file", saved=slot, sha256=sha(target.read_bytes()))
        self.manifest["items"].append(item)
        self.flush()
        return item

    def flush(self):
        write(self.dir / "manifest.json", json.dumps(self.manifest, ensure_ascii=False, indent=2))


def backup_target(bk, target, lib=None):
    """备份一家的开工文件。它要是用户自己的链接（比如 dotfiles 仓库里的），后面写进去的是它指向的那个文件，
    所以那个文件也存一份；指向库里的（我们建的链接）不用存。"""
    item = bk.save(target)
    t = Path(target)
    if S.is_link(t) and t.is_file():
        real = os.path.realpath(str(t))
        inside = lib is not None and (real + os.sep).startswith(os.path.realpath(str(lib)) + os.sep)
        if not inside:
            bk.save(Path(real))
    return item


def load_manifest(bid):
    p = BACKUP_DIR / bid / "manifest.json"
    if not p.exists():
        die("没有这个备份：%s。用 backups 看有哪些。" % bid)
    return json.loads(read(p))


def restore_item(bid, item):
    target = Path(item["target"])
    src = BACKUP_DIR / bid / item["saved"] if item.get("saved") else None
    if S.is_link(target):
        S.remove_link(target)
    elif target.is_file():
        target.unlink()
    elif target.is_dir():
        if item["existed"] and item["type"] == "dir":
            shutil.rmtree(str(target))
        else:
            return "跳过：%s 现在是个文件夹，备份时它不是，没动" % show(target)
    if not item["existed"]:
        return "删掉（接上前没有）：%s" % show(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if item["type"] == "file":
        shutil.copy2(str(src), str(target))
    elif item["type"] == "dir":
        shutil.copytree(str(src), str(target), symlinks=True)
    elif item["type"] == "symlink":
        S.make_link(target, item["link_to"], is_dir=os.path.isdir(item["link_to"]))
    return "恢复：%s" % show(target)


def restore_backup(bid, only_targets=None):
    man = load_manifest(bid)
    items = [it for it in man["items"] if not only_targets or it["target"] in only_targets]
    safety = Backup("恢复 %s 之前的样子" % bid)
    for it in items:
        safety.save(it["target"])
    msgs = [restore_item(bid, it) for it in items]
    return safety.id, msgs


# ───────────────────────── 核心卡、副本、给各家的那一段 ─────────────────────────

def strip_comments(text):
    return re.sub(r"[ \t]*<!--.*?-->[ \t]*\n?", "", text, flags=re.S)


def core_identity_ok(lib):
    p = Path(lib) / CORE
    if not p.exists():
        return False
    txt = read(p)
    m = re.search(r"##\s*我是谁\s*\n(.*?)(?:\n##\s|\Z)", txt, re.S)
    return bool(m and m.group(1).strip() and PLACEHOLDER not in m.group(1))


def render_rules(lib):
    es = [e for e in entries(lib) if e.level == "核心" and e.visible == VIS_ALL]
    order = index_order(lib)

    def key(e):
        try:
            return (0, float(e.fm.get("核心排序")), e.name)
        except (TypeError, ValueError):
            return (1, order.get(e.name, order.get(e.path.stem, 10 ** 6)), e.name)
    es.sort(key=key)
    groups = []
    for e in es:
        if e.group not in groups:
            groups.append(e.group)
    lines = []
    for g in groups:
        if len(groups) > 1:
            lines.append("### %s" % g)
        for e in es:
            if e.group == g:
                s = e.line.strip()
                lines.append("- " + (s if re.search(r"[。！？.!?）)」”]$", s) else s + "。"))
        lines.append("")
    return "\n".join(lines).strip(), es


def rebuild_core(lib):
    p = Path(lib) / CORE
    txt = read(p)
    body, es = render_rules(lib)
    if RULES_START in txt and RULES_END in txt:
        a = txt.index(RULES_START) + len(RULES_START)
        b = txt.index(RULES_END)
        txt = txt[:a] + "\n" + body + "\n" + txt[b:]
    else:
        txt = txt.rstrip() + "\n\n## 规矩\n\n%s\n%s\n%s\n" % (RULES_START, body, RULES_END)
    write_if_changed(p, txt)
    return len(strip_comments(txt)), es


def core_text(lib):
    """给各家的核心卡正文：去掉注释和空行堆。"""
    txt = strip_comments(read(Path(lib) / CORE))
    return re.sub(r"\n{3,}", "\n\n", txt).strip()


def rebuild_replica(lib):
    """副本/：只放「可见: 全部」的条目。只改有变化的文件（库在网盘里时，不整个删了重建）。"""
    rep = Path(lib) / REPLICA
    rep.mkdir(exist_ok=True)
    kept, blocked, want = [], [], {}
    for e in entries(lib):
        if e.visible != VIS_ALL:
            continue
        hits = hub_guard.scan(e.text)
        if hits:
            blocked.append((e, hits))
            continue
        want[e.path.name] = e
        kept.append(e)
    for p in list(rep.iterdir()):
        if p.name != "目录.md" and (p.is_file() or os.path.islink(str(p))) and p.name not in want:
            p.unlink()          # 改成只给本机的、删了的、网盘冲突副本
    for name, e in want.items():
        dst = rep / name
        if not dst.is_file() or dst.read_bytes() != e.path.read_bytes():
            shutil.copy2(str(e.path), str(dst))
    lines = ["# 副本目录", "",
             "<!-- 整理时自动生成，只放「可见: 全部」的条目。别在这里改，改库里的原文件。 -->", ""]
    for e in kept:
        desc = (e.fm.get("description") or e.line).replace("\n", " ")
        lines.append("- [%s](%s) — %s" % (e.name, e.path.name, desc))
    write_if_changed(rep / "目录.md", "\n".join(lines) + "\n")
    return kept, blocked


def display_lib(lib):
    s = str(lib)
    return "~" + s[len(str(HOME)):] if s.startswith(str(HOME) + os.sep) else s


def render_block(plat, lib, admin, display=None, inbox=None):
    """给一家的那一段。display＝那台电脑上库叫什么（默认这台的）；inbox＝那家的收件箱文件名（不带 .md）。"""
    L = display or display_lib(lib)
    box = inbox or plat.inbox
    if plat.style == "import":
        if plat.key == admin:
            body = ("## AI 跨平台记忆库\n@%s/%s\n\n上面是用户的核心卡，所有项目都适用。完整的库在 %s"
                    "（目录 MEMORY.md、说明 读我.md）。你是这个库的管理员：用户说「整理记忆库」「体检记忆库」"
                    "「把记忆库从某家断开」时，用 ai-memory-hub 技能。" % (L, CORE, L))
        else:
            body = ("## AI 跨平台记忆库\n@%s/%s\n\n细节在 %s/%s/目录.md，用到哪条再打开哪条；库里副本以外的文件别翻。"
                    "用户让你长期记住的，追加一行到 %s/%s/%s.md（格式见 %s/%s），不改库里别的文件。"
                    % (L, CORE, L, REPLICA, L, INBOX, box, L, README))
    else:
        body = core_text(lib) + "\n\n" + (
            "## 记忆库怎么用\n"
            "- 上面这张卡来自用户电脑上的「AI 跨平台记忆库」（%s）。更多细节看 %s/%s/目录.md，用到哪条再打开哪条；"
            "库里副本以外的文件不是给你看的，别翻。\n"
            "- 用户让你长期记住的规矩、你核实过的做法，只往 %s/%s/%s.md 末尾追加一行：\n"
            "  `- 年-月-日｜%s｜原话：\"……\"｜要记：……｜类型：规矩`\n"
            "  不改库里别的文件。\n"
            "- 密码、密钥、验证码、手机号、身份证号一律不记。"
        ) % (L, L, REPLICA, L, INBOX, box, plat.name)
    return "%s\n%s\n%s" % (BLOCK_START, body.strip(), BLOCK_END)


def put_block(old, block):
    if old is None or not old.strip():
        return block + "\n"
    if BLOCK_START in old and BLOCK_END in old:
        a = old.index(BLOCK_START)
        b = old.index(BLOCK_END) + len(BLOCK_END)
        return old[:a] + block + old[b:]
    return old.rstrip("\n") + "\n\n" + block + "\n"


def drop_block(text):
    if BLOCK_START not in text or BLOCK_END not in text:
        return text
    a = text.index(BLOCK_START)
    b = text.index(BLOCK_END) + len(BLOCK_END)
    head, tail = text[:a], text[b:]
    if head.endswith("\n\n"):
        head = head[:-1]
    if tail.startswith("\n"):
        tail = tail[1:]
    out = head + tail
    return "" if not out.strip() else out



# ───────────────────────── 两台电脑共用（库放网盘） ─────────────────────────

REG_README = """# 接入：每台电脑接了哪几家

一台电脑一个文件夹（名字是接上时起的，比如"家里""笔记本"）：

- `本机.json`：那台电脑接了哪几家、各用什么办法接的。那台电脑自己写。
- `<AI>.md`：那台电脑上那家 AI 开工读的文件。那边的开工文件是指向这里的链接，
  所以不管在哪台电脑整理，网盘一同步，各家下次开工就读到新的核心卡。

整理时自动重算，别手改。要改规矩，改库里的条目，再整理。
"""

SHARED_README = """
## 两台电脑共用（库放在网盘里）

- 每台电脑上的 `~/AI记忆库` 是指向网盘里这个文件夹的链接，各家看到的路径哪台都一样。
- `接入/<电脑>/`：那台电脑接了哪几家；`<AI>.md` 是那家开工读的文件，整理时自动重算。
- 收件箱按电脑分：`收件箱/<AI>@<电脑>.md`，两台电脑不会同时改同一个文件。
- 版本记录（git）不放网盘，每台电脑各存各的：`~/.ai-memory-hub/history.git`。
- 别在两台电脑上同时整理。网盘冲突多出来的副本（"MEMORY 2.md" 这种），体检会找出来。
"""


def link_path(lib, computer, key):
    """库里 接入/<电脑>/<AI>.md。lib 用这台电脑上的链接路径（~/AI记忆库），不用网盘真路径。"""
    return Path(lib) / REG / computer / (key + ".md")


def _norm_path(p):
    s = os.path.expanduser(str(p))
    if s.startswith("\\\\?\\"):          # Windows 读目录联接会带 \\?\ 前缀
        s = s[4:]
    return os.path.normcase(os.path.normpath(s))


def same_path(a, b):
    return _norm_path(a) == _norm_path(b)


def this_reg(lib, st):
    """这台电脑在库里的登记 接入/<电脑>/本机.json：按本机的 state 写（内容没变就不写）。"""
    name = st["computer"]
    p = Path(lib) / REG / name / S.REG_FILE
    old = {}
    if p.is_file():
        try:
            old = json.loads(read(p))
        except ValueError:
            old = {}
    info = {"名字": name, "编号": st.get("computer_id"), "系统": P.OS_NAME,
            "库": display_lib(lib), "管理员": st.get("admin") or "claude",
            "接上": {k: {"方式": v.get("mode") or ("引用" if P.PLATFORMS[k].style == "import" else "抄")}
                   for k, v in sorted(st.get("connected", {}).items())},
            "登记": old.get("登记") or now().strftime("%Y-%m-%d %H:%M")}
    tz = os.environ.get("AI_MEMORY_HUB_TZ") or st.get("tz")
    if tz:
        info["时区"] = tz
    write_if_changed(p, json.dumps(info, ensure_ascii=False, indent=2) + "\n")
    if not (Path(lib) / REG / "读我.md").exists():
        write(Path(lib) / REG / "读我.md", REG_README)
    return info


def render_computer(lib, info):
    """按一台电脑的登记，重算库里 接入/<电脑>/<AI>.md（只改有变化的）。返回改了的 [AI 名字]。"""
    name = info.get("名字")
    changed = []
    for key in info.get("接上", {}):
        plat = P.PLATFORMS.get(key)
        if not plat or plat.style == "import":
            continue
        p = link_path(lib, name, key)
        old = read(p) if p.is_file() else None
        new = put_block(old, render_block(plat, lib, info.get("管理员") or "claude",
                                          display=info.get("库"), inbox="%s@%s" % (plat.inbox, name)))
        if write_if_changed(p, new):
            changed.append(plat.name)
    return changed


def clean_derived_conflicts(lib):
    """副本/ 和 接入/ 里的东西整理时都会重算，网盘冲突出的副本直接删。返回删了几个。"""
    n = 0
    folders = [Path(lib) / REPLICA]
    reg = Path(lib) / REG
    if reg.is_dir():
        folders += [d for d in reg.iterdir() if d.is_dir()]
    for f in folders:
        for copy, base in S.conflict_copies(f):
            if f.name != REPLICA:     # 接入/<电脑>/：记忆库那段外面是那家自己记的，原文件里没有的就留着给体检报
                try:
                    have = set(read(f / base).splitlines())
                    if any(l.strip() and l not in have for l in drop_block(read(copy)).splitlines()):
                        continue
                except (OSError, UnicodeDecodeError):
                    continue
            copy.unlink()
            n += 1
    return n


def add_shared_readme(lib):
    p = Path(lib) / README
    if p.is_file() and "## 两台电脑共用" not in read(p):
        write(p, read(p).rstrip("\n") + "\n" + SHARED_README)


def link_state(lib, st, key, info):
    """链接方式接的那家，开工文件现在怎样：'正常' / '缺库里那份' / '不是链接' / '指错了' / '没了'。"""
    t = Path(info["target"])
    want = link_path(lib, st["computer"], key)
    cur = S.link_target(t)
    if cur is not None:
        if not same_path(cur, want):
            return "指错了"
        return "正常" if want.is_file() else "缺库里那份"
    return "不是链接" if t.exists() else "没了"


def repair_link(lib, st, key, info, bk=None):
    """把那家的开工文件接回指向库里那份的链接。它要是被换成了普通文件（那家自己整个重写过），
    多出来的行先收进这台电脑的收件箱，不丢。返回一句话。"""
    plat = P.PLATFORMS[key]
    t = Path(info["target"])
    want = link_path(lib, st["computer"], key)
    state = link_state(lib, st, key, info)
    if state == "正常":
        return "链接正常"
    if not want.is_file():
        render_computer(lib, this_reg(lib, st))
    if state == "缺库里那份":
        return "库里那份补上了"
    bk = bk or Backup("修 %s 的开工文件之前" % plat.name)
    salvaged = 0
    if state == "不是链接":
        txt = read(t)
        ref = set(read(want).splitlines()) if want.is_file() else set()
        extra = [l for l in drop_block(txt).splitlines() if l.strip() and l not in ref]
        if extra:
            box = ensure_inbox(lib, plat, st)
            quoted = "\n".join("> " + l for l in extra)
            with open(str(box), "a", encoding="utf-8") as f:
                f.write("\n## 导入｜%s｜%s：%s 里它自己写的（这个文件原来是指向库的链接，被换成了普通文件）\n\n%s\n"
                        % (today(), plat.name, show(t), quoted))
            salvaged = len(extra)
    bk.save(t)
    old = read(t) if t.is_file() else None
    if S.is_link(t) or t.exists():
        S.remove_link(t)
    t.parent.mkdir(parents=True, exist_ok=True)
    try:
        S.make_link(t, want)
    except OSError:                  # 建不了文件链接：退回成抄，开工文件不能空着
        info["mode"] = "抄"
        this_reg(lib, st)
        write(t, put_block(old if old and BLOCK_START in old else None,
                           render_block(plat, lib, st.get("admin") or "claude", inbox=inbox_stem(plat, st))))
        return "这台电脑建不了文件链接，改成把核心卡抄进 %s（以后要 sync 才换新卡）" % show(t)
    msg = {"指错了": "链接指错了，改回指向 %s" % show(want), "没了": "开工文件没了，重新接上",
           "不是链接": "开工文件被换成了普通文件，接回链接"}[state]
    if salvaged:
        msg += "；它自己写的 %d 行收进了 %s" % (salvaged, show(ensure_inbox(lib, plat, st)))
    return msg


def attach_inline_shared(plat, lib, st, bk, info, force_copy=False):
    """库放网盘时接一家（抄核心卡那几家）：开工文件换成指向库里 接入/<电脑>/<AI>.md 的链接，
    所以哪台电脑整理过，这家都读到新卡。文件里有用户自己写的东西、或者建不了文件链接（没开开发者模式的
    Windows），就照旧抄一份进去，这台电脑要 sync 才换新卡。返回 (办法, 新内容)。"""
    target = Path(info["target"]) if info.get("target") else plat.target()
    want = link_path(lib, st["computer"], plat.key)
    cur = S.link_target(target)
    old = read(target) if target.is_file() else None
    if cur is not None and same_path(cur, want):
        mode = "链接"
    elif force_copy or cur is not None or (old is not None and drop_block(old).strip()):
        mode = "抄"      # 用户自己写过东西，或者本来就是用户自己的链接（比如 dotfiles）：不动，照旧抄进去
    else:
        mode = "链接"
    info["mode"] = mode
    st.setdefault("connected", {})[plat.key] = info
    render_computer(lib, this_reg(lib, st))
    if mode == "链接" and not (cur is not None and same_path(cur, want)):
        try:
            if S.is_link(target) or target.exists():
                S.remove_link(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            S.make_link(target, want)
        except OSError:
            mode = info["mode"] = "抄"
            this_reg(lib, st)
    if mode == "抄":
        new = put_block(old, render_block(plat, lib, st.get("admin") or "claude", inbox=inbox_stem(plat, st)))
        write(target, new)
        return mode, new
    return mode, read(target)


# ───────────────────────── 口令 ─────────────────────────

def cmd_detect(args):
    st = load_state()
    say("系统：%s（Windows 上的路径没实测过）" % P.OS_NAME if P.IS_WIN else "系统：%s" % P.OS_NAME)
    say("")
    for p in P.PLATFORMS.values():
        inst = p.installed()
        t = p.target()
        state = "已接" if p.key in st.get("connected", {}) else ("文件在" if t.exists() else "文件还没有")
        lim = "上限 %s %s" % (format(p.limit, ","), p.limit_unit) if p.limit else "没有硬上限"
        ver = "本机实测过" if p.verified.get(P.OS_NAME) else "按文档写的，未实测"
        say("%s %s" % ("●" if inst else "○", p.name) + ("" if inst else "（没装）"))
        if inst:
            say("    开工读：%s（%s，%s）" % (show(t), state, lim))
            say("    %s%s。" % (p.note, ver))
            if p.key == "claude":
                for mem, real, n in p.memory_dirs()[:6]:
                    link = "" if mem.resolve() == mem else "（链接→%s）" % show(real)
                    say("    记忆文件夹：%s  %d 条%s" % (show(mem), n, link))
            if p.key == "workbuddy":
                for m in p.profile_mirrors():
                    say("    云端画像镜像：%s（只读，改要去 设置 → 记忆与进化 → 管理云端记忆 → 编辑）" % show(m))
        say("")
    roots = S.cloud_roots()
    if roots:
        say("网盘文件夹（库放这里，两台电脑能共用）：%s" % "、".join("%s %s" % (l, show(r)) for l, r in roots))
        for label, pth, stt in S.find_libs(roots=roots):
            say("  网盘里已经有记忆库：%s（%s）%s" % (show(pth), label, "，还没下载到这台电脑" if stt == "没下载" else ""))
    say_cloud_advice(roots)
    if st.get("shared"):
        say("这台电脑接着网盘里的库：%s（叫「%s」）" % (show(st.get("lib_real", "")), st.get("computer")))


def cmd_init(args):
    st = load_state()
    lib = lib_path(args, st, must_exist=False)
    label, _ = S.cloud_of(lib if lib.exists() else lib.parent)
    existing = (lib / INDEX).exists()
    converted = False
    if not st.get("shared"):
        if args.shared or (label and not existing):
            lib, converted = setup_cloud_lib(lib, st, label, args.name, existing), existing
        elif label and existing:
            say("（这个库在%s里，现在是一台电脑用的。要两台电脑共用：init --shared）" % label)
    lib.mkdir(parents=True, exist_ok=True)
    made = []
    for name in (CORE, README, LOG, INDEX):
        dst = lib / name
        if not dst.exists():
            src = TEMPLATES / name
            txt = read(src) if src.exists() else ("# 记忆目录\n" if name == INDEX else "")
            write(dst, txt.replace("{库}", display_lib(lib)))
            made.append(name)
    for d in (INBOX, ARCHIVE, REPLICA):
        (lib / d).mkdir(exist_ok=True)
    admin = P.get(args.admin).key if args.admin else (st.get("admin") or "claude")
    st["lib"], st["admin"] = str(lib), admin
    for p in P.PLATFORMS.values():
        if p.key != admin and p.installed():
            ensure_inbox(lib, p, st)
    gi = lib / ".gitignore"
    if not gi.exists():
        write(gi, ".DS_Store\n.obsidian/workspace*\n.obsidian/cache\n*.hubtmp\n")
    save_state(st)
    if st.get("shared"):
        this_reg(lib, st)
        add_shared_readme(lib)
    if shutil.which("git") and not has_git(lib):
        if st.get("shared"):
            init_local_git(lib, st)
            save_state(st)
            made.append("版本记录（放本机 %s，不放网盘）" % show(st["git_dir"]))
        else:
            git(lib, "init", "-q")
            made.append(".git（每次整理存一版）")
        git_commit(lib, "建库")
    elif converted:
        git_commit(lib, "%s 改成两台电脑共用" % today())
    say("✓ 记忆库：%s" % show(lib))
    if st.get("shared"):
        say("  放在网盘里：%s（这台电脑叫「%s」）" % (show(st["lib_real"]), st["computer"]))
    say("  新建：%s" % ("、".join(made) if made else "没有（都在了）"))
    say("  管理员：%s" % P.PLATFORMS[admin].name)


def setup_cloud_lib(lib, st, label, name=None, existing=False):
    """库放网盘、几台电脑共用：库在网盘里，这台电脑的 ~/AI记忆库 是指向它的链接。返回这台电脑上库的地址。
    existing＝这个库原来是一台电脑用的（init --shared）：先备份，版本记录挪出网盘，接着的各家改成链接。"""
    reg = S.registry(lib) if lib.is_dir() else {}
    if reg:
        die("%s 已经是共用的记忆库了（%s 在用）。这台电脑要用它：join --from \"%s\"。" % (show(lib), "、".join(reg), lib))
    real = Path(os.path.realpath(str(lib)))
    addr = HOME / DEFAULT_NAME
    cur = S.link_target(addr)
    if cur is not None:
        if not same_path(os.path.realpath(str(addr)), str(real)):
            die("%s 已经指向别处（%s）。（这一步什么都没改）" % (show(addr), cur))
    elif os.path.lexists(str(addr)):
        if same_path(addr, real):
            die("~/%s 本身就是网盘里的文件夹？用 move 把库挪进网盘的同步文件夹。（这一步什么都没改）" % DEFAULT_NAME)
        if S.looks_like_lib(addr):
            die("这台电脑已经有一个库 %s 了。要把它放进网盘，用 move <网盘文件夹>。（这一步什么都没改）" % show(addr))
        die("%s 已经有别的东西了。（这一步什么都没改）" % show(addr))
    bk = Backup("改成两台电脑共用之前" if existing else "新库建在网盘里之前")
    bk.save(STATE_FILE)
    real.mkdir(parents=True, exist_ok=True)
    if cur is None:
        bk.save(addr)
        S.make_link(addr, real, is_dir=True)
    st.update({"shared": True, "lib": str(addr), "lib_real": str(real),
               "computer": S.safe_name(name) or "电脑1",
               "computer_id": st.get("computer_id") or uuid.uuid4().hex[:8]})
    st["admin"] = st.get("admin") or "claude"
    st.setdefault("connected", {})
    if existing:
        if (real / ".git").is_dir():
            init_local_git(addr, st, src_git=real / ".git")
            bk.save(real / ".git", move_dir=True)       # 网盘里的 .git 挪进备份；以后版本记录在本机存
        save_state(st)
        for n, r in share_connected(addr, st, bk):
            say("  %s：%s" % (n, r))
        say("  改之前的样子在备份 %s；要退回：restore %s" % (bk.id, bk.id))
    return addr


def share_connected(lib, st, bk):
    """库刚变成网盘共用：这台已经接上的各家，开工文件改成链接（有用户自己写的照旧抄），收件箱改按电脑分。"""
    results = []
    admin = st.get("admin") or "claude"
    for key, info in list(st.get("connected", {}).items()):
        plat = P.PLATFORMS[key]
        target = Path(info["target"])
        if plat.style == "import":
            old = read(target) if target.exists() else None
            new = put_block(old, render_block(plat, lib, admin, inbox=inbox_stem(plat, st)))
            if old != new:
                backup_target(bk, target, lib)
                write(target, new)
            results.append((plat.name, "照旧引 %s/%s，不用改" % (display_lib(lib), CORE)))
        else:
            backup_target(bk, target, lib)
            mode, _ = attach_inline_shared(plat, lib, st, bk, info)
            results.append((plat.name, "开工文件换成链接，指向库里的 %s" % show(link_path(lib, st["computer"], key))
                            if mode == "链接" else "照旧抄在 %s（文件里有你自己写的东西，或者这台电脑建不了文件链接）" % show(target)))
        if key != admin:
            ensure_inbox(lib, plat, st)
        save_state(st)
    this_reg(lib, st)
    add_shared_readme(lib)
    return results


def inbox_stem(plat, st):
    """收件箱文件名（不带 .md）。库放网盘、几台电脑共用时按电脑分：<AI>@<电脑>，两台不会同时改一个文件。"""
    if st.get("shared") and st.get("computer"):
        return "%s@%s" % (plat.inbox, st["computer"])
    return plat.inbox


def ensure_inbox(lib, plat, st=None):
    st = load_state() if st is None else st
    p = Path(lib) / INBOX / (inbox_stem(plat, st) + ".md")
    if not p.exists():
        write(p, inbox_header(plat, st.get("computer") if st.get("shared") else None))
    return p


def inbox_header(plat, computer=None):
    who = plat.name + ("（%s）" % computer if computer else "")
    return ("# 收件箱 · %s\n\n"
            "<!-- %s 学到要长期记的，只往这个文件末尾追加，一条一行：\n"
            "- 2026-12-06｜%s｜原话：\"以后封面字不要超过 6 个\"｜要记：封面主字 ≤6 字｜类型：规矩\n"
            "整理记忆库时由管理员合并进库，然后清空。 -->\n" % (who, plat.name, plat.name))


def inbox_owner(p):
    """收件箱文件 → (哪家, 哪台电脑)。"""
    stem = Path(p).stem
    key, _, comp = stem.partition("@")
    plat = next((x for x in P.PLATFORMS.values() if x.inbox == key), None)
    return plat, (comp or None)


HUB_FIELDS = ("可见", "级别", "一句话", "核心分组", "核心排序")


def strip_hub_fields(text):
    m = FM_RE.match(text)
    if not m:
        return text
    lines = [l for l in m.group(1).splitlines()
             if not (l[:1] not in (" ", "\t") and l.partition(":")[0].strip() in HUB_FIELDS)]
    return "---\n" + "\n".join(lines) + "\n---\n" + text[m.end():]


def import_entry_file(lib, src, defaults):
    """把一条记忆文件搬进库：查敏感信息，补上可见/级别。
    库里已有同名的：正文以来源为准，库里定过的可见/级别/一句话/核心分组留着。返回 (状态, 命中)。"""
    text = read(src)
    hits = hub_guard.scan(text)
    if hits:
        return "拦下", hits
    dst = Path(lib) / src.name
    fm, _ = parse_fm(text)
    fields = {k: v for k, v in defaults.items() if k not in fm}
    if dst.exists():
        cur = read(dst)
        if strip_hub_fields(cur) == strip_hub_fields(text):
            return "一样", []
        old = Entry(dst)
        fields.update({k: old.fm[k] for k in HUB_FIELDS if k in old.fm})
        write(dst, set_fields(text, fields) if fields else text)
        return "更新", []
    write(dst, set_fields(text, fields) if fields else text)
    return "新加", []


def cmd_import(args):
    st = load_state()
    lib = lib_path(args, st)
    plat = P.get(args.ai)
    if plat.key == "claude" and args.src:
        src = Path(os.path.expanduser(args.src)).resolve()
        if not src.is_dir():
            die("不是文件夹：%s" % args.src)
        stats, blocked = {}, []
        for f in sorted(src.glob("*.md")):
            if f.name == INDEX:
                continue
            s, hits = import_entry_file(lib, f, {"可见": VIS_LOCAL, "级别": "常用"})
            stats[s] = stats.get(s, 0) + 1
            if hits:
                blocked.append((f, hits))
        idx_src, idx_dst = src / INDEX, lib / INDEX
        if idx_src.exists():
            cur = read(idx_dst) if idx_dst.exists() else ""
            if len(cur.strip().splitlines()) <= 3:
                lines = read(idx_src).splitlines()
                keep = [l for l in lines
                        if all((lib / n).exists() for n in re.findall(r"\(([^()\s]+?\.md)\)", l))]
                write(idx_dst, "\n".join(keep) + "\n")
                stats["目录"] = 1
                if len(keep) < len(lines):
                    stats["目录里去掉被拦下的"] = len(lines) - len(keep)
        say("✓ 从 %s 搬进库：%s" % (show(src), "、".join("%s %d" % kv for kv in stats.items())))
        for f, hits in blocked:
            say("  ✗ 拦下 %s：%s（这条没进库，去原文件里删掉敏感信息再导）" % (
                f.name, "、".join("第%d行%s %s" % (h[2], h[1], h[3]) for h in hits)))
        return
    # 其他几家：把找得到的"关于你"原样（打码后）放进收件箱
    if plat.key == "claude":
        sources = [plat.target()]
    else:
        sources = plat.import_sources()
    box = ensure_inbox(lib, plat)
    chunks, n_hits = [], 0
    for src in sources:
        if not src.exists():
            continue
        txt = read(src)
        if BLOCK_START in txt:
            txt = drop_block(txt)
        txt = extract_profile(txt)
        if not txt.strip() or is_blank_template(txt):
            continue
        txt, hits = hub_guard.redact(txt)
        n_hits += len(hits)
        mtime = _dt.datetime.fromtimestamp(src.stat().st_mtime).strftime("%Y-%m-%d")
        quoted = "\n".join("> " + l if l.strip() else ">" for l in txt.strip().splitlines())
        chunks.append("\n## 导入｜%s｜%s：%s（文件最后改动 %s）\n\n%s\n" % (today(), plat.name, show(src), mtime, quoted))
    if not chunks:
        say("○ %s 没有记下关于你的东西（找过：%s）" % (plat.name, "、".join(show(s) for s in sources)))
        return
    with open(str(box), "a", encoding="utf-8") as f:
        f.write("".join(chunks))
    say("✓ %s 记下的东西导进了 %s（%d 段%s）" % (plat.name, show(box), len(chunks),
                                          "，拦下 %d 处敏感信息" % n_hits if n_hits else ""))
    say("  下一步：读一遍，跟用户核对哪些对、哪些过时了，对的整理成条目，再 build --clear-inbox。")


def extract_profile(txt):
    """WorkBuddy 云端画像镜像：只取"Memory Block"那段，丢掉后面的 RAW_JSON。"""
    txt = re.sub(r"<!--\s*RAW_JSON_START.*?RAW_JSON_END\s*-->", "", txt, flags=re.S)
    return txt


def is_blank_template(txt):
    """WorkBuddy/OpenClaw 那几个没填过的模板（USER.md 之类）。"""
    body = re.sub(r"\A---.*?---", "", txt, flags=re.S)
    filled = re.findall(r"^[ \t]*-[ \t]*\*\*[^*\n]+:\*\*[ \t]*(\S.*)$", body, re.M)
    filled = [f for f in filled if not f.startswith("_(")]
    return ("_Learn about the person" in body or "_Fill this in" in body) and not filled


def cmd_inbox(args):
    st = load_state()
    lib = lib_path(args, st)
    n = 0
    for p in sorted((lib / INBOX).glob("*.md")):
        body = strip_comments(read(p))
        body = re.sub(r"\A#.*\n", "", body).strip()
        if not body:
            continue
        body, hits = hub_guard.redact(body)
        n += 1
        say("── %s%s" % (show(p), "（%d 处敏感信息已打码，整理时会拦下）" % len(hits) if hits else ""))
        say(body)
        say("")
    if not n:
        say("收件箱是空的。")


def cmd_set(args):
    st = load_state()
    lib = lib_path(args, st)
    p = lib / (args.entry if args.entry.endswith(".md") else args.entry + ".md")
    if not p.exists():
        die("库里没有 %s" % p.name)
    fields = {}
    for kv in args.pairs:
        k, sep, v = kv.partition("=")
        if not sep:
            die("写成 栏=值，比如 可见=全部")
        k = k.strip()
        if k == "可见" and v not in (VIS_ALL, VIS_LOCAL):
            die("可见 只能是「全部」或「只给本机」")
        if k == "级别" and v not in LEVELS:
            die("级别 只能是 核心 / 常用 / 偶尔")
        fields[k] = v
    text = read(p)
    if fields.get("可见") == VIS_ALL:
        hits = hub_guard.scan(text)
        if hits:
            die("%s 里有敏感信息，不能设成全部可见：%s" % (p.name, "、".join("第%d行%s" % (h[2], h[1]) for h in hits)))
    write(p, set_fields(text, fields))
    say("✓ %s：%s" % (p.stem, "，".join("%s=%s" % kv for kv in fields.items())))


def push(lib, st, only=None, everyone=False):
    """把核心卡重新发给这台电脑接上的各家。返回 [(名字, 结果)]。
    库放网盘时：先重算库里 接入/ 下这台（everyone=True 时是所有登记过的电脑）各家读的那份；
    链接方式接的，开工文件就是那份，查一下链接还在；抄进去的，照旧改那一段。"""
    out = []
    admin = st.get("admin") or "claude"
    if st.get("shared"):
        mine = this_reg(lib, st)
        reg = S.registry(lib)
        reg[mine["名字"]] = mine
        for name, info in sorted(reg.items()):
            if name != mine["名字"] and not everyone:
                continue
            ch = render_computer(lib, info)
            if ch and name != mine["名字"]:
                out.append(("%s 上的 %s" % (name, "、".join(ch)), "库里那份已更新，网盘同步过去，下次开工就读到"))
    for key, info in st.get("connected", {}).items():
        if only and key not in only:
            continue
        plat = P.PLATFORMS[key]
        target = Path(info["target"])
        if st.get("shared") and info.get("mode") == "链接":
            res = repair_link(lib, st, key, info)
            size = plat.size(read(target)) if target.is_file() else 0
            if plat.limit and size > plat.limit:
                res += "（%s %d，超过上限 %d，会被截断）" % (plat.limit_unit, size, plat.limit)
            out.append((plat.name, res))
            continue
        old = read(target) if target.exists() else None
        new = put_block(old, render_block(plat, lib, admin, inbox=inbox_stem(plat, st)))
        size = plat.size(new)
        warn = ""
        if plat.limit and size > plat.limit:
            warn = "（%s %d，超过上限 %d，会被截断）" % (plat.limit_unit, size, plat.limit)
        if old == new:
            out.append((plat.name, "没变" + warn))
            continue
        bk = Backup("整理时更新 %s 之前" % plat.name)
        backup_target(bk, target, lib)
        write(target, new)
        info["block_sha"] = sha(new)
        out.append((plat.name, "已更新 %s%s" % (show(target), warn)))
    save_state(st)
    return out


def cmd_build(args):
    st = load_state()
    lib = lib_path(args, st)
    report = []
    if st.get("shared"):
        n = clean_derived_conflicts(lib)
        if n:
            report.append("副本/、接入/ 里网盘冲突多出来的 %d 个文件删了（这两处都是整理时重算的）" % n)
    # 1. 收件箱：先拦敏感信息
    redacted = 0
    for p in sorted((lib / INBOX).glob("*.md")):
        txt, hits = hub_guard.redact(read(p))
        if hits:
            write(p, txt)
            redacted += len(hits)
    if redacted:
        report.append("收件箱拦下 %d 处敏感信息（已换成 [已拦下:…]）" % redacted)
    # 2. 每条补齐 可见 / 级别
    filled = 0
    for e in entries(lib):
        add = {}
        if "可见" not in e.fm:
            add["可见"] = VIS_LOCAL
        if "级别" not in e.fm:
            add["级别"] = "常用"
        if add:
            write(e.path, set_fields(e.text, add))
            filled += 1
    if filled:
        report.append("%d 条新记忆补上了默认的「可见: 只给本机」「级别: 常用」" % filled)
    # 3. 核心卡
    if not (lib / CORE).exists():
        die("库里没有核心卡.md，先 init。")
    size, core_es = rebuild_core(lib)
    report.append("核心卡 %d 条规矩、%d 字（上限 %d）" % (len(core_es), size, CORE_LIMIT))
    if size > CORE_LIMIT:
        die("核心卡 %d 字，超过 %d。把几条的级别从「核心」改成「常用」，或者把「一句话」写短，再整理。" % (size, CORE_LIMIT))
    if not core_identity_ok(lib):
        report.append("⚠ 核心卡的「我是谁」还没写，先写好、给用户看过再接各家")
    # 4. 副本
    kept, blocked = rebuild_replica(lib)
    report.append("副本 %d 条（只放「可见: 全部」的）" % len(kept))
    for e, hits in blocked:
        report.append("⚠ %s 标了全部可见，但里面有%s，没放进副本" % (e.name, "、".join(sorted(set(h[1] for h in hits)))))
    # 5. 目录上限
    idx = read(lib / INDEX)
    n_lines, n_chars = len(idx.splitlines()), len(idx)
    flag = "" if n_lines <= INDEX_LINES and n_chars <= INDEX_CHARS else "  ⚠ 超了，Claude 开工读不全"
    report.append("目录 MEMORY.md %d 行、%d 字（上限 %d 行、%d 字）%s" % (n_lines, n_chars, INDEX_LINES, INDEX_CHARS, flag))
    # 6. 收件箱归档
    if args.clear_inbox:
        moved = 0
        for p in sorted((lib / INBOX).glob("*.md")):
            body = strip_comments(read(p))
            body = re.sub(r"\A#.*\n", "", body).strip()
            plat, comp = inbox_owner(p)
            # 库放网盘时，别的电脑的收件箱：存进归档后删掉（那边下次追加会自己新建），不去改它
            mine = not st.get("shared") or (comp is not None and comp == st.get("computer"))
            if body:
                arch = lib / ARCHIVE / ("收件箱_%s_%s" % (stamp(), p.name))
                write(arch, read(p))
                moved += 1
                if not mine:
                    p.unlink()
                    continue
            if mine:
                write_if_changed(p, inbox_header(plat, comp) if plat else "# 收件箱\n")
            elif comp is None:
                p.unlink()      # 挪进网盘以前不分电脑的老收件箱，空的就删（各家现在写 <AI>@<电脑>.md）
        report.append("收件箱清空，%d 份原样存进 归档/" % moved)
    # 7. 发给各家
    for name, res in push(lib, st, everyone=True):
        report.append("%s：%s" % (name, res))
    # 8. 整理记录 + 存一版
    msg = args.message or "整理"
    where = "｜在 %s" % st["computer"] if st.get("shared") and st.get("computer") else ""
    line = "## [%s] %s%s｜核心卡 %d 条 %d 字｜副本 %d 条｜目录 %d 行\n" % (
        now().strftime("%Y-%m-%d %H:%M"), msg, where, len(core_es), size, len(kept), n_lines)
    with open(str(lib / LOG), "a", encoding="utf-8") as f:
        f.write(("\n" if read(lib / LOG).strip() else "") + line)
    if git_commit(lib, "%s %s" % (today(), msg)):
        report.append("存了一版（git），改坏了能退回")
    say("✓ 整理完：")
    for r in report:
        say("  - " + r)


def similar(a, b):
    def grams(s):
        s = re.sub(r"\s+", "", s)
        return {s[i:i + 2] for i in range(len(s) - 1)}
    ga, gb = grams(a), grams(b)
    return len(ga & gb) / float(len(ga | gb) or 1)


PRIVATE_HINTS = ["住址", "家庭住址", "工资", "月薪", "年薪", "收入", "合同", "银行", "余额", "身份证",
                 "病历", "诊断", "私信", "账号后台", "粉丝数"]


def cmd_check(args):
    st = load_state()
    lib = lib_path(args, st)
    es = entries(lib)
    probs = []

    def add(kind, msg):
        probs.append((kind, msg))

    # 上限
    if (lib / CORE).exists():
        n = len(strip_comments(read(lib / CORE)))
        if n > CORE_LIMIT:
            add("上限", "核心卡 %d 字，超过 %d" % (n, CORE_LIMIT))
        if not core_identity_ok(lib):
            add("核心卡", "「我是谁」还没写")
        body, ces = render_rules(lib)
        cur = read(lib / CORE)
        if RULES_START in cur and body not in cur:
            add("核心卡", "规矩那段和条目对不上（有条目改过级别或一句话），整理一次就好")
    idx = read(lib / INDEX)
    if len(idx.splitlines()) > INDEX_LINES or len(idx) > INDEX_CHARS:
        add("上限", "目录 %d 行、%d 字，超过 %d 行或 %d 字：Claude 开工读不到后面" % (
            len(idx.splitlines()), len(idx), INDEX_LINES, INDEX_CHARS))
    admin = st.get("admin") or "claude"
    for key, info in st.get("connected", {}).items():
        plat = P.PLATFORMS[key]
        t = Path(info["target"])
        if st.get("shared") and info.get("mode") == "链接":
            ls = link_state(lib, st, key, info)
            if ls != "正常":
                add("接入", "%s 的开工文件%s：说「同步记忆库」（sync）修好" % (plat.name, {
                    "指错了": "链接指错了地方", "没了": "不见了", "缺库里那份": "指向的库里那份不见了",
                    "不是链接": "被换成了普通文件，读不到新卡了"}[ls]))
                continue
        if not t.exists():
            add("接入", "%s 的 %s 不见了（重新 connect 或 disconnect）" % (plat.name, show(t)))
            continue
        txt = read(t)
        if BLOCK_START not in txt:
            add("接入", "%s 的 %s 里记忆库那段被删了" % (plat.name, show(t)))
        elif info.get("mode") != "链接" and render_block(plat, lib, admin, inbox=inbox_stem(plat, st)) not in txt:
            add("接入", "%s 的 %s 里抄的那段比库里现在的旧：说「同步记忆库」（sync）换新" % (plat.name, show(t)))
        if plat.limit and plat.size(txt) > plat.limit:
            add("上限", "%s 的 %s 有 %d %s，超过 %d，后面会被截断" % (plat.name, show(t), plat.size(txt), plat.limit_unit, plat.limit))
    for f in (lib, lib / INBOX, lib / ARCHIVE):
        for copy, base in S.conflict_copies(f):
            rel = os.path.relpath(str(copy), str(lib))
            add("冲突副本", "%s 像是 %s 多出来的一份（网盘同步冲突，或者复制出来的），不当条目用：打开对一下，"
                         "要的内容并进 %s，再删掉它" % (rel, base, base))
    if st.get("shared"):
        shared_checks(lib, st, add)
    # 敏感信息
    files = [e.path for e in es] + sorted((lib / INBOX).glob("*.md")) + [lib / CORE, lib / INDEX]
    for f in files:
        if f.exists():
            hits = hub_guard.scan(read(f))
            if hits:
                add("敏感", "%s：%s" % (show(f), "、".join("第%d行%s %s" % (h[2], h[1], h[3]) for h in hits)))
    # 格式
    for e in es:
        miss = [k for k in ("name", "description") if not e.fm.get(k)]
        if miss:
            add("格式", "%s 缺 %s" % (e.path.name, "、".join(miss)))
        if "可见" not in e.fm or "级别" not in e.fm:
            add("格式", "%s 没写可见或级别（按 只给本机 / 常用 算）" % e.path.name)
        if e.visible == VIS_ALL:
            low = e.text.lower()
            hit = [w for w in PRIVATE_HINTS if w.lower() in low]
            if hit:
                add("隐私", "%s 标了全部可见，里面提到 %s，确认一下能不能给别家看" % (e.path.name, "、".join(hit[:5])))
    # 没有原话
    for e in es:
        if e.type == "feedback" and not re.search(r"[“\"「『].{2,}?[”\"」』]|原话", e.text):
            add("原话", "%s 是规矩，但没有用户的原话" % e.path.name)
    # 目录对不上
    linked = set(re.findall(r"\(([^()\s]+?\.md)\)", idx))
    for e in es:
        if e.path.name not in linked:
            add("目录", "%s 不在 MEMORY.md 里" % e.path.name)
    for name in sorted(linked):
        if not (lib / name).exists() and name not in SPECIAL:
            add("目录", "MEMORY.md 指向的 %s 不存在" % name)
    # 重复
    names = {}
    for e in es:
        names.setdefault(e.name, []).append(e.path.name)
    for n, fs in names.items():
        if len(fs) > 1:
            add("重复", "名字一样：%s" % "、".join(fs))
    for i in range(len(es)):
        for j in range(i + 1, len(es)):
            a, b = es[i], es[j]
            if a.type == b.type and a.line and b.line and similar(a.line, b.line) >= 0.6:
                add("重复", "%s 和 %s 说的可能是一件事" % (a.path.name, b.path.name))
    # 过时
    cutoff = now().timestamp() - args.stale_days * 86400
    for e in es:
        if e.type == "project" and e.path.stat().st_mtime < cutoff:
            add("过时", "%s 超过 %d 天没动，看看要不要挪进归档" % (e.path.name, args.stale_days))
    # 原话抽查
    if args.quotes:
        for msg in check_quotes(es, args.quotes, args.budget):
            add("原话", msg)
    # 输出
    if not probs:
        say("✓ 体检没发现问题（%d 条记忆）" % len(es))
        return
    kinds = ["敏感", "冲突副本", "网盘", "上限", "接入", "核心卡", "隐私", "格式", "目录", "重复", "收件箱", "原话", "过时"]
    say("体检：%d 条记忆，%d 处要看" % (len(es), len(probs)))
    for k in kinds:
        items = [m for kk, m in probs if kk == k]
        if items:
            say("\n【%s】%d 处" % (k, len(items)))
            for m in items[:args.max]:
                say("  - " + m)
            if len(items) > args.max:
                say("  - ……还有 %d 处（--max 调大能看全）" % (len(items) - args.max))


def shared_checks(lib, st, add):
    """库放网盘时多查的：冲突副本、还没下载的文件、库里有没有 .git、别的电脑上各家自己往开工文件里记的。"""
    lib = Path(lib)
    real = Path(os.path.realpath(str(lib)))
    if (real / ".git").exists():
        add("网盘", "网盘里的库有 .git：版本记录跟着网盘同步，两台电脑一起存版本会冲突。本机已经在 %s 存版本，"
                    "把库里的 .git 挪出网盘（比如挪进 ~/.ai-memory-hub/）" % show(st.get("git_dir") or STATE_DIR / LOCAL_GIT))
    if (lib / REG).is_dir():
        for f in sorted(d for d in (lib / REG).iterdir() if d.is_dir()):
            for copy, base in S.conflict_copies(f):
                rel = os.path.relpath(str(copy), str(lib))
                add("网盘", "%s 是 %s 的冲突副本：只是重算出来的，整理时就删了；里面有那家 AI 自己记的东西的会留着，"
                            "对一下、要的收进库，再删掉它" % (rel, base))
    stubs = sorted(p.name for p in lib.glob(".*.icloud"))
    if stubs:
        add("网盘", "%d 个文件还没从 iCloud 下载到这台电脑（比如 %s）：访达里右键库文件夹点「立即下载」，再选「保留下载」"
            % (len(stubs), stubs[0][1:-7]))
    for name, info in sorted(S.registry(lib).items()):
        for key in info.get("接上", {}):
            p = link_path(lib, name, key)
            if p.is_file():
                extra = [l for l in drop_block(read(p)).splitlines() if l.strip()]
                if extra:
                    add("收件箱", "%s 上的 %s 自己往开工文件里记了 %d 行（%s，在记忆库那段外面）：看看要不要整理进库"
                        % (name, P.PLATFORMS[key].name if key in P.PLATFORMS else key, len(extra),
                           os.path.relpath(str(p), str(lib))))



def chat_logs():
    """本机能对照的原始聊天记录（只读纯文本的；压缩过的跳过）。"""
    roots = [HOME / ".claude" / "projects", HOME / ".codex" / "sessions", HOME / ".workbuddy" / "projects"]
    files = []
    for r in roots:
        if r.exists():
            files += [p for p in r.rglob("*.jsonl") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def check_quotes(es, n, budget):
    """抽查：最近改过的 n 条规矩，原话能不能在聊天记录里找到。找不到不一定是错，可能是转述。"""
    import time
    picks = [e for e in sorted(es, key=lambda e: e.path.stat().st_mtime, reverse=True) if e.type == "feedback"][:n]
    needles = {}
    for e in picks:
        qs = re.findall(r"[“\"「]([^”\"」\n]{6,60})[”\"」]", e.text)
        for q in qs[:2]:
            key = re.sub(r"\s+", "", q)[:14]
            if len(key) >= 6:
                needles[key] = e
    if not needles:
        return []
    found = set()
    t0 = time.time()
    done = True
    for f in chat_logs():
        if time.time() - t0 > budget:
            done = False
            break
        try:
            data = f.read_bytes().decode("utf-8", "ignore")
        except OSError:
            continue
        flat = re.sub(r"\s+", "", data)
        for k in list(needles):
            if k not in found and k in flat:
                found.add(k)
        if len(found) == len(needles):
            break
    out = []
    for k, e in needles.items():
        if k not in found:
            out.append("%s 的原话「%s…」在本机聊天记录里没找到（可能是转述，对一下原文）" % (e.path.name, k))
    if not done:
        out.append("聊天记录太多，%d 秒没查完（--budget 调大）" % budget)
    return out


def cmd_connect(args):
    st = load_state()
    lib = lib_path(args, st)
    if not core_identity_ok(lib):
        die("核心卡的「我是谁」还没写。先写好，给用户看过、点头了再接。")
    size, _ = rebuild_core(lib)
    if size > CORE_LIMIT:
        die("核心卡 %d 字，超过 %d，先写短再接。" % (size, CORE_LIMIT))
    rebuild_replica(lib)
    if args.link_memory:
        mem = Path(os.path.abspath(os.path.expanduser(args.link_memory)))
        if not mem.resolve().is_dir():
            die("不是文件夹：%s（这一步什么都没改）" % show(mem))
    admin = st.get("admin") or "claude"
    for name in args.ai:
        plat = P.get(name)
        if not plat.installed():
            say("○ %s 没装，跳过" % plat.name)
            continue
        target = plat.target()
        info = st.setdefault("connected", {}).get(plat.key)
        bk = Backup("接入 %s 之前" % plat.name)
        item = backup_target(bk, target, lib)
        if not info:
            info = {"target": str(target), "backup": bk.id, "existed": item["existed"],
                    "original_sha": item["sha256"], "extra": []}
        if st.get("shared") and plat.style != "import":
            had_own = target.is_file() and bool(drop_block(read(target)).strip())
            mode, new = attach_inline_shared(plat, lib, st, bk, info, force_copy=args.copy)
            if mode == "链接":
                how = "开工文件换成链接，指向库里的 %s" % show(link_path(lib, st["computer"], plat.key))
            else:
                how = "抄进 %s（%s，没换成链接：别的电脑整理过以后，这台要 sync 一下才换新卡）" % (
                    show(target), "里面有你自己写的东西" if had_own else ("你让抄的" if args.copy else "这台电脑建不了文件链接"))
        else:
            old = read(target) if target.exists() else None
            new = put_block(old, render_block(plat, lib, admin, inbox=inbox_stem(plat, st)))
            write(target, new)
            st["connected"][plat.key] = info
            how = "写进 %s" % show(target)
        info["block_sha"] = sha(new)
        if plat.key != admin:
            ensure_inbox(lib, plat, st)
        size = plat.size(new)
        lim = "（%s %d / 上限 %d）" % (plat.limit_unit, size, plat.limit) if plat.limit else ""
        say("✓ %s：%s%s，原样备份在 %s" % (plat.name, how, lim, show(bk.dir)))
        if plat.limit and size > plat.limit:
            say("  ⚠ 超过上限，后面会被截断。把核心卡写短再整理。")
        if plat.key == "claude" and args.link_memory:
            link_claude_memory(lib, args.link_memory, bk, info, st)
        if plat.key == "workbuddy":
            workbuddy_profile(args, plat, bk, info)
        save_state(st)
    if st.get("shared"):
        this_reg(lib, st)
    git_commit(lib, "%s 接入 %s" % (today(), "、".join(args.ai)))


def sync_into_lib(lib, src_dir, st=None, since=None):
    """接上的那一刻，把 Claude 记忆文件夹里的东西补进库。
    单机库：正文以 Claude 的为准（库就是刚从它导进来的），库里定的分级留着。
    网盘里的共用库：库里已经有的条目不盖（库里那份可能是别的电脑刚整理过的新版），这台 Claude 记的
    另一版放进这台的收件箱，整理时由管理员对一下；库里没有的照常加进来。
    since：只看这个时间以后改过的（挪的那一瞬间补漏用）。"""
    st = st or {}
    n, differ = 0, []
    for f in sorted(Path(src_dir).glob("*.md")):
        if f.name == INDEX:
            continue
        if since is not None and f.stat().st_mtime < since:
            continue
        dst = Path(lib) / f.name
        if st.get("shared") and dst.exists():
            try:
                if strip_hub_fields(read(dst)) != strip_hub_fields(read(f)):
                    differ.append(f)
            except (OSError, UnicodeDecodeError):
                pass
            continue
        s, hits = import_entry_file(lib, f, {"可见": VIS_LOCAL, "级别": "常用"})
        n += s in ("新加", "更新")
        if hits:
            say("  ✗ 拦下 %s（里面有%s），没进库" % (f.name, "、".join(sorted(set(h[1] for h in hits)))))
    if differ:
        plat = P.PLATFORMS["claude"]
        box = Path(lib) / INBOX / (inbox_stem(plat, st) + ".md")
        if not box.exists():
            write(box, inbox_header(plat, st.get("computer")))
        chunks = []
        for f in differ:
            txt, _ = hub_guard.redact(read(f))
            quoted = "\n".join("> " + l if l.strip() else ">" for l in txt.strip().splitlines())
            chunks.append("\n## 导入｜%s｜Claude Code（%s）：记忆里的 %s 和库里的不一样（库里的没动，对一下要不要并进去）\n\n%s\n"
                          % (today(), st.get("computer"), f.name, quoted))
        with open(str(box), "a", encoding="utf-8") as fh:
            fh.write("".join(chunks))
        say("  ○ 这台 Claude 的记忆里有 %d 条和库里同名、内容不一样：库里的没盖，这台的那版放进了 %s，整理时对一下"
            % (len(differ), show(box)))
    merge_index(lib, Path(src_dir) / INDEX)
    return n


def merge_index(lib, src_index):
    """目录以库里的为准（管理员可能删过被拦下的、合并过行）；
    来源目录里有、库里也有这个文件、但库的目录还没提到的，补到库的目录末尾。"""
    dst = Path(lib) / INDEX
    if not Path(src_index).exists():
        return 0
    if not dst.exists():
        shutil.copy2(str(src_index), str(dst))
        return 1
    cur = read(dst)
    linked = set(re.findall(r"\(([^()\s]+?\.md)\)", cur))
    add = []
    for line in read(src_index).splitlines():
        names = re.findall(r"\(([^()\s]+?\.md)\)", line)
        if names and all((Path(lib) / n).exists() for n in names) and not any(n in linked for n in names):
            add.append(line)
            linked.update(names)
    if add:
        write(dst, cur.rstrip("\n") + "\n" + "\n".join(add) + "\n")
    return len(add)


def link_claude_memory(lib, mem, bk, info, st=None):
    mem = Path(os.path.abspath(os.path.expanduser(mem)))
    real = mem.resolve()
    if real == Path(lib).resolve():
        say("  Claude 记忆文件夹已经指向库了")
        return
    if not real.is_dir():
        die("不是文件夹：%s" % show(mem))
    t0 = time.time() - 1
    n = sync_into_lib(lib, real, st)
    item = bk.save(real, move_dir=True)       # 原文件夹整个挪进备份
    try:
        S.make_link(real, lib, is_dir=True)
    except OSError as e:
        shutil.move(str(bk.dir / item["saved"]), str(real))  # 放回去
        die("建链接失败（%s）。这一步没做，原文件夹放回去了。" % e)
    late = sync_into_lib(lib, bk.dir / item["saved"], st, since=t0)   # 挪的那一瞬间别的会话刚写进去的
    info.setdefault("extra", []).append({"type": "memory-link", "path": str(real), "backup_slot": item["saved"]})
    say("  ✓ Claude 记忆文件夹 %s → 现在指向 %s（先同步了 %d 条%s，原文件夹在备份里）" % (
        show(real), show(lib), n, "，补了 %d 条" % late if late else ""))
    if str(mem) != str(real):
        say("    （你给的 %s 是链接，实际改的是它指向的 %s）" % (show(mem), show(real)))


def workbuddy_profile(args, plat, bk, info):
    """可选：把 USER.md 里空着的姓名、称呼、职业填上；结束入门问卷（BOOTSTRAP.md 挪进备份）。"""
    udir = P.workbuddy_user_dir()
    if any([args.user_name, args.call_me, args.occupation]):
        p = udir / "USER.md"
        if p.exists():
            backup_target(bk, p)
            txt = read(p)
            for label, val in (("Name", args.user_name), ("What to call them", args.call_me), ("Occupation", args.occupation)):
                if val:
                    txt, k = re.subn(r"^(\s*-\s*\*\*%s:\*\*)[ \t]*$" % re.escape(label), r"\1 " + val.replace("\\", "\\\\"), txt, flags=re.M)
            write(p, txt)
            info.setdefault("extra", []).append({"type": "file", "path": str(p), "sha": sha(txt)})
            say("  ✓ WorkBuddy 的 USER.md 填上了称呼（原样备份了）")
    if args.agent_name:
        p = udir / "IDENTITY.md"
        if p.exists():
            backup_target(bk, p)
            txt = read(p)
            txt = re.sub(r"^(\s*-\s*\*\*Name:\*\*)[ \t]*\n\s*_\(pick something you like\)_", r"\1 " + args.agent_name, txt, flags=re.M)
            write(p, txt)
            info.setdefault("extra", []).append({"type": "file", "path": str(p), "sha": sha(txt)})
    if args.finish_onboarding:
        p = udir / "BOOTSTRAP.md"
        if p.exists():
            bk.save(p)
            p.unlink()
            info.setdefault("extra", []).append({"type": "removed", "path": str(p)})
            say("  ✓ WorkBuddy 的入门问卷 BOOTSTRAP.md 挪进了备份（它不会再追问你叫什么）")


def cmd_disconnect(args):
    st = load_state()
    keys = list(st.get("connected", {})) if args.ai == ["all"] else [P.get(a).key for a in args.ai]
    lib = lib_path(args, st, must_exist=False)
    for key in keys:
        info = st.get("connected", {}).get(key)
        plat = P.PLATFORMS[key]
        if not info:
            say("○ %s 本来就没接" % plat.name)
            continue
        man = load_manifest(info["backup"])
        if args.exact:
            sid, msgs = restore_backup(info["backup"])
            for m in msgs:
                say("  " + m)
            say("✓ %s 按接入前的备份原样恢复了（恢复前的样子另存在备份 %s）" % (plat.name, sid))
        else:
            safety = Backup("断开 %s 之前" % plat.name)
            t = Path(info["target"])
            linked = info.get("mode") == "链接" and S.is_link(t)
            if t.exists() or linked:
                backup_target(safety, t, lib)
                rest = drop_block(read(t)) if t.exists() else ""
                if linked:
                    S.remove_link(t)      # 先拿掉链接，免得下面写进库里那份
                if not rest.strip() and not info.get("existed"):
                    if t.exists():
                        t.unlink()
                    say("  删掉 %s（接上前没有这个文件）" % show(t))
                else:
                    write(t, rest)
                    same = info.get("original_sha") and sha(rest) == info["original_sha"]
                    say("  %s：拿掉了记忆库那一段%s" % (show(t), "，和接上前一模一样" if same else "，别的内容接上后改过，留着没动"))
            for ex in info.get("extra", []):
                if ex["type"] == "memory-link":
                    unlink_claude_memory(lib, ex, info["backup"], safety)
                elif ex["type"] == "file":
                    p = Path(ex["path"])
                    if p.exists() and sha(read(p)) == ex["sha"]:
                        safety.save(p)
                        restore_backup(info["backup"], only_targets={str(p)})
                        say("  %s 恢复成接上前的样子" % show(p))
                    else:
                        say("  %s 接上后又改过，没动它" % show(p))
                elif ex["type"] == "removed":
                    p = Path(ex["path"])
                    if not p.exists():
                        restore_backup(info["backup"], only_targets={str(p)})
                        say("  %s 放回去了" % show(p))
            say("✓ %s 断开了（断开前的样子存在备份 %s）" % (plat.name, safety.id))
        del st["connected"][key]
        save_state(st)
        if st.get("shared") and st.get("computer") and (lib / INDEX).exists():
            lp = link_path(lib, st["computer"], key)
            if lp.is_file():
                extra = [l for l in drop_block(read(lp)).splitlines() if l.strip()]
                if extra and args.exact:      # 不按原样退时这些行已经写回开工文件了；按原样退就收进收件箱，不丢
                    box = ensure_inbox(lib, plat, st)
                    with open(str(box), "a", encoding="utf-8") as fh:
                        fh.write("\n## 导入｜%s｜%s：断开前它自己往开工文件里记的\n\n%s\n"
                                 % (today(), plat.name, "\n".join("> " + l for l in extra)))
                    say("  它自己往开工文件里记的 %d 行收进了 %s" % (len(extra), show(box)))
                Backup("断开 %s：删库里那份之前" % plat.name).save(lp)
                lp.unlink()
            box = lib / INBOX / (inbox_stem(plat, st) + ".md")
            if box.is_file() and not re.sub(r"\A#.*\n", "", strip_comments(read(box))).strip():
                box.unlink()    # 这台电脑这家的收件箱是空的，一起拿掉
            this_reg(lib, st)


def unlink_claude_memory(lib, ex, bid, safety):
    real = Path(ex["path"])
    if not S.is_link(real):
        say("  %s 已经不是链接了，没动" % show(real))
        return
    safety.save(real)
    S.remove_link(real)
    real.mkdir()
    n = 0
    for f in Path(lib).glob("*.md"):
        if f.name in (CORE, README, LOG):
            continue
        shutil.copy2(str(f), str(real / f.name))
        n += 1
    say("  Claude 记忆文件夹 %s 变回普通文件夹，放进了库里现在的 %d 个文件（接上以后新记的也在）；"
        "要原样退回接上前的文件夹，用 disconnect claude --exact" % (show(real), n))



# ───────────────────────── 口令：挪进网盘、另一台电脑接上、同步 ─────────────────────────

def copy_tree(src, dst):
    ign = shutil.ignore_patterns(".git", "*.hubtmp", ".DS_Store")
    shutil.copytree(str(src), str(dst), symlinks=True, ignore=ign, dirs_exist_ok=True)


def tree_files(root):
    """root 下所有文件（不含 .git、.DS_Store、*.hubtmp）：{相对路径: 路径}。"""
    out = {}
    root = Path(root)
    for dp, dns, fns in os.walk(str(root)):
        dns[:] = [d for d in dns if d != ".git"]
        for f in fns:
            if f == ".DS_Store" or f.endswith(".hubtmp"):
                continue
            p = Path(dp) / f
            out[str(p.relative_to(root))] = p
    return out


def verify_copy(src, dst):
    a, b = tree_files(src), tree_files(dst)
    bad = []
    for r, p in a.items():
        q = b.get(r)
        if q is None or os.path.islink(str(p)) != os.path.islink(str(q)):
            bad.append(r)
        elif not os.path.islink(str(p)) and p.read_bytes() != q.read_bytes():
            bad.append(r)
    return bad


def copy_newer(src, dst, since):
    """挪的那一瞬间别的程序（比如 Claude 正在记东西）写进原文件夹的，补到新地方。返回补了几个。"""
    n = 0
    for r, p in tree_files(src).items():
        q = Path(dst) / r
        try:
            if os.path.islink(str(p)):
                continue
            if q.exists() and (p.stat().st_mtime < since or q.read_bytes() == p.read_bytes()):
                continue
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(p), str(q))
            n += 1
        except OSError:
            pass
    return n


def last_log(lib):
    p = Path(lib) / LOG
    log = [l for l in read(p).splitlines() if l.startswith("## [")] if p.is_file() else []
    return log[-1][3:] if log else None


def core_summary(lib):
    """核心卡的"我是谁"（一段）和规矩（一行一条），给另一台电脑接之前让用户认一下是同一张。"""
    p = Path(lib) / CORE
    if not p.is_file():
        return "", []
    txt = strip_comments(read(p))
    m = re.search(r"##\s*我是谁\s*\n(.*?)(?:\n##\s|\Z)", txt, re.S)
    who = " ".join(l.strip() for l in (m.group(1) if m else "").splitlines() if l.strip())
    if PLACEHOLDER in who:
        who = ""
    rules = []
    if RULES_START in read(p):
        block = read(p).split(RULES_START, 1)[1].split(RULES_END, 1)[0]
        rules = [l.strip() for l in block.splitlines() if l.strip().startswith("- ")]
    return who, rules


def plat_names(keys):
    return "、".join(P.PLATFORMS[k].name for k in keys if k in P.PLATFORMS)


def describe_lib(label, p, status):
    p = Path(p)
    if status == "没下载":
        say("● %s：%s（网盘里有，还没下载到这台电脑）" % (label, show(p)))
        return
    es = entries(p)
    core = len(strip_comments(read(p / CORE))) if (p / CORE).exists() else 0
    say("● %s：%s" % (label, show(p)))
    say("    %d 条记忆，核心卡 %d 字" % (len(es), core))
    who, rules = core_summary(p)
    if who:
        say("    核心卡·我是谁：%s" % who)
    if rules:
        say("    核心卡·规矩（共 %d 条，前 %d 条）：" % (len(rules), min(5, len(rules))))
        for r_ in rules[:5]:
            say("      %s" % r_)
    log = last_log(p)
    if log:
        say("    上次整理：%s" % log)
    for n, r in sorted(S.registry(p).items()):
        say("    登记过的电脑：%s（%s）" % (n, plat_names(r.get("接上", {})) or "还没接哪家"))


def say_cloud_advice(roots):
    """装了的网盘里，还不能直接用的（同步没开、只有 Windows 版有同步、用不了），各说一句怎么办。"""
    adv = S.cloud_advice(roots)
    if adv:
        say("装了的其他网盘：")
        for name, verdict, how in adv:
            say("  %s：%s。%s" % (name, verdict, how))


def cmd_find(args):
    roots = S.cloud_roots()
    if not roots:
        say("这台电脑上没找到网盘文件夹（认得：iCloud 云盘、坚果云、百度网盘同步空间、OneDrive、Dropbox、Google 云端硬盘、Box）。")
        say("库放在别的同步文件夹里的话，用 join --from <路径>。")
        say_cloud_advice(roots)
        return
    say("网盘文件夹：%s" % "、".join("%s（%s）" % (l, show(r)) for l, r in roots))
    libs = S.find_libs(roots=roots)
    if not libs:
        say("里面没找到记忆库（往下找了 3 层）。刚装的网盘可能还在同步，等一会儿再找。")
        say_cloud_advice(roots)
        return
    for label, p, status in libs:
        describe_lib(label, p, status)
    st = load_state()
    if st.get("shared"):
        say("这台电脑已经接着：%s（叫「%s」）" % (st.get("lib_real"), st.get("computer")))


def cmd_move(args):
    st = load_state()
    lib = lib_path(args, st)
    if st.get("shared"):
        die("库已经在网盘里了：%s → %s。" % (show(lib), st.get("lib_real")))
    if S.is_link(lib):
        die("%s 是指向 %s 的链接，不是普通文件夹。要挪，把它指向的那个文件夹给我：move <网盘文件夹> --lib <那个文件夹>。"
            "（这一步什么都没改）" % (show(lib), S.link_target(lib)))
    parent = Path(os.path.abspath(os.path.expanduser(args.to)))
    if not parent.is_dir():
        die("没有这个文件夹：%s（这一步什么都没改）" % args.to)
    label, _ = S.cloud_of(parent)
    if not label and not args.force:
        say_cloud_advice(None)
        die("%s 不在认得的网盘文件夹里（iCloud 云盘、坚果云、百度网盘同步空间、OneDrive、Dropbox、Google 云端硬盘……）。"
            "确定它会同步到另一台电脑，加 --force 再来。（这一步什么都没改）" % show(parent))
    real_lib = lib.resolve()
    if parent.resolve() == real_lib or real_lib in parent.resolve().parents:
        die("不能挪进库自己里面。")
    dest = parent / lib.name
    if dest.exists():
        if S.looks_like_lib(dest):
            die("%s 里已经有一个记忆库了（可能是另一台电脑放的）。这台电脑要用它：join --from \"%s\"。"
                "（这一步什么都没改）" % (show(parent), dest))
        if any(dest.iterdir()):
            die("%s 已经有东西了，换个地方。（这一步什么都没改）" % show(dest))
    name = S.safe_name(args.name) or "电脑1"
    bk = Backup("把记忆库挪进%s之前" % (label or show(parent)))
    bk.save(STATE_FILE)
    t0 = time.time() - 1
    created = not dest.exists()
    copy_tree(lib, dest)
    bad = verify_copy(lib, dest)
    if bad:
        if created:
            shutil.rmtree(str(dest), ignore_errors=True)
        else:                       # 原来就有的空文件夹：只清掉刚复制进去的
            for child in list(dest.iterdir()):
                shutil.rmtree(str(child), ignore_errors=True) if child.is_dir() and not S.is_link(child) else child.unlink()
        die("复制到网盘后有 %d 个文件对不上（比如 %s），网盘里复制的那份删了，原库没动。" % (len(bad), bad[0]))
    item = bk.save(lib, move_dir=True)           # 原文件夹（连同 .git）整个挪进备份
    saved = bk.dir / item["saved"]
    try:
        S.make_link(lib, dest, is_dir=True)
    except OSError as e:
        if not os.path.lexists(str(lib)):
            shutil.move(str(saved), str(lib))
            die("在 %s 建链接失败（%s）。原库放回去了；网盘里多了一份 %s，可以删掉。" % (show(lib), e, show(dest)))
        die("在 %s 建链接失败（%s），那里又被别的程序建了东西。原库在 %s，网盘里那份在 %s。"
            % (show(lib), e, show(saved), show(dest)))
    late = copy_newer(saved, dest, t0)
    st.update({"shared": True, "lib": str(lib), "lib_real": str(dest), "computer": name,
               "computer_id": st.get("computer_id") or uuid.uuid4().hex[:8]})
    st["admin"] = st.get("admin") or "claude"
    st.setdefault("connected", {})
    gd = init_local_git(lib, st, src_git=saved / ".git")
    save_state(st)
    results = share_connected(lib, st, bk)
    git_commit(lib, "%s 挪进%s" % (today(), label or "网盘"))
    say("✓ 记忆库挪进了%s：%s" % (label or "网盘", show(dest)))
    say("  %s 现在是指向它的链接，各家看到的路径没变" % show(lib))
    say("  这台电脑在库里叫「%s」" % name)
    say("  版本记录（git）留在本机 %s，没放网盘%s" % (show(gd), "，以前存的版本都在" if (saved / ".git").is_dir() else "") if gd else "  没装 git，不存版本")
    if late:
        say("  挪的那一下有 %d 个文件刚被改过，已经补过去了" % late)
    for n, r in results:
        say("  %s：%s" % (n, r))
    say("  原来的库整个留在备份 %s；要退回：restore %s" % (bk.id, bk.id))
    say("  另一台电脑：装上这个 skill，说「接上我网盘里的记忆库」。")


def cmd_join(args):
    st = load_state()
    if args.src:
        src = Path(os.path.abspath(os.path.expanduser(args.src)))
        status = S.looks_like_lib(src)
        if not status:
            die("%s 不像记忆库（里面要有 核心卡.md 和 MEMORY.md）。" % show(src))
        label, _ = S.cloud_of(src)
    else:
        libs = S.find_libs()
        if not libs:
            roots = S.cloud_roots()
            say_cloud_advice(roots)
            die("这台电脑的网盘文件夹里没找到记忆库。%s网盘刚装、还在同步的话，等它同步完再来；库放在别处，用 --from 指给我。" % (
                ("找过：%s。" % "、".join("%s（%s）" % (l, show(r)) for l, r in roots)) if roots
                else "这台电脑上没找到网盘文件夹（iCloud 云盘、坚果云、百度网盘同步空间、OneDrive、Dropbox、Google 云端硬盘）。"))
        if len(libs) > 1:
            say("找到 %d 个记忆库，用哪个？" % len(libs))
            for l, pth, stt in libs:
                say("  %s：%s%s" % (l, pth, "（还没下载到这台电脑）" if stt == "没下载" else ""))
            die("用 --from <路径> 指定一个。")
        label, src, status = libs[0]
    if status == "没下载":
        die("%s 里有库，但还没下载到这台电脑。在访达里右键这个文件夹点「立即下载」（有「保留下载」也选上），下完再来。" % show(src))
    addr = Path(os.path.abspath(os.path.expanduser(args.lib))) if args.lib else HOME / DEFAULT_NAME
    if st.get("shared") and st.get("lib_real") and not same_path(os.path.realpath(st["lib_real"]), os.path.realpath(str(src))):
        die("这台电脑已经接着另一个网盘里的库了：%s。" % st["lib_real"])
    if args.lib and not S.is_link(addr) and same_path(os.path.realpath(str(addr)), os.path.realpath(str(src))):
        die("网盘里的库用 --from 指；--lib 是这台电脑上放链接的地方（默认 ~/%s）。（这一步什么都没改）" % DEFAULT_NAME)
    old_lib = st.get("lib")
    if not st.get("shared") and old_lib and S.looks_like_lib(old_lib) \
            and not same_path(os.path.realpath(old_lib), os.path.realpath(str(src))):
        die("这台电脑已经有一个自己的库 %s（%d 条）。要并进网盘那个：先 disconnect all，把它改个名（比如 AI记忆库_本机），"
            "再 join，然后 import claude --from <改名后的库> 把条目并进去。（这一步什么都没改）" % (show(old_lib), len(entries(old_lib))))
    cur = S.link_target(addr)
    if cur is not None:
        if not same_path(os.path.realpath(str(addr)), os.path.realpath(str(src))):
            die("%s 已经指向别处（%s）。（这一步什么都没改）" % (show(addr), cur))
    elif os.path.lexists(str(addr)):
        if S.looks_like_lib(addr):
            die("这台电脑已经有一个自己的库 %s（%d 条）。要并进网盘那个：先 disconnect all，把它改个名（比如 AI记忆库_本机），"
                "再 join，然后 import claude --from <改名后的库> 把条目并进去。（这一步什么都没改）" % (show(addr), len(entries(addr))))
        die("%s 已经有别的东西了。用 --lib 换个地方放链接。（这一步什么都没改）" % show(addr))
    reg = S.registry(src)
    my_id = st.get("computer_id") or uuid.uuid4().hex[:8]
    if args.name:
        name = S.safe_name(args.name)
    else:
        mine = [n for n, r in reg.items() if r.get("编号") == my_id]
        name = mine[0] if mine else S.next_name(src)
    if not name:
        die("电脑名只能用字母、数字、汉字。")
    same = [n for n in reg if n.casefold() == name.casefold()]     # Mac、Windows 上文件夹名不分大小写
    if same and reg[same[0]].get("编号") != my_id:
        die("网盘里已经有一台电脑叫「%s」了，换个名字（--name 笔记本）。（这一步什么都没改）" % same[0])
    if same:
        name = same[0]
    old_names = [n for n, r in reg.items() if r.get("编号") == my_id and n.casefold() != name.casefold()]
    if old_names and st.get("connected"):
        die("这台电脑在库里已经叫「%s」，还接着 %s。要改名，先 disconnect all，再用新名字 join。（这一步什么都没改）"
            % (old_names[0], plat_names(st["connected"])))
    for n in old_names:              # 改名：这台以前的登记（一家都没接着）拿掉
        shutil.rmtree(str(Path(src) / REG / n), ignore_errors=True)
    bk = Backup("这台电脑接上网盘里的记忆库之前")
    bk.save(STATE_FILE)
    if cur is None:
        bk.save(addr)
        S.make_link(addr, src, is_dir=True)
    st.update({"shared": True, "lib": str(addr), "lib_real": str(src), "computer": name, "computer_id": my_id})
    st.setdefault("connected", {})
    if not st.get("admin"):
        inst = [p.key for p in P.PLATFORMS.values() if p.installed()]
        st["admin"] = "claude" if "claude" in inst else ("codex" if "codex" in inst else (inst[0] if inst else "claude"))
    tz_note = None
    if not st.get("tz"):
        tzs = {r.get("时区") for r in reg.values() if r.get("时区")}
        if len(tzs) == 1:
            st["tz"] = tz_note = tzs.pop()
    if shutil.which("git") and not st.get("git_dir"):
        init_local_git(addr, st)
    save_state(st)
    this_reg(addr, st)
    git_commit(addr, "%s %s 接上网盘里的库" % (today(), name))
    es = entries(addr)
    say("✓ 这台电脑接上了%s里的记忆库：%s" % (label or "网盘", show(src)))
    say("  %s → 网盘里那个文件夹；这台电脑在库里叫「%s」" % (show(addr), name))
    say("  库里 %d 条记忆，核心卡 %d 字" % (len(es), len(strip_comments(read(addr / CORE))) if (addr / CORE).exists() else 0))
    log = last_log(addr)
    if log:
        say("  上次整理：%s" % log)
    for n, r in sorted(reg.items()):
        if n != name:
            say("  别的电脑：%s（%s）" % (n, plat_names(r.get("接上", {})) or "还没接哪家"))
    if tz_note:
        say("  整理记录的时区跟别的电脑一样：%s" % tz_note)
    inst = [p for p in P.PLATFORMS.values() if p.installed()]
    say("  这台电脑装了：%s" % ("、".join(p.name for p in inst) or "一家都没找到"))
    say("  管理员：%s" % P.PLATFORMS[st["admin"]].name)
    say("  下一步：用户点头后 connect 这几家（改文件之前都先备份）。")


def cmd_sync(args):
    st = load_state()
    lib = lib_path(args, st)
    if not st.get("connected"):
        say("这台电脑还没接任何一家。")
        return
    res = push(lib, st)
    admin = st.get("admin") or "claude"
    for key in st["connected"]:
        if key != admin:
            ensure_inbox(lib, P.PLATFORMS[key], st)
    say("✓ 同步完（%s）：" % ("这台电脑「%s」" % st["computer"] if st.get("shared") else "这台电脑"))
    for n, r in res:
        say("  - %s：%s" % (n, r))


def cmd_backups(args):
    if not BACKUP_DIR.exists():
        say("还没有备份。")
        return
    for d in sorted(BACKUP_DIR.iterdir()):
        mp = d / "manifest.json"
        if mp.exists():
            m = json.loads(read(mp))
            say("%s  %s  %d 项" % (m["id"], m["reason"], len(m["items"])))
            for it in m["items"]:
                say("    %s%s" % (show(it["target"]), "" if it["existed"] else "（当时没有）"))


def cmd_restore(args):
    man = load_manifest(args.backup)
    st_item = next((it for it in man["items"] if it["target"] == str(STATE_FILE) and it.get("saved")), None)
    if st_item and not args.force:
        try:
            then = set(json.loads(read(BACKUP_DIR / args.backup / st_item["saved"])).get("connected", {}))
        except (OSError, ValueError):
            then = None
        later = sorted(set(load_state().get("connected", {})) - then) if then is not None else []
        if later:
            die("这个备份做完以后又接了 %s；直接退回，它的开工文件会指向不存在的地方。先 disconnect %s，再 restore。"
                "（这一步什么都没改；硬要退加 --force）" % (plat_names(later), " ".join(later)))
    sid, msgs = restore_backup(args.backup)
    for m in msgs:
        say("  " + m)
    say("✓ 按备份 %s 恢复了。恢复前的样子另存在 %s，后悔了再 restore %s。" % (args.backup, sid, sid))
    st = load_state()
    man = load_manifest(args.backup)
    targets = {it["target"] for it in man["items"]}
    for key, info in list(st.get("connected", {}).items()):
        if info["target"] in targets and info.get("backup") == args.backup:
            del st["connected"][key]
    save_state(st)


def cmd_guard(args):
    data = sys.stdin.read() if args.file == "-" else read(args.file)
    hits = hub_guard.scan(data)
    if not hits:
        say("✓ 没查到手机号、身份证号、银行卡号、密钥、密码、验证码")
        return
    for h in hits:
        say("第 %d 行  %s  %s" % (h[2], h[1], h[3]))
    sys.exit(2)


def cmd_status(args):
    st = load_state()
    lib = lib_path(args, st)
    es = entries(lib)
    by = lambda f: {k: sum(1 for e in es if f(e) == k) for k in sorted({f(e) for e in es})}
    say("记忆库：%s，%d 条" % (show(lib), len(es)))
    say("  类型：%s" % "、".join("%s %d" % kv for kv in by(lambda e: e.type).items()))
    say("  可见：%s" % "、".join("%s %d" % kv for kv in by(lambda e: e.visible).items()))
    say("  级别：%s" % "、".join("%s %d" % kv for kv in by(lambda e: e.level).items()))
    if (lib / CORE).exists():
        say("  核心卡：%d 字（上限 %d）" % (len(strip_comments(read(lib / CORE))), CORE_LIMIT))
    idx = read(lib / INDEX)
    say("  目录：%d 行、%d 字" % (len(idx.splitlines()), len(idx)))
    say("  管理员：%s" % P.PLATFORMS.get(st.get("admin") or "claude").name)
    if st.get("shared"):
        label, _ = S.cloud_of(lib)
        say("  放在%s里：%s（这台电脑叫「%s」）" % (label or "网盘", show(os.path.realpath(str(lib))), st.get("computer")))
        if st.get("git_dir"):
            say("  版本记录：%s（本机，不放网盘）" % show(st["git_dir"]))
        for n, r in sorted(S.registry(lib).items()):
            say("  电脑：%s%s（%s）" % (n, "＝这台" if n == st.get("computer") else "",
                                    plat_names(r.get("接上", {})) or "还没接哪家"))
    for key, info in st.get("connected", {}).items():
        how = "（链接到库里那份）" if info.get("mode") == "链接" else ""
        say("  已接：%s → %s%s" % (P.PLATFORMS[key].name, show(info["target"]), how))
    log = [l for l in read(lib / LOG).splitlines() if l.startswith("## [")] if (lib / LOG).exists() else []
    if log:
        say("  上次整理：%s" % log[-1][3:])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="memhub.py", description="AI 跨平台记忆库")
    ap.add_argument("--lib", help="记忆库位置，默认 ~/AI记忆库")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--lib", default=argparse.SUPPRESS, help="记忆库位置（写在口令前后都行）")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("detect", parents=[common]).set_defaults(fn=cmd_detect)
    s = sub.add_parser("init", parents=[common])
    s.add_argument("--admin", help="管理员 AI（默认 claude）")
    s.add_argument("--shared", action="store_true", help="库放的文件夹会同步到别的电脑（认不出是网盘时加）")
    s.add_argument("--name", help="库放网盘时，这台电脑叫什么（默认 电脑1）")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("import", parents=[common])
    s.add_argument("ai")
    s.add_argument("--from", dest="src", help="Claude 的记忆文件夹（~/.claude/projects/<项目>/memory）")
    s.set_defaults(fn=cmd_import)
    sub.add_parser("inbox", parents=[common]).set_defaults(fn=cmd_inbox)
    s = sub.add_parser("set", parents=[common])
    s.add_argument("entry")
    s.add_argument("pairs", nargs="+")
    s.set_defaults(fn=cmd_set)
    s = sub.add_parser("build", parents=[common])
    s.add_argument("-m", "--message")
    s.add_argument("--clear-inbox", action="store_true")
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("check", parents=[common])
    s.add_argument("--quotes", type=int, default=0, help="抽查几条规矩的原话")
    s.add_argument("--budget", type=int, default=120, help="查原话最多花几秒")
    s.add_argument("--stale-days", type=int, default=45)
    s.add_argument("--max", type=int, default=30)
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("connect", parents=[common])
    s.add_argument("ai", nargs="+")
    s.add_argument("--link-memory", help="把这个 Claude 记忆文件夹换成指向库的链接")
    s.add_argument("--user-name", help="WorkBuddy USER.md 的 Name（只填空着的）")
    s.add_argument("--call-me", help="WorkBuddy USER.md 的 What to call them")
    s.add_argument("--occupation", help="WorkBuddy USER.md 的 Occupation")
    s.add_argument("--agent-name", help="WorkBuddy IDENTITY.md 里它自己的名字（只填空着的）")
    s.add_argument("--finish-onboarding", action="store_true", help="WorkBuddy：BOOTSTRAP.md 挪进备份")
    s.add_argument("--copy", action="store_true", help="库放网盘时也照旧把核心卡抄进去，不换成链接")
    s.set_defaults(fn=cmd_connect)
    s = sub.add_parser("disconnect", parents=[common])
    s.add_argument("ai", nargs="+")
    s.add_argument("--exact", action="store_true", help="按接入前的备份原样恢复")
    s.set_defaults(fn=cmd_disconnect)
    sub.add_parser("backups", parents=[common]).set_defaults(fn=cmd_backups)
    s = sub.add_parser("restore", parents=[common])
    s.add_argument("backup")
    s.add_argument("--force", action="store_true", help="备份以后又接了别家也照退")
    s.set_defaults(fn=cmd_restore)
    s = sub.add_parser("guard", parents=[common])
    s.add_argument("file")
    s.set_defaults(fn=cmd_guard)
    sub.add_parser("status", parents=[common]).set_defaults(fn=cmd_status)
    sub.add_parser("find", parents=[common]).set_defaults(fn=cmd_find)
    s = sub.add_parser("move", parents=[common])
    s.add_argument("to", help="网盘里放库的文件夹（库会放在它下面，名字不变）")
    s.add_argument("--name", help="这台电脑叫什么（默认 电脑1）")
    s.add_argument("--force", action="store_true", help="认不出是网盘也照挪")
    s.set_defaults(fn=cmd_move)
    s = sub.add_parser("join", parents=[common])
    s.add_argument("--from", dest="src", help="网盘里那个库的路径（不给就自己找）")
    s.add_argument("--name", help="这台电脑叫什么（默认 电脑2、电脑3……）")
    s.set_defaults(fn=cmd_join)
    sub.add_parser("sync", parents=[common]).set_defaults(fn=cmd_sync)

    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return
    args.fn(args)


if __name__ == "__main__":
    main()
