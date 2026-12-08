# 用 Blender 做黏土画面

黏土是给现有引擎上的课文片、绘本片和片子用的一种可选图像方法。Blender 给一个模型拍一次照；页面按幕时钟移动它的部件，上面叠着 SVG 的词、箭头和题目。当题材受益于可触摸的物件、柔和的光和景深时，在风格对话里选它。已验收的参考是 `site/physics-clay/ch09/`；它的场景 import 这个套件，而它的物理、布局和主题留在那本书里。

## 开始一个黏土章

从放着 `site/` 和 `books/` 的文件夹运行；把 `SKILL` 换成已安装 Skill 的绝对文件夹。Blender 是一个单独的应用程序：先确认 `blender --version` 能跑。套件用 **Blender 5.3.0**、Cycles、Apple M1 Metal 渲染过。其他版本和 GPU 后端需要先做一次首帧检查，尤其是 AgX look 和 Principled BSDF 的接口。Blender 提供 `bpy`、`bmesh`、`mathutils` 和 NumPy；带 NumPy 的普通 Python 渲染不了场景。

```sh
python3 SKILL/scripts/new_book.py lesson clay-demo --clay
blender --background --factory-startup --python-exit-code 1 --python books/clay-demo/art/clay/scene.py -- --device auto --samples 48 --draft
```

这会建出该档的普通书，把 `assets/templates/clay/lib/clay.js` 复制进它的 `lib/`，并把做好的 `scene.py` 放进 `books/clay-demo/art/clay/`。场景通过它的 `KIT` 路径找到已安装的脚本。如果 Skill 移动了，更新那一行。对于已有的书，复制同样这两个文件，设好 `KIT`，并显式传 `--out` 和 `--site`，除非场景处在同样的 `books/<book>/art/clay/` 深度。

例子做一个院子板，有桌子、树和山丘，一个车身 sprite，一条 24 帧的轮子动作条，和一个站立的人 sprite。草稿只把 PNG 和 `spec.json` 写到 `books/clay-demo/art/clay/raw/<asset>/`。打开 `yard/000.png`、`car/000.png`，以及轮子的 000、006、012、018 帧一起看：在付钱出最终包之前检查光、裁切、轮子中心、地面接触和影子。48 采样下，这个小小的例子在测试过的 M1 上大约一两分钟，场景构建和大板占大头；量你自己的第一次运行。

```sh
# Same settings: reuse the inspected draft frames and publish WebPs plus img/clay/clay.js.
blender --background --factory-startup --python-exit-code 1 --python books/clay-demo/art/clay/scene.py -- --device auto --samples 48 --reuse
cp SKILL/assets/templates/clay/example.html site/clay-demo/ch01/clay-example.html
python3 SKILL/scripts/serve.py 8765 site
```

打开 `http://localhost:8765/clay-demo/ch01/clay-example.html`。这是一个无声的七秒演示，带真实引擎的播放、暂停和跳转控件。它的幕是一个例子，可以搬进该档的章节；该档原来的 `index.html` 和旁白骨架还在。渲染图片不生成旁白。写片子时用该档平常的旁白与时序流程。

```sh
uv run --with playwright python3 SKILL/scripts/check_clay.py http://localhost:8765/clay-demo/ch01/clay-example.html --browser firefox
```

套件包括 `scripts/claykit.py`（几何、黏土、相机、渲染与打包）、`scripts/clayprops.py`（共享道具）、`scripts/check_clay.py`（浏览器检查）和 `assets/templates/clay/`（场景、加载器和示例页）。替换它们的题材之前先读场景和示例；它们是可执行的配方，不是一种新的书的格式。

## 坐标与拍下来的部件

相机是正交的，看向 Blender 的 +y，并按仰角 `e`（默认 30 度）向下。Blender 的 x 向右；z 向上。`U = 100` 页面 px 每个 Blender 单位。选择 `Y0`，即深度 y=0 处地面的页面 y，以及一个焦点深度。`K.px(x, y, z, Y0)` 给出：

```text
page x = 100 * x
page y = Y0 - 100 * (z*cos(e) + y*sin(e))
```

对于例子的 `Y0=600`，Blender 原点 `(0,0,0)` 是页面 `(0,600)`。在 30 度仰角下，车轮中心 `(0.76,-0.63,0.27)` 大约是 `(76,608.12)`；它的半径是 27 页面 px。一个人的脚在 `(7,2.2,0)` 是 `(700,490)`。这些是绘图单位：一堂课独立地选择它自己每个物理米的 px。

`shot(name, rect, Y0, focus, show=[...])` 拍一个页面矩形 `(x,y,w,h)`。清单保存它的页面矩形，不管渲染密度。用 `anchor=(ax,ay)` 时，条目里的 x/y 变成从该锚点的偏移；`clImg(p,name,{x:ax,y:ay})` 把它精确放回那个地方。一个 plate 没有锚点，保持绝对页面 x/y。`K.rect_of(objects,Y0,pad=14,shadow=True,ground=0)` 框住网格并估计方向性太阳在 z=`ground` 上的影子；为抬高的表面选择实际的承接高度。柔和的影子或景深模糊可能需要更多留白。`K.union` 合并所有姿势上的裁切。

用 `K.group(name,*objects)` 建组。每个镜头给这些组角色：

| 角色 | 照片包含什么 |
|---|---|
| `show` | 可见物件、它们的明暗和影子 |
| `catch` | 一个 Cycles 影子捕捉器：承接表面变透明，只留下物件的影子 |
| `unseen` | 不在相机里，但仍然照亮、反射或给可见物件投下影子 |
| `holdout` | 把它自己的表面和它后面的东西从图中切掉，比如水藏住一只动物在水下的半边 |

这些列表之外的组在渲染时隐藏。未知的组是错误。Holdout 在每个镜头前恢复原始网格材质，包括重复的 holdout；链接副本共享材质槽，所以与一个可见组共享的网格会得到一个警告。这个警告出现时，给各自独立可见的道具单独的网格。

一个 **plate** 是不含活动件的静止布景。一个 **sprite** 是透明胶片上的一个活动件，它的影子接在合适的表面上。一条 **strip** 是放进一张横向 WebP 里的 N 张照片；页面用嵌套的 SVG viewport 选一帧。`frames=[(key, callback), ...]` 从头给每帧摆姿势；`K.turn_frames(axles,24)` 绕 y 转一整圈，`K.swap_frames(pose_sets)` 选择替换几何。

把 sprite 横向移动会保持它的缩放和相机角度。只要光、承接地面、周围遮挡物和到焦平面的距离保持合适，它的明暗就仍然可信。试试把示例车移过那棵树：它保持自己的拍照影子，不接收树的影子。对这种交互，多拍几个姿势或把树拆成前景/背景层。纵深运动改变景深；在页面 y 上移动 sprite 不会重算那种模糊。这个方法给的是受控合成，不是实时 3D 场景。

在页面上自由转动一个拍下来的 sprite 需要轴向的相机与光照对称。物理参考的俯视图和地球仪故意把相机改成 90 度，并把太阳放在它的轴线上。一辆普通的侧光车应该改用一条渲染好转动姿势的动作条。参考里的地球通过重新摆位并在太阳灯下逐帧拍照来环绕；一张侧光的地球图绕圈移动会一直保留错误的光照面。

## 共享道具与动画

`clayprops` 把参考书已验收的材质和形状放在一起，让后面的章可以复用：

| 构建器 | 返回 / 锚点 |
|---|---|
| `person(role,x,y,face='cam',k=1.1,swing=.34,colour=None)` | 根加网格对象；脚在 `(x,y,0)`；衬衫来自调色板 `C[role]` 或 `colour` |
| `car_build(name,y,sx=1,both=False)` | 根、车身对象、轴、轮子对象列表；以 x=0 居中，地面接触在 z=0；`sx=-1` 朝左 |
| `truck_build(y,prefix='t')`, `wheel(name,r,w,loc,seed)` | 卡车车身加轴/轮对；一个轮子返回它的轴和对象；向右滚动时把轴 y 正向旋转 |
| `tree`, `hills`, `tufts`, `daysky` | 网格对象列表；可选的带种子的副本/周期用于重复景物 |
| `lawn(name,x0,x1,y0,y1)` | 地面网格，顶面 z=0 |
| `table(name,x,y,w=2.4,d=1.3,h=1.0)` | 对象加桌面高度；把一个桌面道具放在那个高度 |
| `house`, `board` | 房子根/对象；board 对象、可写面板矩形和脚锚点 |
| `poses`, `stride_shot`, `stride_length` | 替换的人和他们的动作条；步幅按这个人的腿和摆动校准 |

使用唯一的道具名，因为材质创建按名字缓存，建模标记是按种子生成的。要不同的调色板，在构建前改 `clayprops.C`；同名的第二个材质保留第一个的设置。这些人物没有脸或嘴部动画。故事表演和配音仍走[绘本片流程](../picture-books/puppets.md)；这个道具库提供身体和姿势。

按可见运动选择动作条密度。24 个轮子角度相隔 15 度：对 27 px 的轮子半径，一帧代表滚动 7.07 px。36 个球的角度相隔 10 度。八个替换步幅姿势需要 `round(distance / stride_length * 8)`，距离以页面 px 计。`stride_length(k,swing)` 用这个人 0.44 单位的腿；不同的模型需要它自己量出的步幅。固定的动画 FPS 在速度变化时会让脚滑动。

## 渲染设置、缓存与发布

每次 Blender 调用都以 `--background --factory-startup --python-exit-code 1 --python <scene> -- <scene arguments>` 开头。退出码标志让 Python 异常使命令失败。`K.setup(args,set_name,asset_names)` 清空场景和套件缓存，打印 Blender 版本/设备，验证 `--only`，然后配置相机、光和材质。在 setup 之前设场景的 fstop，或者用它的回退值 0.25。每个进程只留一个 set，并在 `K.write_manifest(meta)` 之前写完每个声明的资产。

| 参数 | 含义 |
|---|---|
| `--device auto`, `CPU`, `METAL`, `OPTIX`, `CUDA`, `HIP`, `ONEAPI` | auto 按后五个的顺序 OPTIX、CUDA、HIP、METAL、ONEAPI 取第一个可用的 GPU 后端，否则宣布用 CPU；显式指定不可用的后端是错误 |
| `--engine cycles`, `--samples 48` | Cycles 提供已验收的影子捕捉器路径；`eevee` 是 look 测试/plate 的替代，并打印 sprite 地面影子不可用 |
| `--scale 100`, shot `zoom=2` | 渲染百分比是 `int(scale*zoom)`；在这些值下，一个 1600×900 的页面裁切变成 3200×1800 像素 |
| `--elev`, `--fstop` | 视图仰角和景深；fstop 越低，前景/背景越柔 |
| `--sun`, `--sun-dir x,y,z`, `--sun-size`, `--ambient` | 能量、行进方向、以度计的表观大小、世界能量 |
| `--look`, `--exposure`, `--marks` | AgX 对比度 look、曝光和表面标记强度 |
| `--quality 82` | WebP 质量；只改质量是有用的 `--reuse` 场景 |
| `--out DIR`, `--site DIR` | 私有的原始 PNG/spec，和已发布的 WebP/清单 |
| `--draft`, `--reuse`, `--only car,car_wheel` | 只出原始；复用匹配的原始帧；选择已知资产 |

`--reuse` 比较保存的原始 spec：裁切、密度、帧键/顺序、每个摆好姿势场景的形状/材质/光/相机、采样数、Blender 版本、锚点，以及场景/套件/道具的源哈希。源变了就保守地拒绝，即使改动只是一条注释。缺帧或像素尺寸不同会失败，而不是混用新旧帧。去掉 `--reuse` 重新生成；把历史渲染留在另一个 `--out`。

做部分重渲染时，这个 set 必须首先已被这个套件完整发布。清单记录它的 look 参数和实际相机方向/光。改变投影或光照会在发布前拒绝 `--only`；对共享 set 元数据（lanes、anchors）的改动也拒绝。改变 look 时把整个 set 渲染到另一个输出文件夹。迁移来的旧清单没有这种记录，所以先渲染整个 set。不认识的名字，包括混写的 `car,trcuk`，会失败并列出可选项。

打包去 `--out/.staged/`；`write_manifest()` 验证元数据，然后替换已发布的图并原子地替换清单文件。渲染/打包错误不动已发布的文件；最后那一串文件替换期间失败不构成目录事务。对一本已验收的书，**渲染到单独的 `--site` 文件夹，检查它，然后用备份提升**。失败的暂存运行可以重跑；setup 在非草稿运行时会清掉残留的 `.staged/`。不同的章/工作者使用不同的 raw 文件夹和不同的图/清单目录：并发更新同一份清单可能丢条目。每个页面只加载一章的清单为 `window.CLAY`。

Look 测试是草稿运行。参考场景的 `--mock A|B|C --mockbeat 3|9|10|15` 在场景构建前验证 beat/set 配对，只选 mock，并且即使没有 `--draft` 也强制草稿；它的生产 set 镜头被跳过。

## 成本与像素预算

打包后的动作条每个维度必须放得下 **16383 px**（WebP）。套件在该资产第一帧渲染前检查，报告打包尺寸和允许的最大缩放。例子：16 帧 379×263 在 300% 下会是 18192×789，所以它拒绝；200% 下 12128×526 放得下。图已经很大时选择更少帧或更低密度；更宽的纹理即使压缩得好，解码内存也更贵。

日志列出页面裁切、实际打包像素、单份 RGBA 解码预算（`width*height*4`）、渲染秒数、字节，以及构建/渲染/打包总秒数。一条 3600×2200 的轨道解码是 30.21 MiB；7200×4400 的版本是 120.85 MiB，而打包器自己的浮点 RGBA 数组就有 483.4 MiB。浏览器/GPU 的副本和其他缓冲再加更多。已验收的 ch09 的 47 个资产按发布尺寸压缩后共约 1.84 MiB，但解码是 163 MiB。全局缩放翻倍大约让那个像素预算变四倍；逐镜头的 zoom 已经乘上去了。

在 Blender 5.3.0、Apple M1 Metal、48 采样、`--scale 100` 下测得（2026-11-26）：示例场景的草稿要 48 秒（1600×900 的院子 plate 36 秒；车 3 秒；24 个轮子帧 5 秒；人 2 秒），`--reuse` 用 2 秒发布它。参考 ch09 的八个 set、47 个资产总共 19½ 分钟，从 35 秒（`train`，一个 plate）到 6 分钟（`track`，15 个资产，它的 plate 精细一倍）；每个 set 的数字在 `site/physics-clay/make/README.md`。一个 1600×900 的 plate 花 20–55 秒，更大的更多（2402×1780 的公路 162 秒，3600×2200 的轨道 193 秒），一个小 sprite 1–5 秒，一个动作条帧按大小 0.2–6 秒。先给第一个 plate 和动作条计时，再乘你的资产数量。NVIDIA 和其他 GPU 这里没量过；`--scale 200` 配 `--samples 256` 是更大的未测任务，所以先给一个镜头计时。

## 页面集成与看结果

加载引擎、清单，然后加载器；清单从它自己的 script URL 推出图片基址，所以一个章节和一个单页可以从不同深度加载它。加载器本身不需要物理辅助函数或道路元数据。

```html
<script src="../lib/engine.js"></script>
<script src="../img/clay/clay.js"></script>
<script src="../lib/clay.js"></script>
<!-- define CHAPTER and BEATS, plus the tier's usual timings -->
<script>clayBoot();</script>
```

`clImg(p,name,options)` 放一个 plate/sprite；`clStrip` 返回 `_frame(integer)`、`_n` 和可选的 `_r`；`clTurn(strip,distance,radius,lead)` 选一个滚动的帧；`clBoard` 返回可写面板的页面矩形。`clayReady(names)` 解码点名的资产，失败时带它们的 URL 拒绝；`clayBoot(names)` 等它，然后调用引擎的 `boot()`。省略名字就等整个清单，像示例那样。只通过 `clayBoot` 启动：它在图片加载期间挡住点击和按键，因为那时按下的 Start 会被 `boot()` 的第一次跳转撤销（封面消失、课暂停）。对于长片，保持清单小，或者在下一幕转场前预先解码它点名的图片；加载器不会在脚本加载时主动预取。

所有摆放和选帧都属于 `clockRun(t => {...}, D)`，作为 t 的纯函数，像 `example.html` 那样。暂停、跳转和重播于是重现同样的姿势。相机运动用现有引擎的世界/屏幕坐标和页面 px；密度留在图像像素里。使用该档自己的舞台形状和构图：[shorts](../films/shorts.md)、[film shots](../films/films.md)、[lesson motion](../lessons/scenes.md)。横屏的院子示例演示机制；竖屏的镜头要按短视频套件的 900×1600 舞台来构图，而不是把它拉伸。

在 Chromium、Firefox 和 WebKit 里跑 `check_clay.py`（用 `uv run --with playwright playwright install webkit` 安装它）。它解码**每一张**清单图片，检查尺寸、有限矩形和正的帧数；然后检查每一幕开头/中间/结尾的舞台，并比较跳过去和逐步走到的姿势。它按 URL 报告失败的 HTTP 请求和页面错误。它不证明一个锚点是右脚或轮子中心：书自己的检查要独立地对照它的标签来量，像 `site/physics-clay/make/check_ch09.py` 那样。它也不检查合成后的遮挡像素，不保证帧率。

```sh
uv run --with numpy python3 SKILL/scripts/claykit.py --selftest
uv run --with playwright python3 SKILL/scripts/check_clay.py --selftest
```

自检覆盖重复的 holdout 恢复、未知名字、部分 look 改动、缓存不匹配、动作条限制，以及故意缺失/无法解码/尺寸错误的图。参考的 build 检查额外加了 mock 隔离和命令守卫测试。在每次转场之前/期间/之后打开浏览器静帧，包括一个近景和一个手机视口。观看真实的播放/暂停/跳转/重播，并用 `perf.py` 检查 Firefox；解码内存估计和 Playwright WebKit 不是在手机上或真实 Safari 上的测量。复用的资产如果像素差异变了，需要解释和目视检查，才能替换一张已验收的图。
