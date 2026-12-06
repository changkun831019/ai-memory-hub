#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""两台电脑共用一个库：在本机用假主目录模拟，测一遍。不碰你真的主目录。

  python3 tests/two_computers_test.py          跑完删掉临时文件夹
  python3 tests/two_computers_test.py --keep   留着临时文件夹，好打开看

模拟：电脑 A、电脑 B 各一个假主目录，两边的"iCloud 云盘"都链接到同一个文件夹（＝网盘同步好了）。
顺序：A 建库、接上三家 → A 把库挪进网盘 → B 接上网盘里的库、接上四家 → A 整理（改一条规矩、加一条）→
B 那几家读到新卡 → A、B 各往收件箱写一条 → A 整理，两条都进库 → 冲突副本、链接被换掉、断开、退回。
另外 D 测"新库直接建在网盘里"。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MEMHUB = HERE.parent / "scripts" / "memhub.py"
KEEP = "--keep" in sys.argv

ROOT = Path(tempfile.mkdtemp(prefix="memhub-2pc-"))
CLOUD = ROOT / "网盘"                 # 假的 iCloud 云盘（两台电脑共用）
A, B = ROOT / "A", ROOT / "B"
RESULTS = []
LOG = []


def ok(cond, msg):
    RESULTS.append((bool(cond), msg))
    print(("  ✓ " if cond else "  ✗ ") + msg)
    return cond


def run(home, *args, expect=0, cwd=None):
    env = {"HOME": str(home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "LANG": "zh_CN.UTF-8", "AI_MEMORY_HUB_TZ": "Asia/Shanghai"}
    r = subprocess.run([sys.executable, str(MEMHUB)] + [str(a) for a in args], cwd=str(cwd or home),
                       env=env, capture_output=True, text=True, encoding="utf-8")
    out = r.stdout + r.stderr
    LOG.append("$ [%s] memhub %s\n%s" % (Path(home).name, " ".join(str(a) for a in args), out))
    if expect is not None and r.returncode != expect:
        print(out)
        raise SystemExit("命令失败：memhub %s（%d）" % (" ".join(map(str, args)), r.returncode))
    return out


def w(p, text):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def r(p):
    return Path(p).read_text(encoding="utf-8")


def icloud(home):
    return home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"


def entry(name, typ, desc, body):
    return "---\nname: %s\ndescription: %s\ntype: %s\n---\n\n%s\n" % (name, desc, typ, body)


USER_TMPL = """# USER.md - About Your Human

_Learn about the person you're helping. Update this as you go._

- **Name:**
- **What to call them:**
- **Occupation:**
"""
IDENTITY_TMPL = """# IDENTITY.md - Who Am I?

- **Name:**
  _(pick something you like)_
"""
BOOTSTRAP_TMPL = "# BOOTSTRAP.md\n\n_Fill this in_: ask the user what to call them.\n"


def fake_computer(home, codex_text=None, claude_entries=None):
    (home / ".claude" / "projects").mkdir(parents=True)
    mem = home / ".claude" / "projects" / "-Users-me-proj" / "memory"
    mem.mkdir(parents=True)
    idx = ["# Memory Index", ""]
    for name, typ, desc, body in (claude_entries or []):
        w(mem / (name + ".md"), entry(name, typ, desc, body))
        idx.append("- [%s](%s.md) — %s" % (name, name, desc))
    w(mem / "MEMORY.md", "\n".join(idx) + "\n")
    wb = home / ".workbuddy" / "user-test-personal"
    w(wb / "USER.md", USER_TMPL)
    w(wb / "IDENTITY.md", IDENTITY_TMPL)
    w(wb / "BOOTSTRAP.md", BOOTSTRAP_TMPL)
    (home / ".dsh").mkdir(parents=True)
    if codex_text is not None:
        w(home / ".codex" / "AGENTS.md", codex_text)
    icloud(home).parent.mkdir(parents=True, exist_ok=True)
    os.symlink(str(CLOUD), str(icloud(home)), target_is_directory=True)
    return mem


def block_inbox(home, text):
    """从那家开工文件里那一段，读出它该往哪个收件箱追加（照它看到的原话办）。"""
    m = re.search(r"(~/AI记忆库/收件箱/[^\s（）]+?\.md)", text)
    return Path(m.group(1).replace("~", str(home), 1)) if m else None


def main():
    CLOUD.mkdir(parents=True)
    print("临时文件夹：%s" % ROOT)

    # ── 1. A：照旧在本机建库、接上三家 ──
    print("\n1. 电脑 A：本机建库，接上 Claude、WorkBuddy、DeepSeek Harness（和以前一样）")
    mem_a = fake_computer(A, claude_entries=[
        ("feedback-subtitles", "feedback", "底部字幕去标点、一条 4–13 字",
         '原话（11-09）："字幕不要标点 一条别太长"'),
        ("feedback-loudness", "feedback", "成片响度 -11 LUFS",
         '原话（11-20）："太小声了"'),
        ("project-film", "project", "记忆库片做到哪", "台词 v4 定了"),
    ])
    run(A, "init")
    run(A, "import", "claude", "--from", mem_a)
    core = A / "AI记忆库" / "核心卡.md"
    w(core, r(core).replace("（在这里写两三句：名字、希望 AI 怎么称呼你、你主要用 AI 做什么。只写愿意让所有 AI 都知道的。）",
                            "我是测试用户，叫我小测。我用 AI 做视频。"))
    run(A, "set", "feedback-subtitles", "可见=全部", "级别=核心", "一句话=底部字幕不要标点，一条 4 到 13 个字", "核心分组=字幕和声音")
    run(A, "set", "feedback-loudness", "可见=全部", "级别=核心", "一句话=成片响度交 −11 LUFS", "核心分组=字幕和声音")
    run(A, "build", "-m", "建库")
    run(A, "connect", "claude", "--link-memory", mem_a)
    run(A, "connect", "workbuddy", "dsh", "--user-name", "小测", "--call-me", "小测",
        "--agent-name", "WorkBuddy", "--finish-onboarding")
    wb_a = A / ".workbuddy" / "user-test-personal" / "MEMORY.md"
    dsh_a = A / ".dsh" / "AGENTS.md"
    ok(wb_a.is_file() and not wb_a.is_symlink() and "−11 LUFS" in r(wb_a), "A 的 WorkBuddy：核心卡抄进去了（本机库，照旧是抄）")
    ok((A / "AI记忆库" / ".git").is_dir(), "A 的版本记录在库里（本机库，照旧）")
    ok((A / "AI记忆库" / "收件箱" / "workbuddy.md").is_file(), "A 的收件箱照旧叫 workbuddy.md")

    # ── 2. A：挪进网盘 ──
    print("\n2. 电脑 A：把库挪进网盘（iCloud 云盘）")
    n_commits_before = len(subprocess.run(["git", "-C", str(A / "AI记忆库"), "log", "--oneline"],
                                          capture_output=True, text=True).stdout.splitlines())
    out = run(A, "move", icloud(A), "--name", "家里")
    print("    " + out.strip().replace("\n", "\n    "))
    lib_cloud = CLOUD / "AI记忆库"
    ok(lib_cloud.is_dir() and (lib_cloud / "核心卡.md").is_file(), "库到了网盘里")
    ok((A / "AI记忆库").is_symlink() and os.path.realpath(A / "AI记忆库") == os.path.realpath(lib_cloud),
       "A 的 ~/AI记忆库 变成指向网盘的链接")
    ok(not (lib_cloud / ".git").exists(), "网盘里没有 .git")
    st_a = json.loads(r(A / ".ai-memory-hub" / "state.json"))
    gd = Path(st_a["git_dir"])
    logs = subprocess.run(["git", "--git-dir", str(gd), "log", "--oneline"], capture_output=True, text=True).stdout.splitlines()
    ok(gd.is_dir() and str(gd).startswith(str(A)) and len(logs) == n_commits_before + 1,
       "版本记录留在 A 本机（%s），以前的 %d 版都在，又存了一版" % (gd.name, n_commits_before))
    ok(wb_a.is_symlink() and "接入/家里/workbuddy.md" in os.readlink(wb_a), "A 的 WorkBuddy 开工文件换成链接 → 接入/家里/workbuddy.md")
    ok(dsh_a.is_symlink() and "−11 LUFS" in r(dsh_a), "A 的 DSH 开工文件换成链接，读得到核心卡")
    ok(os.path.realpath(mem_a) == os.path.realpath(lib_cloud), "A 的 Claude 记忆文件夹顺着链接指到网盘里的库")
    ok((lib_cloud / "接入" / "家里" / "本机.json").is_file(), "网盘里登记了「家里」这台电脑")

    # ── 3. B：接上网盘里的库 ──
    print("\n3. 电脑 B：说「接上我网盘里的记忆库」")
    codex_own = "# 我自己的 Codex 规矩\n\n- 回答用中文。\n"
    mem_b = fake_computer(B, codex_text=codex_own)
    out = run(B, "find")
    ok("AI记忆库" in out and "家里" in out, "B 在自己的网盘文件夹里找到了库，也看得到「家里」接了哪几家")
    out = run(B, "join", "--name", "笔记本")
    print("    " + out.strip().replace("\n", "\n    "))
    ok((B / "AI记忆库").is_symlink() and os.path.realpath(B / "AI记忆库") == os.path.realpath(lib_cloud),
       "B 的 ~/AI记忆库 指向网盘里同一个库")
    st_b = json.loads(r(B / ".ai-memory-hub" / "state.json"))
    ok(st_b.get("tz") == "Asia/Shanghai", "B 的整理记录时区跟 A 一样")
    run(B, "connect", "claude", "--link-memory", mem_b)
    run(B, "connect", "workbuddy", "dsh", "codex", "--user-name", "小测", "--call-me", "小测",
        "--agent-name", "WorkBuddy", "--finish-onboarding")
    wb_b = B / ".workbuddy" / "user-test-personal" / "MEMORY.md"
    dsh_b = B / ".dsh" / "AGENTS.md"
    codex_b = B / ".codex" / "AGENTS.md"
    ok("@~/AI记忆库/核心卡.md" in r(B / ".claude" / "CLAUDE.md"), "B 的 Claude：CLAUDE.md 引 ~/AI记忆库/核心卡.md（活的）")
    ok(wb_b.is_symlink() and dsh_b.is_symlink(), "B 的 WorkBuddy、DSH 开工文件都是指向库里 接入/笔记本/ 的链接")
    ok(not codex_b.is_symlink() and r(codex_b).startswith(codex_own) and "−11 LUFS" in r(codex_b),
       "B 的 Codex 里有用户自己写的，没换成链接：原内容不动，核心卡抄在后面")
    ok(len(list((B / ".ai-memory-hub" / "backups").iterdir())) >= 3, "B 改文件之前都备份了")
    ok(r(wb_b).count("−11 LUFS") == 1 and "收件箱/workbuddy@笔记本.md" in r(wb_b), "B 的 WorkBuddy 读到的卡里，收件箱写的是 workbuddy@笔记本.md")
    reg = json.loads(r(lib_cloud / "接入" / "笔记本" / "本机.json"))
    ok(set(reg["接上"]) == {"claude", "workbuddy", "dsh", "codex"} and reg["接上"]["codex"]["方式"] == "抄",
       "网盘里登记了「笔记本」：接了 4 家，Codex 是抄的")
    ok(not (lib_cloud / ".git").exists() and Path(json.loads(r(B / ".ai-memory-hub" / "state.json"))["git_dir"]).is_dir(),
       "B 的版本记录也在 B 本机，网盘里还是没有 .git")

    # ── 4. A 整理：改一条规矩、加一条 ──
    print("\n4. 电脑 A：整理（响度改成 −12 LUFS，新加一条核心规矩）")
    lib_a = A / "AI记忆库"
    w(lib_a / "feedback-first-line.md", entry("feedback-first-line", "feedback", "第一句 20 字内抓人",
                                               '原话（12-06）："开头不够抓人"'))
    w(lib_a / "MEMORY.md", r(lib_a / "MEMORY.md") + "- [feedback-first-line](feedback-first-line.md) — 第一句 20 字内抓人\n")
    run(A, "set", "feedback-loudness", "一句话=成片响度交 −12 LUFS")
    run(A, "set", "feedback-first-line", "可见=全部", "级别=核心", "一句话=第一句话 20 个字以内就要抓人", "核心分组=台词")
    out = run(A, "build", "-m", "改 1 加 1")
    print("    " + out.strip().replace("\n", "\n    "))
    # B 上什么都不跑，直接看 B 那几家开工读的
    ok("−12 LUFS" in r(wb_b) and "20 个字以内" in r(wb_b) and "−11" not in r(wb_b),
       "B 什么都没跑：B 的 WorkBuddy 开工读的已经是新卡")
    ok("−12 LUFS" in r(dsh_b) and "20 个字以内" in r(dsh_b), "B 的 DSH 开工读的也是新卡")
    ok("−12 LUFS" in r(B / "AI记忆库" / "核心卡.md"), "B 的 Claude 引的核心卡就是网盘里那张，也是新的")
    ok("−11 LUFS" in r(codex_b), "B 的 Codex 是抄的那份，还没换（要 B 跑一下 sync）")
    out = run(B, "check", expect=None)
    ok("Codex" in out and "sync" in out, "B 体检会提示：Codex 抄的那段旧了，说「同步记忆库」")
    out = run(B, "sync")
    ok("−12 LUFS" in r(codex_b) and r(codex_b).startswith(codex_own), "B 跑 sync 以后 Codex 也换成新卡，用户自己写的还在")
    ok("在 家里" in r(lib_cloud / "整理记录.md"), "整理记录写了是哪台电脑整理的")

    # ── 5. 两台电脑各往收件箱写一条，A 整理 ──
    print("\n5. A 的 WorkBuddy、B 的 DSH 各记一条，A 整理")
    box_a = block_inbox(A, r(wb_a))
    box_b = block_inbox(B, r(dsh_b))
    ok(box_a and box_a.name == "workbuddy@家里.md" and box_b and box_b.name == "deepseek@笔记本.md",
       "两家照开工文件里的话，各写各的收件箱：%s、%s" % (box_a and box_a.name, box_b and box_b.name))
    with open(str(box_a), "a", encoding="utf-8") as f:
        f.write('- 2026-12-06｜WorkBuddy｜原话："封面字别超过 6 个"｜要记：封面主字 ≤6 字｜类型：规矩\n')
    with open(str(box_b), "a", encoding="utf-8") as f:
        f.write('- 2026-12-06｜DeepSeek Harness｜原话："片头别铺垫"｜要记：片头不铺垫｜类型：规矩\n')
    out = run(A, "inbox")
    ok("封面字别超过 6 个" in out and "片头别铺垫" in out and "@笔记本" in out, "A 看收件箱：两台电脑的两条都在，看得出是哪台写的")
    # 管理员照 SKILL.md 口令三把两条整理成条目（这一步本来是 AI 做的，这里照样子写）
    w(lib_a / "feedback-cover-text.md", entry("feedback-cover-text", "feedback", "封面主字 ≤6 字",
                                               '原话（12-06，WorkBuddy 在家里记的）："封面字别超过 6 个"'))
    w(lib_a / "feedback-no-preamble.md", entry("feedback-no-preamble", "feedback", "片头不铺垫",
                                                '原话（12-06，DSH 在笔记本上记的）："片头别铺垫"'))
    w(lib_a / "MEMORY.md", r(lib_a / "MEMORY.md")
      + "- [feedback-cover-text](feedback-cover-text.md) — 封面主字 ≤6 字\n"
      + "- [feedback-no-preamble](feedback-no-preamble.md) — 片头不铺垫\n")
    out = run(A, "build", "-m", "加 2（收件箱 2 条：家里 1、笔记本 1）", "--clear-inbox")
    ok((lib_cloud / "feedback-cover-text.md").is_file() and (lib_cloud / "feedback-no-preamble.md").is_file(),
       "两条都进库了")
    arch = sorted(p.name for p in (lib_cloud / "归档").glob("收件箱_*"))
    ok(any("workbuddy@家里" in a for a in arch) and any("deepseek@笔记本" in a for a in arch), "两份收件箱原样存进了归档")
    ok("封面字别超过" not in r(box_a) and not box_b.exists(), "A 自己的收件箱清空；B 的收件箱存档后删掉（不去改别的电脑正在用的文件）")
    out = run(B, "check", expect=None)
    ok("✗" not in out and "接入" not in out, "B 体检：开工文件都正常")
    with open(str(box_b), "a", encoding="utf-8") as f:     # B 的 DSH 下次再记，文件自己会新建
        f.write('- 2026-12-07｜DeepSeek Harness｜原话："别用低音垫子"｜要记：铺底不用长音垫子｜类型：规矩\n')
    ok("别用低音垫子" in run(A, "inbox"), "B 下次再记，A 照样看得到")

    # ── 6. 网盘冲突副本 ──
    print("\n6. 两台电脑差不多同时改了同一个文件（网盘出冲突副本）")
    shutil.copy(str(lib_cloud / "MEMORY.md"), str(lib_cloud / "MEMORY 2.md"))
    shutil.copy(str(lib_cloud / "feedback-loudness.md"), str(lib_cloud / "feedback-loudness 2.md"))
    shutil.copy(str(lib_cloud / "接入" / "笔记本" / "dsh.md"), str(lib_cloud / "接入" / "笔记本" / "dsh 2.md"))
    wb_copy = lib_cloud / "接入" / "笔记本" / "workbuddy 2.md"
    w(wb_copy, r(lib_cloud / "接入" / "笔记本" / "workbuddy.md") + "\n- 它自己记的：周五不开会\n")
    out = run(A, "check", expect=None)
    ok("MEMORY 2.md" in out and "feedback-loudness 2.md" in out, "体检找出了冲突副本，让管理员对一下再删")
    run(A, "build", "-m", "体检")
    ok(r(lib_cloud / "核心卡.md").count("−12 LUFS") == 1, "冲突副本不会让核心卡里多出一条重复的")
    ok(not (lib_cloud / "接入" / "笔记本" / "dsh 2.md").exists(), "接入/ 里只是重算出来的冲突副本，整理时直接删")
    ok(wb_copy.exists(), "接入/ 里的冲突副本带着那家自己记的东西，不删，留给体检报")
    wb_copy.unlink()
    (lib_cloud / "MEMORY 2.md").unlink()
    (lib_cloud / "feedback-loudness 2.md").unlink()

    # ── 7. 开工文件的链接被换成普通文件 ──
    print("\n7. B 的 WorkBuddy 自己把开工文件整个重写了（链接变成普通文件）")
    txt = r(wb_b)
    wb_b.unlink()
    w(wb_b, txt + "\n- 用户说以后叫他小测老师\n")
    out = run(B, "check", expect=None)
    ok("WorkBuddy" in out and "普通文件" in out, "体检发现链接没了")
    out = run(B, "sync")
    ok(wb_b.is_symlink() and "叫他小测老师" in r(lib_cloud / "收件箱" / "workbuddy@笔记本.md"),
       "sync 接回链接，它自己写的那行收进了 B 的收件箱，没丢")

    # ── 8. B 断开 ──
    print("\n8. 电脑 B：断开全部")
    with open(str(lib_cloud / "接入" / "笔记本" / "workbuddy.md"), "a", encoding="utf-8") as f:
        f.write("\n- WorkBuddy 自己记的：周三下午不排活\n")
    run(B, "disconnect", "workbuddy", "--exact")
    ok("周三下午不排活" in r(lib_cloud / "收件箱" / "workbuddy@笔记本.md"),
       "按原样断开：WorkBuddy 自己往开工文件里记的那行收进了收件箱，没丢")
    run(B, "disconnect", "all")
    ok(not wb_b.exists() and not dsh_b.exists(), "B 的 WorkBuddy、DSH 开工文件拿掉了（接之前没有）")
    ok(r(codex_b) == codex_own, "B 的 Codex 恢复成用户原来写的，一字不差")
    ok(r(B / ".workbuddy" / "user-test-personal" / "USER.md") == USER_TMPL
       and (B / ".workbuddy" / "user-test-personal" / "BOOTSTRAP.md").is_file(), "B 的 WorkBuddy 名片、入门问卷恢复原样")
    ok(mem_b.is_dir() and not mem_b.is_symlink(), "B 的 Claude 记忆文件夹变回普通文件夹")
    reg = json.loads(r(lib_cloud / "接入" / "笔记本" / "本机.json"))
    ok(reg["接上"] == {} and not (lib_cloud / "接入" / "笔记本" / "dsh.md").exists(), "网盘里「笔记本」的登记清空了")
    ok(wb_a.is_symlink() and "−12 LUFS" in r(wb_a), "A 那边不受影响")

    # ── 9. A 后悔了：退回挪之前 ──
    print("\n9. 电脑 A：退回挪进网盘之前")
    bid = next(d.name for d in sorted((A / ".ai-memory-hub" / "backups").iterdir())
               if "挪进" in r(d / "manifest.json"))
    (A / ".codex").mkdir()
    run(A, "connect", "codex")
    out = run(A, "restore", bid, expect=1)
    ok("disconnect codex" in out and (A / "AI记忆库").is_symlink(), "挪进网盘以后又接了 Codex：先拦下，让先断开它，什么都不改")
    run(A, "disconnect", "codex")
    run(A, "restore", bid)
    ok((A / "AI记忆库").is_dir() and not (A / "AI记忆库").is_symlink() and (A / "AI记忆库" / ".git").is_dir(),
       "A 的 ~/AI记忆库 变回本机文件夹，版本记录也回去了")
    ok(not wb_a.is_symlink() and "−11 LUFS" in r(wb_a), "A 的 WorkBuddy 开工文件变回挪之前抄的那份")
    st_a = json.loads(r(A / ".ai-memory-hub" / "state.json"))
    ok(not st_a.get("shared"), "A 的状态退回本机库")

    # ── D：新库直接建在网盘里 ──
    print("\n10. 电脑 D：新库直接建在网盘里")
    D = ROOT / "D"
    cloud_d = ROOT / "网盘D"
    cloud_d.mkdir()
    (D / ".claude").mkdir(parents=True)
    (D / ".dsh").mkdir(parents=True)
    icloud(D).parent.mkdir(parents=True)
    os.symlink(str(cloud_d), str(icloud(D)), target_is_directory=True)
    out = run(D, "init", "--lib", icloud(D) / "AI记忆库", "--name", "办公室")
    ok((cloud_d / "AI记忆库" / "核心卡.md").is_file() and (D / "AI记忆库").is_symlink(), "库建在网盘里，~/AI记忆库 是链接")
    ok(not (cloud_d / "AI记忆库" / ".git").exists() and Path(json.loads(r(D / ".ai-memory-hub" / "state.json"))["git_dir"]).is_dir(),
       "版本记录在本机，网盘里没有 .git")
    ok((cloud_d / "AI记忆库" / "收件箱" / "deepseek@办公室.md").is_file(), "收件箱按电脑起名")

    # ── 11. 边角 ──
    print("\n11. 边角：没网盘、重名、重复接、挪进不认得的文件夹")
    E = ROOT / "E"
    (E / ".claude").mkdir(parents=True)
    out = run(E, "join", expect=1)
    ok("没找到网盘文件夹" in out and not (E / "AI记忆库").exists(), "没有网盘文件夹：说清楚找过哪，什么都不改")
    icloud(E).parent.mkdir(parents=True)
    os.symlink(str(CLOUD), str(icloud(E)), target_is_directory=True)
    out = run(E, "join", "--name", "笔记本", expect=1)
    ok("已经有一台电脑叫「笔记本」" in out and not (E / "AI记忆库").exists(), "名字和别的电脑重了：不接，让换个名字")
    run(E, "join", "--name", "出差")
    out = run(E, "join")
    ok("叫「出差」" in out, "同一台电脑再说一遍「接上」：认得自己，不会多登记一台")
    out = run(E, "status")
    ok("家里" in out and "笔记本" in out and "出差＝这台" in out, "status 看得到网盘里登记的三台电脑")
    F = ROOT / "F"
    (F / ".claude").mkdir(parents=True)
    run(F, "init")
    plain = ROOT / "普通文件夹"
    plain.mkdir()
    out = run(F, "move", plain, expect=1)
    ok("不在认得的网盘文件夹里" in out and (F / "AI记忆库").is_dir() and not (F / "AI记忆库").is_symlink()
       and not (plain / "AI记忆库").exists(), "挪进认不出的文件夹：先停下问（要加 --force），什么都不改")

    # ── 12. 单机也要稳：开工文件是用户自己的链接、冲突副本、已有别处的库、百度网盘同步空间 ──
    print("\n12. 单机：开工文件是用户自己的链接（dotfiles）、冲突副本；已有库的电脑不让接；认百度网盘同步空间")
    G = ROOT / "G"
    (G / ".claude").mkdir(parents=True)
    own = "# 我的 Codex 规矩（放在 dotfiles 仓库里）\n\n- 用中文回答。\n"
    w(G / "dotfiles" / "codex.md", own)
    (G / ".codex").mkdir(parents=True)
    os.symlink(str(G / "dotfiles" / "codex.md"), str(G / ".codex" / "AGENTS.md"))
    run(G, "init")
    core_g = G / "AI记忆库" / "核心卡.md"
    w(core_g, r(core_g).replace("（在这里写两三句：名字、希望 AI 怎么称呼你、你主要用 AI 做什么。只写愿意让所有 AI 都知道的。）",
                                "我是测试用户。"))
    run(G, "connect", "codex")
    agents_g = G / ".codex" / "AGENTS.md"
    ok(agents_g.is_symlink() and r(G / "dotfiles" / "codex.md").startswith(own) and "测试用户" in r(G / "dotfiles" / "codex.md"),
       "开工文件是用户自己的链接：链接留着，核心卡抄进它指向的文件")
    bid = next(d.name for d in sorted((G / ".ai-memory-hub" / "backups").iterdir()) if "接入 Codex" in r(d / "manifest.json"))
    man = json.loads(r(G / ".ai-memory-hub" / "backups" / bid / "manifest.json"))
    ok(any(i["type"] == "file" and i["target"].endswith("dotfiles/codex.md") for i in man["items"]),
       "备份里连它指向的那个文件的原样也存了")
    run(G, "disconnect", "codex")
    ok(agents_g.is_symlink() and r(G / "dotfiles" / "codex.md") == own, "断开：用户的 dotfiles 一字不差，链接还在")
    run(G, "connect", "codex")
    bid2 = sorted(d.name for d in (G / ".ai-memory-hub" / "backups").iterdir() if "接入 Codex" in r(d / "manifest.json"))[-1]
    run(G, "restore", bid2)
    ok(agents_g.is_symlink() and r(G / "dotfiles" / "codex.md") == own, "按备份恢复：dotfiles 也回到原样")
    shutil.copy(str(core_g), str(G / "AI记忆库" / "MEMORY 2.md"))
    out = run(G, "check", expect=None)
    ok("冲突副本" in out and "MEMORY 2.md" in out, "单机库里多出来的副本，体检也会报")
    H = ROOT / "H"
    (H / ".claude").mkdir(parents=True)
    run(H, "init", "--lib", H / "别处" / "AI记忆库")
    icloud(H).parent.mkdir(parents=True)
    os.symlink(str(CLOUD), str(icloud(H)), target_is_directory=True)
    out = run(H, "join", "--name", "办公室", expect=1)
    ok("已经有一个自己的库" in out and not (H / "AI记忆库").exists(), "库放在别处的电脑说「接上」：先停下，教它怎么并，什么都不改")
    I = ROOT / "I"
    (I / ".claude").mkdir(parents=True)
    (I / "BaiduSyncdisk").mkdir(parents=True)
    out = run(I, "init", "--lib", I / "BaiduSyncdisk" / "AI记忆库", "--name", "公司")
    ok((I / "AI记忆库").is_symlink() and "BaiduSyncdisk" in os.path.realpath(I / "AI记忆库"), "库建在百度网盘同步空间里，认得出是网盘")
    out = run(I, "find")
    ok("百度网盘同步空间" in out and "AI记忆库" in out, "find 认得百度网盘同步空间，找得到里面的库")

    # ── 13. 复查补的：别的电脑的旧记忆不盖库里的新版、冲突副本别认错、已有库别悄悄改、没权限别崩、相对路径、大小写 ──
    print("\n13. 第二台的旧 Claude 记忆、认错的冲突副本、已在网盘里的老库、没权限的文件夹、相对路径、名字大小写")
    J = ROOT / "J"
    mem_j = fake_computer(J, claude_entries=[
        ("feedback-loudness", "feedback", "成片响度 -11 LUFS（旧）", '原话（11-20）："太小声了"'),
        ("reference-new-tool", "reference", "新工具的用法", "这台电脑上记的新东西"),
    ])
    run(J, "join", "--name", "旧电脑")
    run(J, "connect", "claude", "--link-memory", mem_j)
    ok("−12 LUFS" in r(lib_cloud / "feedback-loudness.md") or "−12" in r(lib_cloud / "feedback-loudness.md"),
       "这台 Claude 记忆里的旧版没盖掉库里的新版")
    ok("成片响度 -11 LUFS（旧）" in r(lib_cloud / "收件箱" / "claude@旧电脑.md"), "旧版放进了这台的收件箱，整理时对一下")
    ok((lib_cloud / "reference-new-tool.md").is_file(), "库里没有的新条目照常加进来")
    sys.path.insert(0, str(MEMHUB.parent))
    import hub_share
    names = {"x.md", "x-merge-conflict.md", "x-12-2026.md", "x-冲突处理.md", "x 2.md", "x-冲突.md",
             "x-NSConflict.md", "x (冲突副本).md", "x (ck's conflicted copy 2026-12-06).md", "x-DESKTOP-AB12CD.md"}
    legit = [n for n in ("x-merge-conflict.md", "x-12-2026.md", "x-冲突处理.md") if hub_share.conflict_base(n, names)]
    copies = [n for n in ("x 2.md", "x-冲突.md", "x-NSConflict.md", "x (冲突副本).md",
                          "x (ck's conflicted copy 2026-12-06).md", "x-DESKTOP-AB12CD.md") if not hub_share.conflict_base(n, names)]
    ok(not legit and not copies, "冲突副本只认各家网盘真的命名（不把 x-12-2026.md 这种正常条目当副本）")
    K = ROOT / "K"
    (K / ".claude").mkdir(parents=True)
    (K / ".dsh").mkdir(parents=True)
    run(K, "init", "--lib", K / "老地方" / "AI记忆库")
    w(K / "老地方" / "AI记忆库" / "核心卡.md", r(K / "老地方" / "AI记忆库" / "核心卡.md").replace(
        "（在这里写两三句：名字、希望 AI 怎么称呼你、你主要用 AI 做什么。只写愿意让所有 AI 都知道的。）", "我是测试用户。"))
    run(K, "connect", "dsh")
    icloud(K).parent.mkdir(parents=True)
    os.symlink(str(K / "老地方"), str(icloud(K)), target_is_directory=True)
    out = run(K, "init")
    st_k = json.loads(r(K / ".ai-memory-hub" / "state.json"))
    ok(not st_k.get("shared") and not (K / "AI记忆库").exists() and "init --shared" in out,
       "老库本来就在网盘文件夹里：再跑 init 不会悄悄改成共用，只提示一句")
    run(K, "init", "--shared", "--name", "书房")
    st_k = json.loads(r(K / ".ai-memory-hub" / "state.json"))
    ok(st_k.get("shared") and (K / "AI记忆库").is_symlink() and not (K / "老地方" / "AI记忆库" / ".git").exists()
       and (K / ".dsh" / "AGENTS.md").is_symlink(),
       "明说 init --shared 才改：建链接、.git 挪出网盘（进备份）、DSH 改成链接")
    logs = subprocess.run(["git", "--git-dir", st_k["git_dir"], "log", "--oneline"], capture_output=True, text=True).stdout
    ok("建库" in logs and "改成两台电脑共用" in logs, "版本记录接着原来的历史在本机存")
    L = ROOT / "L"
    (L / ".claude").mkdir(parents=True)
    run(L, "init", "--lib", L / "暂放" / "AI记忆库")
    (L / "Dropbox").mkdir()
    shutil.move(str(L / "暂放" / "AI记忆库"), str(L / "Dropbox" / "AI记忆库"))
    os.symlink(str(L / "Dropbox" / "AI记忆库"), str(L / "AI记忆库"), target_is_directory=True)
    st_l = json.loads(r(L / ".ai-memory-hub" / "state.json"))
    st_l["lib"] = str(L / "AI记忆库")
    w(L / ".ai-memory-hub" / "state.json", json.dumps(st_l, ensure_ascii=False))
    run(L, "init")
    ok(not json.loads(r(L / ".ai-memory-hub" / "state.json")).get("shared"),
       "~/AI记忆库 是用户自己建的、指向 Dropbox 的链接：init 照旧能用，不报错、不改成共用")
    locked = CLOUD / "锁着的文件夹" / "里面"
    locked.mkdir(parents=True)
    os.chmod(str(locked.parent), 0)
    try:
        out_find = run(B, "find", expect=None)
        out_det = run(B, "detect", expect=None)
    finally:
        os.chmod(str(locked.parent), 0o755)
    ok("Traceback" not in out_find + out_det and "AI记忆库" in out_find, "网盘里有没权限的文件夹：find、detect 不崩，照样找到库")
    M = ROOT / "M"
    (M / ".claude").mkdir(parents=True)
    run(M, "init")
    icloud(M).parent.mkdir(parents=True)
    os.symlink(str(ROOT / "网盘M"), str(icloud(M)), target_is_directory=True)
    (ROOT / "网盘M").mkdir()
    run(M, "move", "Library/Mobile Documents/com~apple~CloudDocs", cwd=M)
    ok(os.path.isabs(os.readlink(M / "AI记忆库")) and (M / "AI记忆库" / "核心卡.md").is_file(),
       "move 给的是相对路径：链接照样是好的")
    N = ROOT / "N"
    (N / ".claude").mkdir(parents=True)
    icloud(N).parent.mkdir(parents=True)
    os.symlink(str(CLOUD), str(icloud(N)), target_is_directory=True)
    out = run(N, "join", "--name", "CHUCHAI", expect=None)
    out2 = run(N, "join", "--name", "chuchai", expect=None)
    O = ROOT / "O"
    (O / ".claude").mkdir(parents=True)
    icloud(O).parent.mkdir(parents=True)
    os.symlink(str(CLOUD), str(icloud(O)), target_is_directory=True)
    out3 = run(O, "join", "--name", "Chuchai", expect=1)
    ok("已经有一台电脑叫「CHUCHAI」" in out3 and "叫「CHUCHAI」" in out2,
       "电脑名不分大小写：同一台换个大小写还是它自己，别的电脑撞名就拦下")

    # ── 14. 粉丝说"把记忆库放进百度网盘"：认得装了百度网盘、同步没开时教怎么开，开了以后挪进去、另一台接上 ──
    print("\n14. 百度网盘：装了没开同步 → 教怎么开；开了 → 挪进同步空间；另一台电脑接上")
    Pp = ROOT / "P"
    (Pp / ".claude").mkdir(parents=True)
    for app in ("BaiduNetdisk.app", "Lark.app"):
        (Pp / "Applications" / app).mkdir(parents=True)
    out = run(Pp, "detect")
    ok("百度网盘：能用，但同步还没开" in out and "「开启同步」" in out and "BaiduSyncdisk" in out,
       "装了百度网盘、同步空间没开：detect 说清怎么开（同步空间 → 开启同步 → 选择同步目录）")
    ok("飞书：用不了" in out, "装了飞书：直说用不了（没有电脑上的同步文件夹）")
    run(Pp, "init")
    core_p = Pp / "AI记忆库" / "核心卡.md"
    w(core_p, r(core_p).replace("（在这里写两三句：名字、希望 AI 怎么称呼你、你主要用 AI 做什么。只写愿意让所有 AI 都知道的。）",
                                "我是测试粉丝。"))
    (Pp / "工作" / "BaiduSyncdisk").mkdir(parents=True)        # 粉丝把同步空间开在了 ~/工作 下面
    out = run(Pp, "detect")
    ok("百度网盘同步空间 ~/工作/BaiduSyncdisk" in out and "同步还没开" not in out,
       "开了同步空间（放在 ~/工作 下面）：认得出来，不再提示去开")
    out = run(Pp, "move", Pp / "工作" / "BaiduSyncdisk", "--name", "台式机")
    ok("挪进了百度网盘同步空间" in out and (Pp / "工作" / "BaiduSyncdisk" / "AI记忆库" / "核心卡.md").is_file(),
       "不用 --force，直接挪进百度网盘同步空间")
    Q = ROOT / "Q"
    (Q / ".claude").mkdir(parents=True)
    (Q / "Applications" / "BaiduNetdisk.app").mkdir(parents=True)
    os.symlink(str(Pp / "工作" / "BaiduSyncdisk"), str(Q / "BaiduSyncdisk"), target_is_directory=True)   # 同一个百度账号
    out = run(Q, "join", "--name", "笔记本")
    ok("百度网盘同步空间里的记忆库" in out and (Q / "AI记忆库" / "核心卡.md").is_file() and "测试粉丝" in r(Q / "AI记忆库" / "核心卡.md"),
       "另一台电脑说「接上我网盘里的记忆库」：在百度网盘同步空间里找到库，接上")

    passed = sum(1 for c, _ in RESULTS if c)
    print("\n结果：%d / %d 项通过" % (passed, len(RESULTS)))
    w(ROOT / "命令和输出.log", "\n".join(LOG))
    if KEEP:
        print("临时文件夹留着：%s（命令和输出在 命令和输出.log）" % ROOT)
    else:
        shutil.rmtree(str(ROOT), ignore_errors=True)
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit:
        w(ROOT / "命令和输出.log", "\n".join(LOG))
        print("出错了，临时文件夹留着：%s" % ROOT)
        raise
    sys.exit(code)
