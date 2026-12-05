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
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hub_guard  # noqa: E402
import hub_platforms as P  # noqa: E402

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

CORE = "核心卡.md"
INDEX = "MEMORY.md"
README = "读我.md"
LOG = "整理记录.md"
SPECIAL = {CORE, INDEX, README, LOG}
INBOX, ARCHIVE, REPLICA = "收件箱", "归档", "副本"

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
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".hubtmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(p))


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
    lib = Path(os.path.expanduser(cand))
    if must_exist and not (lib / INDEX).exists():
        die("没找到记忆库 %s（里面要有 MEMORY.md）。先跑 init。" % show(lib))
    return lib


def git(lib, *a):
    if not shutil.which("git"):
        return None
    try:
        return subprocess.run(["git", "-c", "user.name=AI记忆库", "-c", "user.email=ai-memory-hub@localhost",
                               "-c", "core.quotepath=false"] + list(a),
                              cwd=str(lib), capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None


def git_commit(lib, msg):
    """存一版。存之前先拦一遍：收件箱里的敏感信息打码；条目、核心卡、目录里要是有，这次不存，免得进了版本记录。"""
    if not (lib / ".git").exists():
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
    for p in sorted(Path(lib).glob("*.md")):
        if p.name in SPECIAL or p.name.startswith("."):
            continue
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
        if os.path.islink(str(target)):
            item.update(existed=True, type="symlink", link_to=os.readlink(str(target)))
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


def load_manifest(bid):
    p = BACKUP_DIR / bid / "manifest.json"
    if not p.exists():
        die("没有这个备份：%s。用 backups 看有哪些。" % bid)
    return json.loads(read(p))


def restore_item(bid, item):
    target = Path(item["target"])
    src = BACKUP_DIR / bid / item["saved"] if item.get("saved") else None
    if os.path.islink(str(target)) or target.is_file():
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
        os.symlink(item["link_to"], str(target))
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
    write(p, txt)
    return len(strip_comments(txt)), es


def core_text(lib):
    """给各家的核心卡正文：去掉注释和空行堆。"""
    txt = strip_comments(read(Path(lib) / CORE))
    return re.sub(r"\n{3,}", "\n\n", txt).strip()


def rebuild_replica(lib):
    rep = Path(lib) / REPLICA
    if rep.exists():
        shutil.rmtree(str(rep))
    rep.mkdir()
    kept, blocked = [], []
    for e in entries(lib):
        if e.visible != VIS_ALL:
            continue
        hits = hub_guard.scan(e.text)
        if hits:
            blocked.append((e, hits))
            continue
        shutil.copy2(str(e.path), str(rep / e.path.name))
        kept.append(e)
    lines = ["# 副本目录", "",
             "<!-- 整理时自动生成，只放「可见: 全部」的条目。别在这里改，改库里的原文件。 -->", ""]
    for e in kept:
        desc = (e.fm.get("description") or e.line).replace("\n", " ")
        lines.append("- [%s](%s) — %s" % (e.name, e.path.name, desc))
    write(rep / "目录.md", "\n".join(lines) + "\n")
    return kept, blocked


def display_lib(lib):
    s = str(lib)
    return "~" + s[len(str(HOME)):] if s.startswith(str(HOME) + os.sep) else s


def render_block(plat, lib, admin):
    L = display_lib(lib)
    if plat.style == "import":
        if plat.key == admin:
            body = ("## AI 跨平台记忆库\n@%s/%s\n\n上面是用户的核心卡，所有项目都适用。完整的库在 %s"
                    "（目录 MEMORY.md、说明 读我.md）。你是这个库的管理员：用户说「整理记忆库」「体检记忆库」"
                    "「把记忆库从某家断开」时，用 ai-memory-hub 技能。" % (L, CORE, L))
        else:
            body = ("## AI 跨平台记忆库\n@%s/%s\n\n细节在 %s/%s/目录.md，用到哪条再打开哪条；库里副本以外的文件别翻。"
                    "用户让你长期记住的，追加一行到 %s/%s/%s.md（格式见 %s/%s），不改库里别的文件。"
                    % (L, CORE, L, REPLICA, L, INBOX, plat.inbox, L, README))
    else:
        body = core_text(lib) + "\n\n" + (
            "## 记忆库怎么用\n"
            "- 上面这张卡来自用户电脑上的「AI 跨平台记忆库」（%s）。更多细节看 %s/%s/目录.md，用到哪条再打开哪条；"
            "库里副本以外的文件不是给你看的，别翻。\n"
            "- 用户让你长期记住的规矩、你核实过的做法，只往 %s/%s/%s.md 末尾追加一行：\n"
            "  `- 年-月-日｜%s｜原话：\"……\"｜要记：……｜类型：规矩`\n"
            "  不改库里别的文件。\n"
            "- 密码、密钥、验证码、手机号、身份证号一律不记。"
        ) % (L, L, REPLICA, L, INBOX, plat.inbox, plat.name)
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


def cmd_init(args):
    st = load_state()
    lib = lib_path(args, st, must_exist=False)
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
    for p in P.PLATFORMS.values():
        if p.key != admin and p.installed():
            ensure_inbox(lib, p)
    gi = lib / ".gitignore"
    if not gi.exists():
        write(gi, ".DS_Store\n.obsidian/workspace*\n.obsidian/cache\n*.hubtmp\n")
    st["lib"], st["admin"] = str(lib), admin
    save_state(st)
    if shutil.which("git") and not (lib / ".git").exists():
        git(lib, "init", "-q")
        git_commit(lib, "建库")
        made.append(".git（每次整理存一版）")
    say("✓ 记忆库：%s" % show(lib))
    say("  新建：%s" % ("、".join(made) if made else "没有（都在了）"))
    say("  管理员：%s" % P.PLATFORMS[admin].name)


def ensure_inbox(lib, plat):
    p = Path(lib) / INBOX / (plat.inbox + ".md")
    if not p.exists():
        write(p, inbox_header(plat))
    return p


def inbox_header(plat):
    return ("# 收件箱 · %s\n\n"
            "<!-- %s 学到要长期记的，只往这个文件末尾追加，一条一行：\n"
            "- 2026-12-06｜%s｜原话：\"以后封面字不要超过 6 个\"｜要记：封面主字 ≤6 字｜类型：规矩\n"
            "整理记忆库时由管理员合并进库，然后清空。 -->\n" % (plat.name, plat.name, plat.name))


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


def push(lib, st, only=None):
    """把核心卡重新发给已接上的各家。返回 [(名字, 结果)]。"""
    out = []
    admin = st.get("admin") or "claude"
    for key, info in st.get("connected", {}).items():
        if only and key not in only:
            continue
        plat = P.PLATFORMS[key]
        target = Path(info["target"])
        old = read(target) if target.exists() else None
        new = put_block(old, render_block(plat, lib, admin))
        size = plat.size(new)
        warn = ""
        if plat.limit and size > plat.limit:
            warn = "（%s %d，超过上限 %d，会被截断）" % (plat.limit_unit, size, plat.limit)
        if old == new:
            out.append((plat.name, "没变" + warn))
            continue
        bk = Backup("整理时更新 %s 之前" % plat.name)
        bk.save(target)
        write(target, new)
        info["block_sha"] = sha(new)
        out.append((plat.name, "已更新 %s%s" % (show(target), warn)))
    save_state(st)
    return out


def cmd_build(args):
    st = load_state()
    lib = lib_path(args, st)
    report = []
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
            if body:
                arch = lib / ARCHIVE / ("收件箱_%s_%s" % (stamp(), p.name))
                write(arch, read(p))
                moved += 1
            plat = next((x for x in P.PLATFORMS.values() if x.inbox == p.stem), None)
            write(p, inbox_header(plat) if plat else "# 收件箱\n")
        report.append("收件箱清空，%d 份原样存进 归档/" % moved)
    # 7. 发给各家
    for name, res in push(lib, st):
        report.append("%s：%s" % (name, res))
    # 8. 整理记录 + 存一版
    msg = args.message or "整理"
    line = "## [%s] %s｜核心卡 %d 条 %d 字｜副本 %d 条｜目录 %d 行\n" % (
        now().strftime("%Y-%m-%d %H:%M"), msg, len(core_es), size, len(kept), n_lines)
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
    for key, info in st.get("connected", {}).items():
        plat = P.PLATFORMS[key]
        t = Path(info["target"])
        if not t.exists():
            add("接入", "%s 的 %s 不见了（重新 connect 或 disconnect）" % (plat.name, show(t)))
            continue
        txt = read(t)
        if BLOCK_START not in txt:
            add("接入", "%s 的 %s 里记忆库那段被删了" % (plat.name, show(t)))
        if plat.limit and plat.size(txt) > plat.limit:
            add("上限", "%s 的 %s 有 %d %s，超过 %d，后面会被截断" % (plat.name, show(t), plat.size(txt), plat.limit_unit, plat.limit))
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
    kinds = ["敏感", "上限", "接入", "核心卡", "隐私", "格式", "目录", "重复", "原话", "过时"]
    say("体检：%d 条记忆，%d 处要看" % (len(es), len(probs)))
    for k in kinds:
        items = [m for kk, m in probs if kk == k]
        if items:
            say("\n【%s】%d 处" % (k, len(items)))
            for m in items[:args.max]:
                say("  - " + m)
            if len(items) > args.max:
                say("  - ……还有 %d 处（--max 调大能看全）" % (len(items) - args.max))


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
        mem = Path(os.path.expanduser(args.link_memory))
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
        item = bk.save(target)
        old = read(target) if target.exists() else None
        new = put_block(old, render_block(plat, lib, admin))
        write(target, new)
        if not info:
            info = {"target": str(target), "backup": bk.id, "existed": item["existed"],
                    "original_sha": item["sha256"], "extra": []}
            st["connected"][plat.key] = info
        info["block_sha"] = sha(new)
        if plat.key != admin:
            ensure_inbox(lib, plat)
        size = plat.size(new)
        lim = "（%s %d / 上限 %d）" % (plat.limit_unit, size, plat.limit) if plat.limit else ""
        say("✓ %s：写进 %s%s，原样备份在 %s" % (plat.name, show(target), lim, show(bk.dir)))
        if plat.limit and size > plat.limit:
            say("  ⚠ 超过上限，后面会被截断。把核心卡写短再整理。")
        if plat.key == "claude" and args.link_memory:
            link_claude_memory(lib, args.link_memory, bk, info)
        if plat.key == "workbuddy":
            workbuddy_profile(args, plat, bk, info)
        save_state(st)
    git_commit(lib, "%s 接入 %s" % (today(), "、".join(args.ai)))


def sync_into_lib(lib, src_dir):
    """接上的那一刻，把 Claude 记忆文件夹里比库新的东西补进库（正文以 Claude 的为准，库里定的分级留着）。"""
    n = 0
    for f in sorted(Path(src_dir).glob("*.md")):
        dst = Path(lib) / f.name
        if f.name == INDEX:
            continue

        s, hits = import_entry_file(lib, f, {"可见": VIS_LOCAL, "级别": "常用"})
        n += s in ("新加", "更新")
        if hits:
            say("  ✗ 拦下 %s（里面有%s），没进库" % (f.name, "、".join(sorted(set(h[1] for h in hits)))))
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


def link_claude_memory(lib, mem, bk, info):
    mem = Path(os.path.expanduser(mem))
    real = mem.resolve()
    if real == Path(lib).resolve():
        say("  Claude 记忆文件夹已经指向库了")
        return
    if not real.is_dir():
        die("不是文件夹：%s" % show(mem))
    n = sync_into_lib(lib, real)
    item = bk.save(real, move_dir=True)       # 原文件夹整个挪进备份
    try:
        os.symlink(str(lib), str(real), target_is_directory=True)
    except OSError as e:
        shutil.move(str(bk.dir / item["saved"]), str(real))  # 放回去
        die("建链接失败（%s）。Windows 要开「开发者模式」或用管理员身份运行；这一步没做，原文件夹没动。" % e)
    late = sync_into_lib(lib, bk.dir / item["saved"])   # 挪的那一瞬间别的会话刚写进去的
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
            bk.save(p)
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
            bk.save(p)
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
            if t.exists():
                safety.save(t)
                rest = drop_block(read(t))
                if not rest.strip() and not info.get("existed"):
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


def unlink_claude_memory(lib, ex, bid, safety):
    real = Path(ex["path"])
    if not os.path.islink(str(real)):
        say("  %s 已经不是链接了，没动" % show(real))
        return
    safety.save(real)
    real.unlink()
    real.mkdir()
    n = 0
    for f in Path(lib).glob("*.md"):
        if f.name in (CORE, README, LOG):
            continue
        shutil.copy2(str(f), str(real / f.name))
        n += 1
    say("  Claude 记忆文件夹 %s 变回普通文件夹，放进了库里现在的 %d 个文件（接上以后新记的也在）；"
        "要原样退回接上前的文件夹，用 disconnect claude --exact" % (show(real), n))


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
    for key, info in st.get("connected", {}).items():
        say("  已接：%s → %s" % (P.PLATFORMS[key].name, show(info["target"])))
    log = [l for l in read(lib / LOG).splitlines() if l.startswith("## [")] if (lib / LOG).exists() else []
    if log:
        say("  上次整理：%s" % log[-1][3:])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="memhub.py", description="AI 跨平台记忆库")
    ap.add_argument("--lib", help="记忆库位置，默认 ~/AI记忆库")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("detect").set_defaults(fn=cmd_detect)
    s = sub.add_parser("init")
    s.add_argument("--admin", help="管理员 AI（默认 claude）")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("import")
    s.add_argument("ai")
    s.add_argument("--from", dest="src", help="Claude 的记忆文件夹（~/.claude/projects/<项目>/memory）")
    s.set_defaults(fn=cmd_import)
    sub.add_parser("inbox").set_defaults(fn=cmd_inbox)
    s = sub.add_parser("set")
    s.add_argument("entry")
    s.add_argument("pairs", nargs="+")
    s.set_defaults(fn=cmd_set)
    s = sub.add_parser("build")
    s.add_argument("-m", "--message")
    s.add_argument("--clear-inbox", action="store_true")
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("check")
    s.add_argument("--quotes", type=int, default=0, help="抽查几条规矩的原话")
    s.add_argument("--budget", type=int, default=120, help="查原话最多花几秒")
    s.add_argument("--stale-days", type=int, default=45)
    s.add_argument("--max", type=int, default=30)
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("connect")
    s.add_argument("ai", nargs="+")
    s.add_argument("--link-memory", help="把这个 Claude 记忆文件夹换成指向库的链接")
    s.add_argument("--user-name", help="WorkBuddy USER.md 的 Name（只填空着的）")
    s.add_argument("--call-me", help="WorkBuddy USER.md 的 What to call them")
    s.add_argument("--occupation", help="WorkBuddy USER.md 的 Occupation")
    s.add_argument("--agent-name", help="WorkBuddy IDENTITY.md 里它自己的名字（只填空着的）")
    s.add_argument("--finish-onboarding", action="store_true", help="WorkBuddy：BOOTSTRAP.md 挪进备份")
    s.set_defaults(fn=cmd_connect)
    s = sub.add_parser("disconnect")
    s.add_argument("ai", nargs="+")
    s.add_argument("--exact", action="store_true", help="按接入前的备份原样恢复")
    s.set_defaults(fn=cmd_disconnect)
    sub.add_parser("backups").set_defaults(fn=cmd_backups)
    s = sub.add_parser("restore")
    s.add_argument("backup")
    s.set_defaults(fn=cmd_restore)
    s = sub.add_parser("guard")
    s.add_argument("file")
    s.set_defaults(fn=cmd_guard)
    sub.add_parser("status").set_defaults(fn=cmd_status)

    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return
    args.fn(args)


if __name__ == "__main__":
    main()
