# -*- coding: utf-8 -*-
"""五家 AI 各读哪个文件、上限多少、在 Mac 和 Windows 上放在哪。

只用 Python 自带的库。路径都从"用户主目录"算起，Mac 是 /Users/<你>，
Windows 是 C:\\Users\\<你>，所以同一套代码两边都能用。
Windows 的路径是照各家文档和 Mac 版推出来的，没在 Windows 上实测过。
"""
import os
import sys
from pathlib import Path

HOME = Path.home()
IS_WIN = os.name == "nt"
OS_NAME = "Windows" if IS_WIN else ("Mac" if sys.platform == "darwin" else "Linux")


def _env_dir(var, default):
    v = os.environ.get(var)
    return Path(v).expanduser() if v else default


def workbuddy_base():
    return HOME / ".workbuddy"


def workbuddy_user_dir():
    """WorkBuddy 5.12 起，用户级文件放在 ~/.workbuddy/user-<账号id>-personal/。
    有好几个（换过账号）时取最近用过的那个；一个都没有就退回 ~/.workbuddy/。"""
    base = workbuddy_base()
    try:
        cands = [p for p in base.glob("user-*-personal") if p.is_dir()]
    except OSError:
        cands = []
    if not cands:
        return base
    return max(cands, key=lambda p: p.stat().st_mtime)


def dsh_home():
    return _env_dir("DSH_HOME", HOME / ".dsh")


def codex_home():
    return _env_dir("CODEX_HOME", HOME / ".codex")


def _apps(*names):
    """Mac 上看 /Applications 里有没有这个 App；Windows 上看常见安装目录。"""
    found = []
    for n in names:
        if IS_WIN:
            roots = [r for r in (os.environ.get("LOCALAPPDATA"), os.environ.get("PROGRAMFILES")) if r]
            if any((Path(r) / "Programs" / n).exists() or (Path(r) / n).exists() for r in roots):
                found.append(n)
        else:
            if Path("/Applications/%s.app" % n).exists() or (HOME / "Applications" / ("%s.app" % n)).exists():
                found.append(n)
    return found


class Platform(object):
    def __init__(self, key, name, inbox, style, limit, limit_unit, note, verified_mac, verified_win):
        self.key = key              # 口令里用的名字
        self.name = name            # 给人看的名字
        self.inbox = inbox          # 收件箱文件名（不含 .md）
        self.style = style          # import＝写一行 @引用；inline＝把核心卡整段抄进去
        self.limit = limit          # 目标文件上限（None＝没有硬上限）
        self.limit_unit = limit_unit  # "字"（按字符数）或 "字节"
        self.note = note
        self.verified = {"Mac": verified_mac, "Windows": verified_win, "Linux": False}

    def target(self):
        raise NotImplementedError

    def detect_paths(self):
        raise NotImplementedError

    def installed(self):
        return any(Path(p).exists() for p in self.detect_paths()) or bool(self.apps())

    def apps(self):
        return []

    def import_sources(self):
        """这家已经记下的"关于你"，导入时读这些。"""
        return []

    def size(self, text):
        return len(text.encode("utf-8")) if self.limit_unit == "字节" else len(text)


class Claude(Platform):
    def target(self):
        return HOME / ".claude" / "CLAUDE.md"

    def detect_paths(self):
        return [HOME / ".claude"]

    def memory_dirs(self):
        """~/.claude/projects/<项目>/memory，按条数从多到少。链接指向同一个真文件夹的只算一次。"""
        root = HOME / ".claude" / "projects"
        out, seen = [], set()
        if not root.exists():
            return out
        for proj in sorted(root.iterdir()):
            mem = proj / "memory"
            try:
                if not mem.is_dir():
                    continue
                real = mem.resolve()
            except OSError:
                continue
            if real in seen:
                continue
            seen.add(real)
            n = len([f for f in real.glob("*.md") if f.name != "MEMORY.md"])
            if n or (real / "MEMORY.md").exists():
                out.append((mem, real, n))
        out.sort(key=lambda x: -x[2])
        return out

    def import_sources(self):
        return [self.target()]


class Codex(Platform):
    def target(self):
        return codex_home() / "AGENTS.md"

    def detect_paths(self):
        return [codex_home()]

    def import_sources(self):
        return [self.target()]


class Gemini(Platform):
    def target(self):
        return HOME / ".gemini" / "GEMINI.md"

    def detect_paths(self):
        return [HOME / ".gemini"]

    def import_sources(self):
        return [self.target()]


class WorkBuddy(Platform):
    def target(self):
        return workbuddy_user_dir() / "MEMORY.md"

    def detect_paths(self):
        return [workbuddy_base()]

    def apps(self):
        return _apps("WorkBuddy")

    def profile_mirrors(self):
        """云端画像在本机的镜像（只读：改了会被云端冲掉）。"""
        out = []
        for d in (workbuddy_base() / "memory", workbuddy_user_dir() / "memory"):
            if d.is_dir():
                out += sorted(d.glob("*_memory.md"))
        seen, uniq = set(), []
        for p in out:
            if p.resolve() not in seen:
                seen.add(p.resolve())
                uniq.append(p)
        return uniq

    def import_sources(self):
        u = workbuddy_user_dir()
        return self.profile_mirrors() + [u / "USER.md", u / "MEMORY.md"]


class DeepSeekHarness(Platform):
    def target(self):
        return dsh_home() / "AGENTS.md"

    def detect_paths(self):
        return [dsh_home()]

    def apps(self):
        return _apps("DeepSeek Harness")

    def import_sources(self):
        agents_home = _env_dir("DSH_AGENTS_HOME", HOME / ".agents")
        return [self.target(), agents_home / "AGENTS.md"]


PLATFORMS = {
    "claude": Claude(
        "claude", "Claude Code", "claude", "import", None, "字",
        "开工读用户级 ~/.claude/CLAUDE.md（所有项目都读），里面用 @路径 引核心卡；"
        "自己的记忆目录 MEMORY.md 开工只读前 200 行、25,000 字。",
        True, False),
    "codex": Codex(
        "codex", "Codex", "codex", "inline", 32768, "字节",
        "开工读 ~/.codex/AGENTS.md（设了 CODEX_HOME 就在那下面），和项目里的 AGENTS.md 合起来默认上限 32KB；"
        "不认 @引用，核心卡要整段抄进去。",
        False, False),
    "gemini": Gemini(
        "gemini", "Gemini 命令行", "gemini", "inline", None, "字",
        "开工读 ~/.gemini/GEMINI.md；它的\"记住\"功能也往这个文件末尾写。",
        False, False),
    "workbuddy": WorkBuddy(
        "workbuddy", "WorkBuddy", "workbuddy", "inline", 4000, "字",
        "5.12 起每次对话读 ~/.workbuddy/user-<账号id>-personal/MEMORY.md（所有项目通用），超过 4,000 字截断；"
        "云端画像（设置 → 记忆与进化 → 管理云端记忆）是另一套，本机只有镜像，改镜像会被冲掉。",
        True, False),
    "dsh": DeepSeekHarness(
        "dsh", "DeepSeek Harness", "deepseek", "inline", 65536, "字节",
        "每次会话先读全局 ~/.dsh/AGENTS.md，再读 ~/.agents/AGENTS.md，再读工作区里的 AGENTS.md / CLAUDE.md；"
        "全局这一串上限 64KB。",
        True, False),
}

ALIASES = {
    "claude": "claude", "claude code": "claude", "claudecode": "claude",
    "codex": "codex",
    "gemini": "gemini", "gemini cli": "gemini", "gemini命令行": "gemini",
    "workbuddy": "workbuddy", "wb": "workbuddy", "codebuddy": "workbuddy",
    "dsh": "dsh", "deepseek": "dsh", "deepseek harness": "dsh", "deepseekharness": "dsh", "大肥鱼": "dsh",
}


def get(name):
    key = ALIASES.get(name.strip().lower())
    if not key:
        raise SystemExit("不认识「%s」。能接的有：%s" % (name, "、".join(p.name for p in PLATFORMS.values())))
    return PLATFORMS[key]
