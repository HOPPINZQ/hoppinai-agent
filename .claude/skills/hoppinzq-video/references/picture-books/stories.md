# 绘本片：从一个故事到一集

绘本片是两到四分钟的动画片（旁白最多大约 300 到 600 词：[core/sound.md](../core/sound.md)），纸偶在布景前演出，从一个故事做成：一个童话、一个笑话、发生在使用者身上的一件事，或者一本故事书的 PDF。参考书每种外观一本，列在 [SKILL.md](../../SKILL.md)。

这个文件讲故事、镜头、声音与团队；[puppets.md](puppets.md) 讲纸偶和定格动画外观；[painting.md](painting.md) 讲图像模型画的布景和道具。引擎、播放器、检查与配音与每本书共用（[core/sound.md](../core/sound.md)、[core/review.md](../core/review.md)、[core/engine.md](../core/engine.md)），特效与音乐与片子共用（[films/effects-and-music.md](../films/effects-and-music.md)）。

## 目录

- 一个故事的开工对话
- 做事的顺序
- 书的文件夹
- 剧本先行
- 场景、镜头、切换
- 声音
- 听音找物
- 团队
- 审片轮
- 交付

## 一个故事的开工对话

按 [core/style.md](../core/style.md) 说的问，讲故事本身已经定下的就跳过：

1. **故事本身。** 让使用者用自己的话讲，并把那个讲法原样留在 `books/<book>/story.md`。问哪些是真的、必须保留（一个真笑话有一个真笑点），人物是谁，发生在哪里，每个人说什么语言。
2. **外观**由使用者选；没有固定风格。在代码里动的纸偶（[puppets.md](puppets.md)）目前效果最好，所以先提供它们，用两种方式，并欢迎任何别的想法：
   - *画出来的世界，纸做的演员*（图像预算没问题时推荐）：图像模型画布景和一切不动的东西；纸偶和一切会动的东西留在代码里（《Joke Collection》，每集图片不到一美元）。问一个预算上限并守住它（[painting.md](painting.md)）。
   - *全代码的纸*：布景和道具也画成 SVG 纸。没有图像成本，更朴素，非常一致（《Little Red Riding Hood》）。
   - *书自己的画*，当使用者带来一本插图可再使用的绘本（公有领域，比如 Wanda Gág 1928 年的《Millions of Cats》）：它的页面成为布景，画中的人物成为纸偶，从扫描件上抠下来（[puppets.md](puppets.md)）。图像模型只补书给不了的东西，比如被抠走的人物背后藏着的画。
3. **语言与配音**：旁白语言，每个角色一个声音（[core/sound.md](../core/sound.md)）。
4. **一个系列还是一部片。** 一个系列共享角色、布景和系列页；每一集是一章（`chNN`）。

然后谈定模型（[core/style.md](../core/style.md)），并按[绘本片示例](../../assets/templates/picture-book/style.json)写 `style.json`：`tier: "picture"`、使用者的话、外观、每个角色一个声音、一个 `illustration` 块（布景、预算、每个角色一行的角色阵容 `cast`）、模型，以及后来已验收的各集。它保存这本书的选择，让它的各集彼此一致；另一本书可以看起来完全不同。

## 做事的顺序

对于用代码画出来或画出来的外观：

1. 开工对话，然后剧本和分镜，以及它的镜头数（「场景、镜头、切换」），给使用者看。
2. 建文件夹。
3. 声音：配音、口型、每场一条合好的 clip 带词的时间、音效（「声音」）。
4. 布景：在 `sets.js` 里画草图、烘出来，画出来的外观则从烘好的草图来画（[painting.md](painting.md)）。`bake_sets.py --ref` 把每个布景给成一张图给使用者看。
5. 角色阵容，在场景建在它上面之前给使用者看：没有角色总览表的脚本，但一个把每个纸偶排成一排、摆静止姿势和两个关键姿势的临时幕，用 `shot.py --clean` 拍下来，就成了一张。然后是场景，一场一个脚本（[puppets.md](puppets.md)）；烘纸偶部件。
6. 音乐，等各场长度定下来后：`music.py cut` 从页面读这一集的长度，所以早先剪好的曲子每次长度一变都要重剪。找到或带来曲子，剪好，然后取消 `chapter.html` 里 `music()` 那行的注释（[effects-and-music.md](../films/effects-and-music.md)）。
7. 审片轮，然后使用者观看，然后登记这一集。

### 从扫描书的自己的画做起

当布景和纸偶是书自己的画时（[puppets.md](puppets.md)），第 4、5 步会变，而且它们之前还有两步：页面变成图片，文字从页面上取下来。《Millions of Cats》（`millions-of-cats/`）就是这样做的。

1. **开工对话。** 核对这些图在片子要发布的地方可以再使用（那里是公有领域，或权利人许可）。一本几乎整本读完的经典绘本会比通常的两到四分钟更长：把它的文字决定的长度给使用者（[core/sound.md](../core/sound.md)；《Millions of Cats》的 1,000 词在任何停顿之前大约 6.5 分钟旁白，`join.py` 会打印它的各场算上停顿达到的长度），并问要不要删减，同时保持每一段重复句完整。
2. **文字。** 扫描件通常没有文字层，或者只有乱码（`split_pages.py … --text-only` 写出空的或读不了的 `text.md`）。用眼睛从页面图把故事逐页转录进 `books/<book>/story.md`（`p05  Once upon a time …`），记下每一页显示什么：剧本和分镜就是照着那张表写的。
3. **页面变成图片。** `uv run --with pymupdf SKILL/scripts/split_pages.py books/<book>/book.pdf --pages 1-N --dpi D --out books/<book>/pages` 写出 `pages/preview/page_NNNN.png`（从 1 开始的 PDF 页序）。`lift.py` 把清单里的 `"page": "page_0005"` 读作它 `--pages` 文件夹（`books/<book>/pages/preview`）里的 `page_0005.png`，所以这些名字不用改。分辨率决定一个特写有多清晰：`lift.py` 把页面高度适配到 900 px 的帧，并写出每个帧像素 2.5 个像素（`res`），所以低于 2250 px 高的页面图会被放大并变软。选择 `D` 让高度超过它：2250 ÷ 页面高度（英寸），八英寸页面约 300 dpi（《Millions of Cats》的扫描件高 2516 px）。
4. **剧本与分镜**，像任何绘本片一样（见「剧本先行」），多两列：每个镜头用哪一页，以及屏幕上每个人物做什么（说话、走路、转头、甩尾巴、抽烟）。这张表就是抠图的目的：整个抠出的人物只能呼吸和摇晃。
5. **建文件夹**：`new_book.py picture <book>`（不加 `--painted`），并打开章节页在 `cast.js` 之后注释掉的那两行：`<script src="../img/cut/cut.js"></script>` 和 `<script src="../lib/cut.js"></script>`。`lift.py` 自己写 `img/sets/sets.js`，所以草图文件 `books/<book>/art/sets.js` 和 `bake_sets.py` 都不使用。
6. **声音**，如上面第 3 步，音乐最后，如第 6 步。
7. **抠出**布景、带有分镜动作所需部件的图形，以及字迹，在 `books/<book>/art/lift/` 里每几页一组用一份清单（[puppets.md](puppets.md)）。每次运行后看这次运行的 `--sheet` 和每个布景的 `page.webp`。
8. **洞**：抠出的人物在画出来的背景里留下的洞由布景的 `fill` 修补，那是一个替身。屏幕上露出来的地方，让图像模型照页面画（付费，[painting.md](painting.md)），或者让人物靠近原位并把洞框出去。
9. **场景**，一场一个脚本，把每个人物放回它被画的位置（`pagePos`），然后做动作审查（[puppets.md](puppets.md)）：屏幕上每个人物在屏幕上的整段时间都在演。抠出的部件已经是位图，所以 `bake_puppets.py` 没有东西可烘。
10. 审片轮、使用者观看、登记这一集，如上面第 7 步。

## 书的文件夹

`books/<book>/` 放 `story.md`（使用者的讲述，逐字）、`storyboard.md` 和 `art/`（有布景草图的 `sets.js`、生成的图、`painted.json`、`costs.tsv`）。`site/<book>/lib/` 放纸偶套件（来自 `assets/templates/picture-book/` 的 `paper.js`、`cast.js`、`shared.js`）和引擎并排，`img/` 放烘好的布景、道具和纸偶部件；每一集 `chNN/` 每场一个脚本，以及 `audio/<lang>/`、`audio/sfx/`、`audio/bgm/`。这本书的 `index.html` 是系列页。

`python3 SKILL/scripts/new_book.py picture <book>` 建出它（[core/publish.md](../core/publish.md)）：系列页、套件、带示例 `scene1.js` 的 `ch01/`、`books/<book>/art/` 里的 `sets.js`（加 `--painted` 时，为画出来的外观还生成 `painted.json`，即 [painting.md](painting.md) 的清单），以及一个空的 `img/puppets/baked.js`，在 `bake_puppets.py` 跑过之前顶替。然后按这个顺序做声音和图片，预览服务器在 8765：

```sh
SKILL=/path/to/hoppinzq-video   # this skill's folder (new_book.py prints its next commands with the path filled in)
BOOK=jokes; A="site/$BOOK/ch01/audio/en"; N="content/$BOOK/ch01/narration.en.json"
uv run --with edge-tts python "$SKILL/scripts/tts.py" "$N" "$A"
python3 "$SKILL/scripts/level.py" "$A"/*.mp3
python3 "$SKILL/scripts/mouths.py" "$N" "$A"
python3 "$SKILL/scripts/join.py" "$A" scene1=s01,s02,s02b,s03 --words "$N"
uv run --with numpy python "$SKILL/scripts/sfx.py" "site/$BOOK/ch01/audio/sfx" knock chime room
```

`new_book.py` 把这些命令（填好 skill 文件夹、书和它的语言）写进 `tools/<book>/audio.sh`：旁白有任何改动后重跑它（「声音」）。按复制时的样子，它们给套件的示例集配音，是一次文件夹能用的检查；这一集的剧本随后替换旁白文件，它的场景替换 `join.py` 的清单。

布景在写场景之前烘，纸偶在之后，因为 `bake_puppets.py` 烘的正是各章要的姿势；布景或纸偶部件变了之后重跑对应那个。画出来的外观在 `bake_sets.py --ref` 与场景之间画它的布景（[painting.md](painting.md)）。

```sh
uv run --with playwright --with pillow python "$SKILL/scripts/bake_sets.py" "books/$BOOK/art/sets.js" "site/$BOOK"
uv run --with playwright --with pillow python "$SKILL/scripts/bake_puppets.py" "site/$BOOK" --url "http://localhost:8765/$BOOK/"
```

## 剧本先行

写剧本和一张分镜表（`books/<book>/storyboard.md`：场景、镜头、我们看到什么、谁说哪句），在动手做任何东西之前给使用者看。一个故事在纸上改起来便宜，动画做出来之后就贵了，而这些书里几乎每一次真正的失败都是故事失败，没有哪段动画能修好。

起差别的是：

- **把笑点需要的一切都铺垫好。** 《Breakfast in the Bathroom》（《Joke Collection》第 1 集，`joke-collection/ch01/`）的第一剪里，小学生 Bo 的 "Wanna go eat breakfast… in the bathroom?" 凭空冒出来，观众照字面理解了。先让片子展示他每天的两个问题——每天早上在摊位前的 "Breakfast?" 和每节课后的 "Bathroom?"——然后是他睡过头、饿着肚子进来的那个早上，它才成了一个笑话。
- **在台词之前展示动机。** Bo 的肚子叫；一个包子的思考气泡出现；他瞥向门，门边出现一个马桶；两个气泡互相推挤并融合。然后他才开口。观众比他先知道，喜剧就发生在这里。
- **每个事件都需要观众看过的原因。** 《Little Red Riding Hood》里第一次营救有一个不知从哪来的樵夫、突然从衣柜里出来的奶奶，还有像奶奶有超能力一样从窗户飞出去的狼。修法是一条链：早些时候樵夫在小屋附近砍柴，问话期间切到衣柜缝里奶奶的眼睛，喊救命，奶奶的伞打在狼头上，樵夫堵住门，窗户是唯一的出路，而外面，窗户仍然破着。
- **观众明白角色不明白的。** 《Do You Need a Bag?》（`joke-collection/ch02/`）里店员只说日语，顾客只说英语：每句用自己的语言说并配字幕，一个思考气泡显示听错的地方（"…REJI…?" 变成 "VEGGIE?"），所以两种语言都不懂的观众也能懂这个笑话。
- **保留使用者的故事。** 收紧措辞，加上片子需要的小小连接时刻，并把每一处添加列给使用者；不要把他的笑话换成另一个。

## 场景、镜头、切换

一场就是一个幕配一条合好的音频 clip（「声音」）；一场内部的切换按它的时钟计时。像电影那样计划镜头，因为一整场固定的大远景播起来像幻灯片：

- 一个远景说明我们在哪里，对话用双人镜头，说话的人用特写，紧张升高时越推越近（问 "Grandma" 的三个问题）；
- 反打角度：特写里的人背后是对方看到的东西（在匹配布景上的另一台相机，不是同一台的推近）；
- 一个插入镜头让细节看得清（柜台上一枚硬币、时钟、门缝里的一张脸）；
- 留住的沉默：没人说话的那一幕往往就是笑话。眨眼、眼睛和一点转头承载它。

后面几集的审片者总是发现同样那几件事，全都关于观众能读到什么。给笑话依附的每个物件它自己的插入镜头；最好的几集半分钟跑十到十四个镜头。建之前就在分镜上数：每一场的镜头对它由词决定的长度（[core/sound.md](../core/sound.md)）。一个半分钟约六个镜头的第一剪招来了导演的第一条意见——故事转折所依赖的那些脸要特写——这在分镜上数一数就能看出来。把被说话的人留在镜头里：听者的脸是台词的一半。跟在后面的人要落后得足够远，让那点延迟本身读得出来；人从彼此前面或后面经过，绝不穿过彼此。被画框边缘切掉一半的脸，或者在承载笑话的那一帧上眨眼，看起来像错误。

镜头里的每个人都要活着、留在那里：群众演员在特写里也要眨眼和东张西望（一个早先的剪法里，只要有人说话整个班都不见了）。在地方之间，切换或用一个纸剧场的划变（`paper.js` 有三个：`trunkWipe`，一根深色树干贴着相机经过；`pageTurn`，下一页像翻起一页那样压过来，适合从一本书自己的页面讲的故事；以及 `iris`，收拢到黑）；结尾用一张标题卡。

## 声音

配音和响度按 [core/sound.md](../core/sound.md)，特效和音乐按 [films/effects-and-music.md](../films/effects-and-music.md)；绘本片多出一个在屏幕上说话的角色阵容，以及每场一条 clip。

- **口型**跟着词走：`mouths.py` 把每句的词时序变成口型（中文或日文的一句每个字开合一次），`lips(q, scene, pre, line…)` 挑这一帧的形状。Edge 的词时间比声音早大约十分之一秒（`eleven.py` 的是听到的时间，不动）；`mouths.py` 和 `join.py` 把 Edge 的口型和字幕往后挪这么多，并在 clip 声音停止的地方闭嘴，所以一个领先或落后于声音的唇动值得报告。
- **每场一条 clip。** `join.py` 用短停顿把一场的台词合成一条 clip，并在动作需要空间的地方插入静音（`line@T+S`：台词进行到 T 秒处静音 S 秒，是在一个词的声音结束之后，而不是下一个词开始的地方；一个词内部的洞，听起来像声音卡住，会带词和最近的停顿给一个 WARNING），或者在最后一句之后（`name:S`，一次凝视或一个收尾）。为一次留住的凝视、一只苍蝇落下、全班转头留的空隙属于这里，不属于匆忙的动画。`--words` 把场景 clip 里每个词的时间写在旁白旁边，供场景作者据此给动作计时（幕时钟会加上场景的 `pre`）。台词里的一个 `[[mark]]` 是场景里的 `m('line.mark')`：引擎的标记时钟（模板的幕把它传给场景）已经算了场景的 `pre` 和台词在合好 clip 里的位置（`TIMINGS[scene].marks` 保存不含 `pre` 的同一时间），所以再给它加 `clipAt` 会让每个有标记的动作晚上台词开始的那一点。幕的 `m` 之外的代码（场景的帧函数）从 `shared.js` 的 `markAt(scene, pre, 'line.mark')` 拿到同样的时间。`clipAt`、`markAt` 和 `cueAt` 在时序缺少场景、clip、标记或 cue 时抛错，并点名现有的；`lips` 配一个 `mouths.py` 没见过的 clip 会在控制台说一次：拼错的名字会在 `check.py` 里显示，而不是成为一张永远不张开的嘴。一场可以单独重新合：其他场在 `shots.js` 里保留它们的条目。
- **整个声音一份脚本**，`tools/<book>/audio.sh`，任何改动后重跑：手工替换的台词、`mouths.py`、响度修正、带洞的 `join.py`、字幕编辑。只在终端里敲过的 join 参数曾经不得不从 `shots.js` 里再读出来。
- **响度。** `level.py` 紧跟 `tts.py`、在 `join.py` 之前跑，用它默认的 −18 LUFS（[core/sound.md](../core/sound.md)）；`eleven.py` 除非另有交代，会把片子调到 −14，所以在那里配音的角色阵容要加 `--lufs -18`（`uv run --with faster-whisper --with numpy python "$SKILL/scripts/eleven.py" "$N" "$A" --lufs -18`，就像《The Little Horse》的配音那样）。笑话依附的那句不能是最轻的；必须高过其他台词的一句（一个安静老人的笑点）有自己的目标（`level.py o1.mp3 --lufs -15`），并且不留在其他人的清单里。
- **声音做出的声音。** 一只会说话的动物（狗的 "Woof!"）效果最好的是一个 Edge 声音喊出那个词，再修剪和归一化；合成的吠声输给了它。一声耳语的 "Shh." 是塑形的粉红噪声，不是 Edge 的有声 "shh-uh"。把这样的 clip 覆盖在那句的 MP3 上，并在加入前在 `timings.js` 里设它的 `dur`。
- **特效和音乐**按场景时钟走（`sfx(scene, t, …)`、`music(…, [scene ids], …)`）。当沉默就是笑话时，`window.MUSIC_OFF = { scene: t => … }` 为这次凝视把音乐淡出。
- **字幕**在读者第一次访问时开着（`chapter.html` 这样做）；之后记住读者自己的选择。一条字幕在它的话之后第一个真正的停顿处结束；句子内部的洞让它继续挂着。当这样会在话被说出之前先泄露（停顿后的一个笑点），在 `shots.js` 里从洞处拆开字幕，并把笑点的字幕保持到它之后的沉默里；在 `join.py` 之后的音频脚本里做，这样重跑能保持。

## 听音找物

给幼儿的绘本片可以在画面里停下来玩一个找东西的游戏：角色一次要一样东西（"Can you find the bird? Touch it!"），孩子点中它，它跳一下，用大字显示 **bird** 并念出来。它面向大约四到七岁、还在学东西名字的孩子，用母语或新学的语言：还没识字和刚识字的孩子。读者那么小时就提供它，作为一两个停点；大一些的读者、给大人讲的笑话、主要当视频看的片子，就省掉。怎么写和怎么建见 [listen-and-find.md](listen-and-find.md)。

## 团队

[core/team.md](../core/team.md) 的形状，按场景分而不是按步骤分；在试点里主对话是协调者，可以自己写场景（[core/team.md](../core/team.md)）。**强**协调者与使用者一起写剧本，并建每一场共享的东西：角色阵容、布景及它们的绘制、这一集的辅助函数、配音与带词时间的合好音频（`join.py --words`）。然后它给所有场景工作者写一份简报：

- 一段话的故事，以及设定标准的使用者原话；
- 这一集套件的 API，只读不编辑；
- 每一场的 `pre`、它的洞和用来切分的词时间；
- 连续性：每一场第一帧和最后一帧里谁站在哪里、面向谁，让切换对得上；
- 东西在哪里：每个布景中纸偶和道具的位置、相机范围、每次平移把什么带进视野。画出来的布景会偏离草图一些（一条长椅座位约 30 px），所以在画出来的布景的帧上量这些位置（`shot.py … --clean` 只给舞台），并在发简报前在每个布景的帧上核对那张表（每个位置放一个纸偶，相机在范围的每一端）：一张从草图写出的表曾把一只耳朵放到画框外、脚放到地面下，而五个工作者照着它建；
- 风格、可用的特效、怎么看自己的作品，以及回复（带时间的镜头、第一帧和最后一帧、每个检查显示什么）。

每个场景一个**中等**工作者，并行，只写自己的 `sceneN.js`；一个**小**工作者按配方合成音效。回复之前，场景工作者跑这些并报告，每个都带这本书的 `--url`（截图脚本以减弱运动运行，所以工作者们的浏览器可以同时跑）：它这一场的动作条，带时间范围和给走路与手的 `@o@c`（[core/review.md](../core/review.md)）；它的特写和每次手到达那一刻的全尺寸 `shot.py` 帧；`shot.py --cuts sceneN` 看它切进切出；`playlog.py --from sceneN --to sceneN`，因为它听不了：每个音效是否在它的帧上，每句台词是否在一张动着的嘴上；以及 `still.py chNN sceneN`，说出哪些静止段是有意的。场景都进来后，协调者在一台安静的机器上对整集跑 `perf.py`。

四个审片者，只报告，在下面的轮次里：一个**强**导演看故事、喜剧、调度和镜头；两个**中等**画面审片者分看各场；一个**中等**看声音和时长。协调者合并他们的报告（[core/review.md](../core/review.md)），自己修套件，把场景送回给它们的工作者。一个全新的协调者会话在这里更重要：镜头总览图很大，而在一场长对话里做出来的一集，大部分 2200 万 token 都花在反复读它们上。

## 审片轮

一遍做出来的第一剪看起来就是一遍做出来的。把一集提升起来的是像导演那样看它，对照使用者已经验收的各集，并把场景送回去（[core/review.md](../core/review.md) 讲轮次怎么跑）。

- **导演视角**：整集的镜头总览图和它的切换表（`shot.py --cuts`），放在一部已验收的片子旁边（一个系列的第一集：放在它的分镜旁边）。找故事层面的原因，不是小毛病：笑话依附的每个物件是否都有它自己的镜头，原因是否在兑现之前展示，反应是否框得让人读得出来，镜头密度是否接近已验收的各集，一次沉默是否保持沉默？给每个需要重排的场景写一份重排：哪些镜头，从哪里，在哪一个词上。
- **画面与声音**：逐帧看被边缘切掉的脸、跳出来的姿势、互相穿过的纸偶；声音听被截短的台词、跟不上拍子的音效、盖过沉默的音乐。
- 按这些笔记重排场景，然后再看；通常两轮就能定下来。

独自做时，自己跑同样的轮次，一次一个视角，在改任何东西之前把每份审片意见写下来。

## 交付

这一集是给使用者看的第一剪，不是完成的片子。交付它的 URL，连同做了什么、最终的剧本、使用者应该复核的决定（你加的每一句台词或每一个时刻）、已知的问题，以及图片的真实成本。使用者验收后，把它加进 `style.json` 的 `approved` 和系列页，并设上一集的 `CHAPTER.next`：当一集的最后一场结束时，播放器把它标为看过并提供下一集。

系列页是这本书的 `index.html`，由 [series.html](../../assets/templates/picture-book/series.html) 做成：它的头图和 Watch 按钮打开第一集（两者不用脚本也能工作）；只有一集时这就是整页，两集或更多时下面一个列表显示每一集的静帧、标题、一句台词，以及已看过的集上的标记。头图的 `img/cover.webp` 不会再显示，所以一旦有了列表，给第 1 集换一个不同的帧作它的静帧。静帧是保存为 1400×788 WebP 的一帧：`shot.py chNN --out books/<book>/review/stills sceneN:S --webp 1400 --name still-chNN --url http://localhost:8765/<book>/` 不带播放器控件地写出它（旁边还有一张全尺寸 PNG）；把 WebP 复制到 `site/<book>/img/`。页面的页眉显示 `img/cover.webp`，也是静帧：第一集的，或使用者挑的一帧，直到系列有了自己的图。
