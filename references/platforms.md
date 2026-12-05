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

## 想接别的 AI

只要它开工会读某个固定的说明文件，就能照"核心卡整段抄进去、标记夹住"的办法接。在 `scripts/hub_platforms.py` 里照着加一家：开工读哪个文件、上限多少、收件箱叫什么。
