# 各家 AI 怎么接（依据和坑）

"本机实测"＝作者在自己的 Mac 上，翻过那个版本的程序代码或会话日志核对过。"按文档"＝照官方文档写的，作者没在本机试过。Windows 全部没实测。

## Claude Code（本机实测，2.1.332）

- **开工读**：用户级 `~/.claude/CLAUDE.md`，所有项目都读。里面可以写 `@路径` 引别的文件（支持 `~/` 开头），引进来的内容跟着一起读。
- **自己的记忆**：`~/.claude/projects/<项目>/memory/`。开工自动读里面的 `MEMORY.md`，只读前 **200 行、25,000 个字**（程序里按字数算，不是字节；官方文档写的 25KB 只对英文成立），哪个先到算哪个。超出的部分读不到。
- **怎么接**：
  - `~/.claude/CLAUDE.md` 里写一段：`@~/AI记忆库/核心卡.md`，加一句"你是管理员"。
  - 当管理员时，把那个项目的记忆文件夹换成指向 `~/AI记忆库` 的链接。Claude 照常记，记的就是库本身。
- **坑**：
  - 一个项目的文件夹名里有中文时，Claude 会把它换成一串横线（`-Users-me-01----`），几个项目名可能撞成一个；`detect` 列出的是每个记忆文件夹的真实位置。
  - 记忆文件夹本身可能已经是链接（搬过盘的）。`connect --link-memory` 会顺着链接找到真文件夹，改的是它。
  - 新版 Claude Code 在 auto 模式下会自己改记忆（比如发现目录超过 200 行，自己合并几行）。录屏、做实验前先备份 MEMORY.md。
  - Windows 建文件夹链接要开"开发者模式"或用管理员身份，未实测。

## Codex（按文档）

- **开工读**：`~/.codex/AGENTS.md`（设了 `CODEX_HOME` 就在那下面），再读项目里一层层的 AGENTS.md。合起来默认上限 32KB（`project_doc_max_bytes`）。
- **怎么接**：AGENTS.md 不认 `@引用`，核心卡整段抄进去，用标记夹住；文件里原来的内容不动。
- **Windows**：`C:\Users\<你>\.codex\AGENTS.md`，未实测。

## Gemini 命令行（按文档）

- **开工读**：`~/.gemini/GEMINI.md`，再读项目里的 GEMINI.md。它的"记住"（save_memory）会往这个文件末尾的"Gemini Added Memories"下面追加。
- **怎么接**：核心卡整段抄进去，用标记夹住。导入时它自己记的那些会一起进收件箱。
- **Windows**：`C:\Users\<你>\.gemini\GEMINI.md`，未实测。

## WorkBuddy（本机实测，5.12.3）

- **开工读**（程序里的 MemoryCollector，日志里能看到 `user MEMORY.md dir=…`）：
  - 用户级 `MEMORY.md`：**所有项目、每次对话都读**，超过 **4,000 字**截断。5.12 起放在 `~/.workbuddy/user-<账号id>-personal/`，更早的版本在 `~/.workbuddy/`。开了云端记忆时，它被当成"用户写下的偏好和长期指令"。
  - 同一个文件夹里的 SOUL.md、IDENTITY.md、USER.md（还有入门问卷 BOOTSTRAP.md，在的时候它会找机会问用户叫什么、给自己起名）。
  - 云端画像：服务器从你的对话里总结的，每次对话开头注入。本机 `~/.workbuddy/memory/<账号id>_memory.md` 只是镜像，**改了会被云端冲掉**。要改，去"设置 → 记忆与进化 → 管理云端记忆"，点"编辑"，在下面的框里用一句话让它增删（比如"删掉所有关于 XX 的旧记忆，现在的我是……"），几秒就更新；"重置"是整个清空。它每晚还会按最近的对话自动整理一次。
  - 每个工作区自己的 `.workbuddy/memory/MEMORY.md`（3,000 字）和每天的日志，只管那个工作区。
- **怎么接**：核心卡整段抄进用户级 MEMORY.md。可选：USER.md 里空着的姓名、称呼、职业填上；它自己的名字填 WorkBuddy；入门问卷挪进备份。
- **坑**：
  - 登录过期时它只回"当前服务异常"，日志里是 401，要用户重新登录。登录后它会自己升级、重启。
  - 云端画像和核心卡说的不一样时，它两边都看得到。接上以后一定把旧画像改掉（见上一条）。
  - 技能放 `~/.codebuddy/skills/`。
- **Windows**：`C:\Users\<你>\.workbuddy\user-<账号id>-personal\MEMORY.md`，未实测。

## DeepSeek Harness（本机实测，0.2.2-rc.5）

- **开工读**（程序里的 dsh-agent-instructions 插件）：
  1. 全局：`~/.dsh/AGENTS.md`（设了 `DSH_HOME` 就在那下面），再 `~/.agents/AGENTS.md`（`DSH_AGENTS_HOME`）。**所有工作区都读。**
  2. 工作区：从项目根（有 `.git` 的那层）一路到当前文件夹，每层的 AGENTS.md、CLAUDE.md，再加 AGENTS.local.md、CLAUDE.local.md。
  3. 全局一串、工作区一串，各自上限 64KB（65,536 字节）。
  - 只在会话开头读一次。会话中途改了文件，要等它下一次用自己的读写工具碰到才更新；新开会话最稳。
  - 不认 `@引用`、不认 `.claude/rules/`。
- **怎么接**：核心卡整段抄进 `~/.dsh/AGENTS.md`。不用每个工作区放一份。
- **坑**：
  - 没接库、又给了"完全权限"的时候，它会自己去硬盘上翻别家 AI 的记忆和聊天记录来认人（作者实测：翻了 2 分钟、22 步、71 万 token，连工作单位都翻出来了）。接库以后照样有这个本事，所以私事别放进库，也别随手给完全权限。
  - 技能读工作区的 `.agents/skills/` 和用户级的 `~/.agents/skills/`。
  - 会话日志在 `~/.dsh/sessions/<工作区>/<会话>/session.v4.jsonl.zstd`（zstd 压缩），每一步的 token 用量在 `assistant/message` 记录的 `usage` 里（inputTokens＝没命中缓存的，cacheReadTokens＝命中缓存的）。
  - 凭据在 `~/.dsh/.credentials.yaml`，别打开。
- **Windows**：`C:\Users\<你>\.dsh\AGENTS.md`，未实测。

## 网盘和两台电脑（Mac 本机用假主目录模拟实测，2026-12-06）

- **网盘文件夹在哪**（`find`、`detect` 按这个找，往下找 3 层）：
  - Mac：iCloud 云盘 `~/Library/Mobile Documents/com~apple~CloudDocs`；Obsidian 的 iCloud 库 `~/Library/Mobile Documents/iCloud~md~obsidian/Documents`；OneDrive、Dropbox、Google 云端硬盘、Box 在 `~/Library/CloudStorage/` 下面；老版本的 `~/Dropbox`、`~/OneDrive`；坚果云 `~/坚果云`、`~/Nutstore Files` 这几个常见名字。
  - Windows（未实测）：`~/iCloudDrive`、环境变量 `OneDrive` 指的文件夹、`~/OneDrive`、`~/Dropbox`、坚果云同上。Google 云端硬盘在 Windows 上是个盘符，找不到就 `join --from` 指给它。
  - 百度网盘"同步空间"：在选的位置下建一个 `BaiduSyncdisk` 文件夹（翻过 Mac 版 8.7.9 的程序），先认 `~/BaiduSyncdisk`；Windows 上还看 C 到 G 盘根下的 `BaiduSyncdisk`。
  - 不在这些地方的同步文件夹：`move --force`、`init --shared`、`join --from`。
  - 百度网盘同步空间的文件夹不在主目录下面时，`detect` 还会找主目录下一层（"文稿""桌面""下载"这几个系统管权限的不翻，免得弹窗），Windows 上找各个盘的根和下一层。再找不到，问用户放在哪，`--force` / `--from`。
  - **装了网盘但同步没开**：`detect`、`find` 会认出装了哪些网盘（Mac 看 /Applications，Windows 看常见安装位置，Windows 的没实测），同步没开的给出开法。
  - **国内另外几家**（12-06 查的）：
    - 百度网盘"同步空间"：免费用户也能用，占网盘容量。另一台电脑开的时候，要在"选择你希望在本台电脑'同步空间'文件夹中显示的内容"里勾上库，不然那台看不到（程序里的原话）。冲突副本叫什么没查到官方说法。
    - 夸克网盘：Windows 版有"同步盘"（第三方教程），Mac 版 7.6 的程序里没有。腾讯微云：Windows 上另装"微云同步助手"。都没实测。
    - WPS 的"同步文件夹"（Mac 3.5 起）只能选"文稿""下载"里的文件夹，免费号单个文件 10MB、空间 1GB，论坛里有人说云上改的不会自动下到 Mac。阿里云盘个人版没查到同步盘（企业版有）。不推荐。
    - 飞书云空间只能手动上传下载，没有本地同步文件夹，用不了。
- **路径**：每台电脑的 `~/AI记忆库` 是指向网盘里那个库的链接（Windows 用"目录联接"，不用开发者模式）。各家开工文件里写的都是 `~/AI记忆库/...`，哪台电脑都一样。
- **各家顺着链接读**：
  - Claude Code：`@~/AI记忆库/核心卡.md` 顺着链接读。12-06 用假主目录实测：`~/AI记忆库` 指向一个带空格的 iCloud 样子的路径，haiku 不用工具、一轮就答出卡里的测试数值。
  - DeepSeek Harness：dsh-agent-instructions 的 `files.ts` 用 `stat`（不是 `lstat`）探全局 AGENTS.md，程序注释写明"指向普通文件的链接照常读，坏链接当没有"。
  - WorkBuddy：MemoryCollector 用 `existsSync`、`readFileSync` 读用户级 MEMORY.md，都顺着链接走。没开云端记忆时，它会把这个文件当自己的长期记忆、用编辑工具改它：改动写进库里 `接入/<电脑>/workbuddy.md` 记忆库那段外面，体检会报；要是它整个重写、把链接换成了普通文件，`sync` 会接回链接，多写的行收进这台的收件箱。
  - Codex、Gemini 命令行：按文档写的，没实测顺着链接读。Gemini 的"记住"会往 GEMINI.md 末尾写，有链接时写进库里那份，体检会报。
- **开工文件里本来有用户自己写的东西的**，不换成链接，照旧把核心卡抄进去（文件本来就是用户自己的链接，比如 dotfiles 仓库里的，也一样，抄进它指向的文件）。别的电脑整理过以后，这台 `sync` 才换新卡；体检会报"抄的那段比库里的旧"。
- **版本记录**：网盘同步 `.git` 很容易冲突，所以库放网盘时版本记录放本机 `~/.ai-memory-hub/history.git`（`git --git-dir … --work-tree …`），每台电脑各存各的。从本机挪进网盘时，原来库里 `.git` 的历史接着用。
- **冲突副本**：两台电脑差不多同时改了同一个文件，网盘会多一份。只认这几种名字，原文件还在的才算：iCloud"MEMORY 2.md"，Google 云端硬盘"MEMORY (1).md"，Dropbox"MEMORY (某某's conflicted copy 日期).md"，坚果云"MEMORY-冲突.md"（Windows）、"MEMORY-NSConflict.md"（Mac，共享文件夹后面还带昵称），百度网盘等括号里带"冲突"的，OneDrive"MEMORY-DESKTOP-XXXX.md"。`x-12-2026.md`、`x-冲突处理.md` 这种正常条目不算。网盘共用的库里，副本不当条目用（核心卡不会多出重复的一条）；单机库照旧当条目，只在体检里提一句。`副本/` 里的、`接入/` 里只是重算出来的，整理时直接删；`接入/` 里带着那家 AI 自己记的东西的留着，体检报。
- **Mac 的权限弹窗**（没实测）：程序第一次读 iCloud 云盘或别家网盘（File Provider）里的文件，系统可能弹"想访问 iCloud 云盘里的文件"之类，点允许。各家 AI 读开工文件时顺着链接读到网盘里，也可能各弹一次。
- **iCloud 的"优化 Mac 储存空间"**：不常用的文件会只留在云端。读的时候一般会自己下载，没网就读不到。库文件夹右键选"保留下载"最稳。老系统上没下载的文件是 `.文件名.icloud` 占位文件，`find` 会说"还没下载到这台电脑"。

## 想接别的 AI

只要它开工会读某个固定的说明文件，就能照"核心卡整段抄进去、标记夹住"的办法接。在 `scripts/hub_platforms.py` 里照着加一家：开工读哪个文件、上限多少、收件箱叫什么。
