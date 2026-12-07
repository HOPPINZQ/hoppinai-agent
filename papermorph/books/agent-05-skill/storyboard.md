# 先给目录，再给正文 — storyboard

Film: `site/agent-05-skill/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 知识按需加载：目录常驻系统提示，正文随 load_skill 才进上下文。模型先知道有什么，再决定翻开哪一本；没翻开的书，不占这次请求的 token。
Look: 沿用 01–04 的纸面技术笔记；本片反复出现「技能书架 + 目录卡 + 翻开的手册」。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 把每个技能都塞进系统提示，一次请求就要为没翻开的书付钱。知识很贵，模型却一次只用一个。模块 05 的办法是两层：先给目录，再给正文。 | 片名「先给目录，再给正文」先立住。左边三本厚手册（code-review / git / test）压在系统提示卡上，卡被撑到溢出；右边一张薄薄的目录卡。箭头从厚书移到目录卡，红章「只为翻开的付费」。 | `hoppinzq-module-agent-05-skill` README「两层技能注入」；`skills/*/SKILL.md`；`Agent05.java` 45–67 行 |
| 2 | layer1 | SkillLoader 递归扫描 skills 目录，只读每个 SKILL.md 开头的 YAML：name、description。三行目录进系统提示：code-review、git、test；正文一个字都不进。提示层很便宜，模型先知道有什么。 | 一个三层书架：三个文件夹各露出 `SKILL.md` 的 frontmatter（name/description）。一张系统提示卡只写三行：`- code-review: …`、`- git: …`、`- test: …`；旁边一枚 `Layer 1 · 3 行` 的标签。 | `SkillLoader.java` 29–52 行（file/JAR 扫描）、84–120 行（frontmatter 解析）；`SkillCapability.java` 115–121 行（promptFragments 只拼 getDescriptions）；`skills/{code-review,git,test}/SKILL.md` |
| 3 | layer2 | 遇到代码审查，模型调用 load_skill，参数只要一个技能名。完整正文才作为工具结果回来，用 skill 标签包着；提示层没有的那一整本，此刻才翻开。翻过一次，正文就留在对话里；同一个任务里不必重新加载。 | 目录卡上的一行 `code-review` 被红色框住，箭头指向一个 `load_skill({"skill_name": "code-review"})` 工具条；工具结果是一整本展开的手册，外框 `<skill name="code-review" description="…">`，里面是目标、五条检查清单、输出格式。 | `SkillCapability.java` 51–74 行（load_skill 工具与执行体）；`SkillLoader.java` 122–127 行（getSkill 返回带 `<skill>` 的正文） |
| 4 | run | 真跑一次。任务：审查 Tools 这个类。先 content_search 定位文件；再 load_skill(code-review)，整份检查清单作为工具结果回来。照着清单读完 Tools.java，写出七千九百字节的修复报告；再审查其余代码，写出九千字节的全量报告。十二次调用，六万九千 tokens——只翻开了三个技能里的一本。 | 左边终端卡：`你: 审查一下 Tools 这个类的代码`；`工具: content_search("class Tools")`；`工具: load_skill("code-review")`；`结果: <skill name="code-review">…`；`write_file(TOOLS_FIX_REPORT.md) → 7,937 字节`；`其他代码也审查一下吧`；`write_file(FULL_CODE_REVIEW.md) → 9,009 字节`。右边一本翻开的手册卡：目标 / 功能性 / 代码质量 / 最佳实践 / 安全性 / 性能；下方账本 `12 次调用 · 55,386 输入 · 13,685 输出 · 69,071 tokens`。 | 真实会话 `hoppinzq-module-agent-05-skill/.sessions/20260702-173943-9f5f.json`（2026-07-02，DeepSeek `deepseek-v4-flash`）；`code-review/SKILL.md` 全文；工具与结果原文见 `tools/agent-05-skill/session-173943.txt` |
| 5 | code | SkillLoader 有两套入口：文件系统用 Files.walk，JAR 包里读 entry；解析同一段 frontmatter，正文包进 skill 标签。能力注册 load_skill，提示片段只拼 getDescriptions()，/skills 命令列出已加载的技能。工具执行体只做一件事：按名字返回正文——找不到，就把可用名单还回去。 | 三张代码纸卡。左：`loadSkillsFromFileSystem` 的 `Files.walk` 与 `loadSkillsFromJar` 的 entry 循环，红线划出 `SKILL.md` 过滤。中：frontmatter 正则与 `<skill name=… description=…>` 包装。右：`SkillCapability.tools()`、`promptFragments()`（`getDescriptions()`）、`commands()`（`/skills`）与 `getSkill()` 的未知技能错误。 | `SkillLoader.java` 29–72、84–127 行；`SkillCapability.java` 51–74、88–110、115–127 行 |
| 6 | end | 知识按需加载：目录常驻，正文随叫随到。拔掉 capability/skill，技能工具、/skills 和目录一起消失。下一站，06 上下文压缩——当对话真的装不下时，怎么记得住。 | 回到片名。终端打出运行命令 `mvn -pl hoppinzq-module-agent-05-skill exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent05`；三本手册并排，只有 code-review 被翻开；末尾一行：下一站 06 上下文压缩。 | `Agent05.java` 45–78 行；模块 06 标题；`SkillCapability.java` 12–36 行（拔除即消失） |

## Sources / facts

- 三个技能与描述：`skills/code-review/SKILL.md`（审查代码中的错误、风格问题和最佳实践）、`skills/git/SKILL.md`（Git 工作流助手和最佳实践）、`skills/test/SKILL.md`（测试最佳实践和模式）。
- Layer 1：`SkillCapability.promptFragments()` 只拼 `skillLoader.getDescriptions()`（115–121 行）；`getDescriptions()` 为每个技能输出 `- name: description` 一行（`SkillLoader.java` 129–141 行）。
- Layer 2：`load_skill` 工具（51–62 行）执行体 `getSkill(skill_name)`（68–74 行）；`SkillLoader.getSkill()` 返回 `<skill name="…" description="…">正文</skill>`（122–127 行）；未知技能返回「错误：未知技能…可用技能：…」。
- 扫描：文件系统 `Files.walk` 过滤 `SKILL.md`（47–53 行）；JAR 读 entry（55–72 行）；frontmatter 正则 `^---\r?\n(.*?)\r?\n---\r?\n(.*)`（85 行）。
- `/skills` 命令：`SkillCapability.commands()` 返回命令，打印已加载技能数量与名单（88–109 行），不发给 LLM。
- 能力自持加载器：`private final SkillLoader skillLoader = new SkillLoader()`（40 行）；拔除 `capability/skill/` 并删注册行即可完全移除（12–36 行说明）。
- 真实会话（2026-07-02，`20260702-173943-9f5f`，DeepSeek `deepseek-v4-flash`）：用户「审查一下Tools这个类的代码」→ `content_search` → `load_skill(code-review)` → `read_file(Tools.java)`；随后「生成一份修复报告」→ `write_file(TOOLS_FIX_REPORT.md)` 7,937 字节；「其他代码也审查一下吧」→ 多次 `read_file` → `write_file(FULL_CODE_REVIEW.md)` 9,009 字节。12 条 usage，输入 55,386，输出 13,685，总 69,071。
- 只加载了 `code-review` 一本；`git`、`test` 只出现在目录层，正文没有进入这次对话。
- 旧会话的工具输入没有落盘（`toolInputJson` 为空），画面只显示工具名与真实返回正文/报告字节数，不伪造 JSON 参数。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-05-skill/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
## 深入（新增）

| beat | 旁白 | 画面 | 来源 |
|---|---|---|---|
| deep | 三个细节：两层预算；frontmatter；文件系统/JAR 双模式。 | 三张细节卡：两层预算 / frontmatter / 双模式加载。 | SkillLoader 29–72、84–120 行；SkillCapability 115–121 行 |
