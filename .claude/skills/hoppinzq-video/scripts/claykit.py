"""claykit.py：在 Blender 中为书页渲染黏土桌面布景。场景脚本导入它并在 Blender 里运行：

    blender --background --factory-startup --python-exit-code 1 --python books/<book>/art/clay/scene.py -- \
        [--only car,car_wheel] [--draft] [--samples 48] [--scale 100] [--device auto|OPTIX|CUDA|HIP|METAL|ONEAPI|CPU]
    uv run --with numpy python3 claykit.py --selftest      # 不需要 Blender，检查下面的记账逻辑

方法（plate、sprite、strip；正交相机；为什么页面移动的 sprite 依然精确；单位、外观参数、渲染时间）见
references/core/clay.md。简而言之：场景用这里的形状与材质（以及 clayprops.py 里的道具）搭一套黏土布景，
然后为页面需要的每张图片调用一次 shot()：

  plate   不含运动部件的布景，一帧（或会循环的道路的一个周期）；
  sprite  一个运动部件单独渲染在透明底片上，并带上它在地面的影子（阴影捕捉器）；
  strip   运动部件的转动部分（轮子、球）或替换姿势，N 帧并排放在一张图里。

页面 x = 100 × Blender x，页面 y = Y0 - 100 × (z cos e + y sin e)，其中 e 为仰角（px()）。1 个 Blender 单位
= 100 页面像素（U）。布景按玩具尺寸搭建：一个人高 1.2 单位，一个拇指按痕约 0.3。

它守住的规则，使一次运行不会让一本书一半旧、一半新：
  - setup(a, set, assets) 用布景的 assets 校验 --only，并拒绝这样的局部运行（--only）：它的相机或灯光与
    该套已发布图片渲染时所用不同（清单按套记录了这些参数）；
  - shot() 在渲染第一帧之前检查条带能否放进 WebP 的 16383 px；--reuse 只在原始帧的渲染规格（帧数、尺寸、
    相机、灯光、画面中的形状与材质）与本次相同时才复用它们；
  - 图片先打包进 --out/.staged/，只有在局部运行的套元数据与已发布版本核对之后，才由 write_manifest() 连同
    清单一起移入 --site；--draft 只写出原始 PNG，别的什么也不写。
每次拒绝都会说明原因并以 1 退出（传入 --python-exit-code 1，场景里的错误也会如此）。

文件：原始 PNG 帧与 spec.json 写入 --out/<asset>/（体积大、私有）；页面加载的内容写入 --site，格式为 WebP
（由 Blender 写出，不用其他工具），其位置与尺寸写在 --site/clay.js（window.CLAY）里。
"""
import math, random, os, sys, json, re, time, argparse, hashlib, shutil
from pathlib import Path
import numpy as np
try:
    import bpy, bmesh
    from mathutils import Vector, noise
except ImportError:          # 纯 Python：只跑 --selftest
    bpy = None

U = 100.0
WEBP_MAX = 16383            # libwebp 的 WEBP_MAX_DIMENSION：更宽或更高的图无法保存
DEVICES = ['OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI']
LOOK = ('engine', 'elev', 'fstop', 'sun', 'sun_dir', 'sun_size', 'ambient', 'look', 'exposure', 'marks')


def die(msg):
    """说明原因并以状态 1 停止（Blender 会把普通的 sys.exit 变成状态 0）。"""
    print(f'claykit: {msg}', file=sys.stderr, flush=True)
    sys.stdout.flush()
    os._exit(1)


def arguments(extra=None, out=None, site=None):
    """套件的参数（以及场景自己的参数，由 extra(ap) 添加）。out 与 site：场景的默认目录。"""
    class Parser(argparse.ArgumentParser):
        def error(self, message): die(message)   # argparse 的 SystemExit 会被 Blender 吞掉
    ap = Parser()
    ap.add_argument('--only', default='', help='逗号分隔的资产列表，指定渲染哪些（默认：整套）')
    ap.add_argument('--engine', default='cycles', choices=['cycles', 'eevee'], help='eevee 没有阴影捕捉器：只能出 plate')
    ap.add_argument('--device', default='AUTO', type=str.upper, choices=['AUTO', 'CPU'] + DEVICES,
                    help='Cycles：auto（按 OPTIX、CUDA、HIP、METAL、ONEAPI 的顺序取第一个有 GPU 的，否则 CPU）、指定其一（没有 GPU 会报错），或 CPU')
    ap.add_argument('--samples', type=int, default=64)
    ap.add_argument('--scale', type=int, default=100, help='页面尺寸的百分比（高密度屏用 200）')
    ap.add_argument('--elev', type=float, default=30.0, help='相机仰角，单位度；页面会从 clay.js 读取它')
    ap.add_argument('--fstop', type=float, default=None, help='越小：近处地面与远处山丘越柔（默认：场景自己的值，否则 0.25）')
    ap.add_argument('--sun', type=float, default=5.0)
    ap.add_argument('--sun-dir', dest='sun_dir', type=lambda v: tuple(map(float, v.split(','))), default=(1.0, 0.22, -0.75),
                    help='阳光传播的方向：x 向右，y 进入布景，z 向上')
    ap.add_argument('--sun-size', dest='sun_size', type=float, default=9.0, help='单位度；越大：影子边缘越柔')
    ap.add_argument('--ambient', type=float, default=0.5)
    ap.add_argument('--look', default='Medium High Contrast')
    ap.add_argument('--exposure', type=float, default=0.3)
    ap.add_argument('--marks', type=float, default=1.0, help='黏土材质表面痕迹的强度')
    ap.add_argument('--quality', type=int, default=82, help='WebP 质量')
    ap.add_argument('--out', default=out, required=out is None, help='原始 PNG 帧（私有、体积大）')
    ap.add_argument('--site', default=site, required=site is None, help='页面加载的内容：WebP 图片与 clay.js')
    ap.add_argument('--reuse', action='store_true', help='复用按同一规格渲染好的原始帧：只重新打包（例如换 --quality）')
    ap.add_argument('--draft', action='store_true', help='只输出 PNG 到 --out：不生成 WebP，不写 clay.js 条目（用于试外观）')
    if extra: extra(ap)
    a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    if a.samples < 1 or a.scale < 1: ap.error('--samples 与 --scale 必须是正数')
    if len(a.sun_dir) != 3 or not all(math.isfinite(v) for v in a.sun_dir) or not any(a.sun_dir): ap.error('--sun-dir 需要三个有限数值，且不能全为 0')
    if not 0 <= a.quality <= 100: ap.error('--quality 必须在 0 到 100 之间')
    if any(not math.isfinite(getattr(a, k)) for k in ('elev', 'sun', 'sun_size', 'ambient', 'exposure', 'marks')): ap.error('外观参数必须是有限数值')
    if a.fstop is not None and (not math.isfinite(a.fstop) or a.fstop <= 0): ap.error('--fstop 必须是正的有限数值')
    return a


def srgb(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c) + (1.0,)


# ---------------------------------------------------------------- 记账（纯 Python：--selftest 会检查）

def look_spec(a):
    """一套图片共用的相机与灯光：在不同参数下渲染的图片无法拼在一起。"""
    return {k: list(v) if isinstance(v, tuple) else v for k, v in ((k, getattr(a, k)) for k in LOOK)}


def unknown(only, assets):
    return sorted(set(only) - set(assets))


def partial_problem(record, spec, only, assets):
    """只运行一套中部分资产时为什么不能继续；可以继续则返回 None。record：清单的 sets[set]。"""
    rest = ', '.join(sorted(set(assets) - set(only))) or '(none)'
    if not record:
        return ('清单里没有记录这套布景当初是怎么渲染的，所以无法把局部运行与已有的图片核对：'
                '请先完整渲染一次整套（去掉 --only）')
    diff = [f'{k} {record["spec"].get(k)!r} -> {v!r}' for k, v in spec.items() if record['spec'].get(k) != v]
    if diff:
        return (f'--only 会用与这套其余部分发布时不同的相机或灯光（{"; ".join(diff)}）渲染部分资产；'
                f'其余资产（{rest}）将无法与之拼合。请完整渲染整套（去掉 --only），'
                f'或沿用已发布的设置')
    return None


def meta_problem(old, meta):
    """局部运行会在它不渲染的图片下面改动的套元数据（车道、锚点、中心）。"""
    return [f'{k}: {old[k]!r} -> {v!r}' for k, v in meta.items() if k in old and old[k] != v]


def strip_size(w, h, n, pct):
    """打包后图片的像素尺寸：Blender 每帧渲染 int(w * pct / 100)，n 帧横向排列。"""
    return w * pct // 100 * n, h * pct // 100


def max_scale(w, h, n, zoom):
    """让条带仍能放进 WebP 限制的最大 --scale（百分比）。"""
    s = 1
    while max(strip_size(w, h, n, int((s + 1) * zoom))) <= WEBP_MAX: s += 1
    return s


def reuse_problem(old, new):
    """原始帧的规格中与本次运行不同的键：这些帧无法按当前资产打包。"""
    if old is None: return ['帧旁边没有 spec.json']
    return [k for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]


def parse_manifest(text):
    m = re.search(r'window\.CLAY\s*=\s*(\{.*\})\s*;', text, re.S)
    if not m: raise ValueError('clay.js 里没有 window.CLAY JSON 对象；拒绝覆盖它')
    return json.loads(m.group(1))


def manifest_text(d):
    return ('// 由 claykit.py（Blender）写出：黏土图片、它们的尺寸与位置。请勿编辑：重新渲染即可。\n'
            'window.CLAY = ' + json.dumps(d, indent=1) + ';\n'
            "// 图片与本文件同目录，无论加载它的页面在哪里\n"
            "if (document.currentScript) CLAY.base = document.currentScript.src.replace(/[^/]*$/, '');\n")


def show_groups(groups, show, catch, unseen, holdout, hold, material):
    """设置每个 group 在某个镜头中的角色。先恢复每个网格自己的材质，再让 holdout 组的网格换上
    holdout 材质（原名字只保留在网格上一次），因此任何镜头顺序都能恢复。material(name) -> 材质。
    返回警告：某个网格同时被一个 holdout 组和一个可见组共用。"""
    for g, objs in groups.items():
        on = g in show or g in catch or g in unseen or g in holdout
        for o in objs:
            o.hide_render = not on
            o.is_shadow_catcher = g in catch
            o.visible_camera = g not in unseen
            me = getattr(o, 'data', None)
            if me is not None and 'mats' in me:
                for i, n in enumerate(me['mats']): me.materials[i] = material(n)
                del me['mats']
    held = set()
    for g in holdout:
        for o in groups.get(g, ()):
            me = o.data
            if 'mats' not in me: me['mats'] = [m.name for m in me.materials]
            for i in range(len(me.materials)): me.materials[i] = hold
            held.add(id(me))
    return [f'{o.name}（group {g}）与一个 holdout 组共用网格，因此也会被挖掉：请给它独立的网格'
            for g, objs in groups.items() if g not in holdout and (g in show or g in catch or g in unseen)
            for o in objs if id(getattr(o, 'data', None)) in held]


# ---------------------------------------------------------------- 场景、灯光、相机

A = None            # 参数
SET = ''            # 套名；ASSETS 是它的全部资产，ONLY 是本次运行的资产
ASSETS, ONLY = [], set()
GROUPS = {}         # 名字 -> [对象]；一个镜头会整组显示、隐藏或设为捕捉器
E = 0.0             # 仰角，弧度
MANIFEST = {}       # 本次打包的内容：名字 -> 页面元数据
T0 = 0.0


def manifest_path():
    return os.path.join(os.path.abspath(A.site), 'clay.js')


def read_manifest():
    p = manifest_path()
    return parse_manifest(Path(p).read_text(encoding='utf-8')) if os.path.exists(p) else {}


def staged():
    return os.path.join(os.path.abspath(A.out), '.staged')


def want(name):
    """本次是否渲染该资产？（整套资产，或 --only 点名的那些）"""
    if name not in ASSETS: die(f'want({name!r})：{name!r} 不在场景 setup() 调用所声明的套 {SET!r} 资产里')
    return not ONLY or name in ONLY


def setup(a, name, assets):
    """检查本次运行，然后设置渲染参数、世界、太阳、相机；清空场景。name：套名；assets：这套的镜头会写出的
    每一张图片（在搭建任何东西之前先按它校验 --only）。"""
    global A, E, SET, ASSETS, ONLY, T0
    T0 = time.time()
    A = a; SET = name; ASSETS = list(assets)
    ONLY = set(filter(None, a.only.split(',')))
    if bad := unknown(ONLY, ASSETS):
        die(f'--only 点名了 {", ".join(bad)}，它们不是套 {name!r} 的资产；该套的资产：{", ".join(ASSETS)}')
    if a.fstop is None: a.fstop = 0.25
    if ONLY and not a.draft:
        p = partial_problem(read_manifest().get('sets', {}).get(name), look_spec(a), ONLY, ASSETS)
        if p: die(f'套 {name!r}：{p}')
    if not a.draft and os.path.isdir(staged()): shutil.rmtree(staged())      # 在 write_manifest() 之前中断的运行留下的
    E = math.radians(a.elev)
    GROUPS.clear(); MATS.clear(); MANIFEST.clear()
    v = bpy.app.version
    print(f'blender {bpy.app.version_string}' + ('' if v >= (5, 0, 0) else '：这套件是在 5.3 上做的；更旧的版本可能没有它设置的 AgX look 和 Principled BSDF 插口'))
    sc = bpy.context.scene
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    if a.engine == 'cycles':
        sc.render.engine = 'CYCLES'
        c = sc.cycles
        c.samples = a.samples; c.use_denoising = True; c.use_adaptive_sampling = True
        c.max_bounces = 6; c.diffuse_bounces = 3; c.glossy_bounces = 2
        c.caustics_reflective = c.caustics_refractive = False
        c.sample_clamp_indirect = 4
        sc.render.use_persistent_data = True
        c.device = 'CPU'
        cp = bpy.context.preferences.addons['cycles'].preferences
        for kind in (DEVICES if a.device == 'AUTO' else [] if a.device == 'CPU' else [a.device]):
            try: cp.compute_device_type = kind
            except TypeError: continue
            cp.get_devices()
            gpus = [d for d in cp.devices if d.type == kind]
            if gpus:
                for d in cp.devices: d.use = d.type == kind
                c.device = 'GPU'
                print(f'cycles：{kind}，GPU {", ".join(d.name for d in gpus)}，{a.samples} 采样')
                break
        if c.device != 'GPU':
            if a.device not in ('AUTO', 'CPU'): die(f'--device {a.device}：这个 Blender 找不到 {a.device} GPU（请用 auto 或 CPU）')
            print(f'cycles：CPU，{a.samples} 采样' + ('（没找到 GPU：耗时可能是 GPU 的数倍）' if a.device == 'AUTO' else ''))
    else:
        sc.render.engine = 'BLENDER_EEVEE'
        sc.eevee.taa_render_samples = a.samples
        sc.eevee.use_raytracing = True
        print('eevee：没有阴影捕捉器，所以 sprite 不带地面影子；用于 plate 和试外观')
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.color_depth = '8'
    sc.render.film_transparent = True
    sc.view_settings.view_transform = 'AgX'
    for lk in (a.look, 'AgX - ' + a.look):
        try: sc.view_settings.look = lk; break
        except TypeError: pass
    else: print(f'look：这个 Blender 里没有 {a.look!r} 这个 look；不使用')
    sc.view_settings.exposure = a.exposure
    w = bpy.data.worlds.new('room'); sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs[0].default_value = srgb('#7f8f88'); bg.inputs[1].default_value = a.ambient   # 黑板的绿压灰后的颜色：一间暗房
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')); sc.collection.objects.link(sun)
    sun.data.energy = a.sun; sun.data.angle = math.radians(a.sun_size); sun.data.color = (1.0, 0.93, 0.82)
    sun.rotation_euler = Vector(a.sun_dir).to_track_quat('-Z', 'Y').to_euler()
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type = 'ORTHO'
    cam.data.clip_start, cam.data.clip_end = 0.1, 400
    cam.rotation_euler = (math.pi / 2 - E, 0, 0)       # 看向布景（+y）并随仰角俯视；它从不转向
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = a.fstop
    cam.data.dof.aperture_blades = 7
    return sc


def elevation(deg):
    """改变后续镜头使用的相机仰角（90：垂直俯视桌面）。"""
    global E
    E = math.radians(deg)
    bpy.context.scene.camera.rotation_euler = (math.pi / 2 - E, 0, 0)


def px(x, y, z, Y0):
    """Blender 点的页面像素坐标；Y0 是深度 0 处地面的页面 y。"""
    return x * U, Y0 - U * (z * math.cos(E) + y * math.sin(E))


def aim(rect, Y0, focus, zoom=1):
    """精确框住页面矩形 (x, y, w, h)；对焦在深度 `focus` 的地面（或点 (x, y, z)）。"""
    sc = bpy.context.scene; cam = sc.camera
    x, y, w, h = rect
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = int(w), int(h), int(A.scale * zoom)
    cam.data.sensor_fit = 'HORIZONTAL'
    cam.data.ortho_scale = w / U
    d = Vector((0, math.cos(E), -math.sin(E)))          # 视线方向
    b = (Y0 - (y + h / 2)) / U                          # 画框中心，落在过原点且垂直于视线的平面上
    P = Vector(((x + w / 2) / U, b * math.sin(E), b * math.cos(E)))
    cam.location = P - d * 150
    cam.data.dof.focus_distance = (Vector(focus if isinstance(focus, tuple) else (0, focus, 0)) - cam.location).dot(d)


def rect_of(objs, Y0, pad=14, shadow=True, ground=0.0):
    """包住这些对象的页面矩形；设置了 shadow 时，也包住它们在地面（平面 z = ground）上沿 --sun-dir 方向
    投下的影子。"""
    xs, ys = [], []
    sun = Vector(A.sun_dir)
    bpy.context.view_layer.update()
    for o in objs:
        if o.type != 'MESH': continue
        for c in o.bound_box:
            p = o.matrix_world @ Vector(c)
            pts = [p]
            if shadow and sun.z < 0: pts.append(p - sun * ((p.z - ground) / sun.z))     # 这个角点的影子落点
            for q in pts:
                x, y = px(q.x, q.y, q.z, Y0); xs.append(x); ys.append(y)
    x0, y0 = math.floor(min(xs) - pad), math.floor(min(ys) - pad)
    return x0, y0, math.ceil(max(xs) + pad) - x0, math.ceil(max(ys) + pad) - y0


def union(rects):
    x0 = min(r[0] for r in rects); y0 = min(r[1] for r in rects)
    return x0, y0, max(r[0] + r[2] for r in rects) - x0, max(r[1] + r[3] for r in rects) - y0


def turn_frames(axles, n):
    """绕 y 轴转一整圈的 n 帧（车轮轴、球心）：正值向 +x 滚动。"""
    def pose(i):
        def f():
            for ax in axles: ax.rotation_euler = (0, 2 * math.pi * i / n, 0)
        return f
    return [(i, pose(i)) for i in range(n)]


def swap_frames(sets):
    """替换帧：第 i 帧显示 sets[i]（对象列表），隐藏其余。"""
    def pick(i):
        def f():
            for j, objs in enumerate(sets):
                for o in objs: o.hide_render = j != i
        return f
    return [(i, pick(i)) for i in range(len(sets))]


def group(name, *objs):
    GROUPS.setdefault(name, []).extend(objs)
    return objs[0] if len(objs) == 1 else objs


def fingerprint():
    """相机所见与照明方式的哈希：渲染中的对象及其形状、位置与材质，相机与灯光。指纹相同的两次运行会渲染出
    相同的帧。"""
    h = hashlib.sha1()
    sc = bpy.context.scene
    bpy.context.view_layer.update()
    for o in sorted(sc.objects, key=lambda o: o.name):
        # 空物体与骨架不绘制（先前条带把轴转过的角度不应改变后续镜头的哈希）
        if o.hide_render or o.type in ('EMPTY', 'ARMATURE', 'LATTICE', 'SPEAKER', 'LIGHT_PROBE'): continue
        h.update(f'{o.name}|{o.type}|{o.visible_camera}|{o.is_shadow_catcher}|{o.visible_shadow}'.encode())
        h.update(np.round(np.array(o.matrix_world, 'f'), 4).tobytes())
        if o.type == 'MESH':
            me = o.data; co = np.empty(len(me.vertices) * 3, 'f'); me.vertices.foreach_get('co', co)
            h.update(co.tobytes())
            for field, collection in (('vertex_index', me.loops), ('material_index', me.polygons)):
                data = np.empty(len(collection), 'i'); collection.foreach_get(field, data); h.update(data.tobytes())
            for attr in me.color_attributes:
                data = np.empty(len(attr.data) * 4, 'f'); attr.data.foreach_get('color', data); h.update(data.tobytes())
            for m in me.materials: h.update(_material_key(m).encode())
        elif o.type in ('LIGHT', 'CAMERA'):
            d = o.data
            h.update(repr([getattr(d, k, None) for k in ('energy', 'angle', 'shadow_soft_size', 'size', 'ortho_scale')]).encode())
            if o.type == 'LIGHT': h.update(repr(tuple(d.color)).encode())
    if sc.camera: h.update(repr((sc.camera.data.dof.focus_distance, sc.camera.data.dof.aperture_fstop)).encode())
    if sc.world: h.update(_material_key(sc.world).encode())
    return h.hexdigest()


def _material_key(m):
    if m is None: return 'none'
    out = [m.name]
    if m.node_tree:
        for n in m.node_tree.nodes:
            out.append(n.bl_idname)
            for i in n.inputs:
                v = getattr(i, 'default_value', None)
                try: out.append(repr(tuple(v)) if hasattr(v, '__len__') else repr(v))
                except TypeError: out.append(repr(v))
            if n.bl_idname == 'ShaderNodeValToRGB': out += [repr((e.position, tuple(e.color))) for e in n.color_ramp.elements]
        out += [repr((l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)) for l in m.node_tree.links]
    return '/'.join(out)


def source_spec():
    """保守的缓存失效依据：回调代码与套件改动，包括导入的道具构建函数。"""
    paths = {Path(__file__).resolve()}
    for module in (sys.modules.get('__main__'), sys.modules.get('clayprops')):
        if getattr(module, '__file__', None): paths.add(Path(module.__file__).resolve())
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def environment_spec():
    """整套布景实际的视线方向与照明，包括场景在 setup() 之后做的覆盖。"""
    sc = bpy.context.scene
    return {'elevation': E, 'camera_rotation': list(sc.camera.rotation_euler),
            'world': _material_key(sc.world),
            'lights': [[o.name, o.data.type, list(o.location), list(o.rotation_euler), list(o.data.color),
                        o.data.energy, o.data.angle if o.data.type == 'SUN' else o.data.shadow_soft_size]
                       for o in sorted(sc.objects, key=lambda o: o.name) if o.type == 'LIGHT' and not o.hide_render]}


def shot(name, rect, Y0, focus_y, show, catch=(), unseen=(), frames=None, anchor=None, extra=None, zoom=1, round_=None, holdout=()):
    """渲染一个资产并为页面准备好（由 write_manifest() 发布）。

    show：相机可见的 group。catch：只捕捉影子的 group（sprite 下面的地面）。unseen：参与照明与投影但相机
    看不见的 group（拍车轮时的卡车车身）。holdout：挡住身后内容、自身又被从画面中挖掉的 group（动物游泳的
    水面：水下的半身不画）。其余 group 都不在渲染里。frames：[(key, fn)]：条带；fn() 摆出该帧。
    anchor：sprite 放置所依据的页面点 (x, y)；clay.js 会得到它在图内的偏移。extra：写给页面的更多字段
    （车轮半径、道路周期）。zoom：按页面尺寸的多少倍渲染（页面相机会推近的图片）。round_=(r0, r1)：在锚点
    周围 r0 到 r1 页面像素之间把 alpha 渐隐到 0（页面会旋转的 sprite：矩形边缘会露出捕捉器淡淡影子的结束处）。"""
    if name not in ASSETS: die(f'shot({name!r})：不在场景 setup() 调用所声明的套 {SET!r} 资产里')
    if bad := unknown(set(show) | set(catch) | set(unseen) | set(holdout), GROUPS):
        die(f'shot {name}：未知的 group {", ".join(bad)}；可用的是：{", ".join(GROUPS)}')
    sc = bpy.context.scene
    x, y, w, h = rect = tuple(int(round(v)) for v in rect)
    frames = frames or [(0, None)]
    n, pct = len(frames), int(A.scale * zoom)
    W, H = strip_size(w, h, n, pct)
    if min(W, H) < 1: die(f'shot {name}：在 {pct}% 下画框只有零像素（{w}x{h} 页面像素）')
    if not A.draft and max(W, H) > WEBP_MAX:
        die(f'shot {name}：{w}x{h} 页面像素的 {n} 帧在 {pct}% 下打包成 {W}x{H} px，超过 WebP 的 {WEBP_MAX} px 上限；'
            f'没有渲染任何东西。请用 --scale {max_scale(w, h, n, zoom)} 或更小的值、减少帧数，或降低 zoom')
    if ONLY and not A.draft:
        record = read_manifest().get('sets', {}).get(SET, {})
        if record.get('environment') != environment_spec():
            die(f'套 {SET}：实际的相机方向或照明变了；请完整渲染整套（去掉 --only）')
    for warning in show_groups(GROUPS, show, catch, unseen, holdout, HOLD(), lambda m: bpy.data.materials[m]):
        print(f'shot {name}：{warning}')
    aim(rect, Y0, focus_y, zoom)
    raw = os.path.join(os.path.abspath(A.out), name); os.makedirs(raw, exist_ok=True)
    poses = []
    for _, fn in frames:
        if fn: fn()
        poses.append(fingerprint())
    spec = {'rect': [x, y, w, h], 'pct': pct, 'frames': [str(k) for k, _ in frames], 'samples': A.samples,
            'engine': A.engine, 'look': look_spec(A), 'round': list(round_ or ()), 'anchor': list(anchor or ()),
            'blender': bpy.app.version_string, 'source': source_spec(), 'poses': poses}
    spec_file = os.path.join(raw, 'spec.json')
    files = [os.path.join(raw, f'{i:03d}.png') for i in range(n)]
    keep = set()
    if A.reuse:
        old = json.loads(Path(spec_file).read_text(encoding='utf-8')) if os.path.exists(spec_file) else None
        if diff := reuse_problem(old, spec):
            die(f'shot {name} --reuse：{raw} 里的原始帧不是按此规格渲染的（{", ".join(diff)} 不同）；'
                '请重新渲染它们（去掉 --reuse）')
        keep = {f for f in files if os.path.exists(f)}
        if len(keep) != n: die(f'shot {name} --reuse：缺少 {n - len(keep)} 张原始帧；请重新渲染（去掉 --reuse）')
        print(f'shot {name}：复用 {n} 张原始帧中的 {len(keep)} 张（规格相同）')
    if os.path.exists(spec_file) and not keep: os.remove(spec_file)    # 将要改动的帧：先删掉它们的规格
    t0 = time.time()
    for f, (key, fn) in zip(files, frames):
        if f in keep: continue
        if fn: fn()
        sc.render.filepath = f
        bpy.ops.render.render(write_still=True)
    Path(spec_file).write_text(json.dumps(spec, indent=1), encoding='utf-8')
    dt = time.time() - t0
    print(f'shot {name}：页面像素 {w}x{h}，{pct}%，{n} 帧，打包为 {W}x{H} px（解码后 {W * H * 4 / 2**20:.1f} MiB），'
          f'渲染耗时 {dt:.1f} 秒（每帧 {dt / n:.1f} 秒），原始帧在 {raw}', flush=True)
    if A.draft: return files
    os.makedirs(staged(), exist_ok=True)
    dst = os.path.join(staged(), name + '.webp')
    pack(files, dst, (anchor[0] - x, anchor[1] - y, *round_, w) if round_ else None, (W // n, H))
    m = {'w': w, 'h': h, 'x': x, 'y': y}
    if anchor: m.update(x=round(x - anchor[0], 2), y=round(y - anchor[1], 2))   # 图片左上角相对锚点的位置
    if n > 1: m['n'] = n
    if extra: m.update(extra)
    MANIFEST[name] = m
    print(f'shot {name}：已暂存 {os.path.getsize(dst) / 1024:.0f} KB')
    return files


def pack(files, dst, round_=None, size=None):
    """把各帧横向拼成一张 WebP（保留 alpha），由 Blender 自己写出：不需要其他工具。
    round_ = (cx, cy, r0, r1, page_w)：以帧左上角为原点，在页面像素 (cx, cy) 周围对 alpha 做圆形羽化。
    size：每一帧必须具有的 (w, h)。"""
    n = len(files)
    ims = [bpy.data.images.load(f) for f in files]
    sizes = {tuple(im.size) for im in ims}
    if len(sizes) > 1 or (size and sizes != {tuple(size)}):
        die(f'pack {dst}：各帧为 {sorted(sizes)} px，期望 {size}：请重新渲染')
    w, h = ims[0].size
    out = np.empty((h, w * n, 4), 'f')
    for i, im in enumerate(ims):
        buf = np.empty(w * h * 4, 'f'); im.pixels.foreach_get(buf)
        out[:, i * w:(i + 1) * w] = buf.reshape(h, w, 4)
        bpy.data.images.remove(im)
    if round_:
        cx, cy, r0, r1, pw = round_; k = w / pw                      # 每页面像素对应多少图片像素
        yy, xx = np.mgrid[0:h, 0:w]
        d = np.hypot(xx + .5 - cx * k, (h - 1 - yy) + .5 - cy * k) / k   # Blender 的行是从下往上
        f = np.clip((r1 - d) / (r1 - r0), 0, 1)
        for i in range(n): out[:, i * w:(i + 1) * w, 3] *= f            # 载入的 PNG 是直通 alpha：只乘 alpha
    o = bpy.data.images.new('pack', w * n, h, alpha=True)
    o.pixels.foreach_set(out.ravel())
    o.filepath_raw = dst; o.file_format = 'WEBP'
    o.save(quality=A.quality)
    bpy.data.images.remove(o)


def write_manifest(meta):
    """发布本次运行：把暂存的 WebP 移入 --site，并把它们的条目与套元数据（页面读取的车道、锚点）合并进
    --site/clay.js（window.CLAY），同时记录它们共用的相机与灯光。"""
    took = time.time() - T0
    if A.draft:
        print(f'draft：没有发布任何内容；PNG 帧在 {os.path.abspath(A.out)}（总计 {took:.0f} 秒）'); return
    if not MANIFEST:
        print(f'套 {SET}：没有渲染任何资产，{manifest_path()} 未改动'); return
    if skipped := sorted(set(ONLY or ASSETS) - MANIFEST.keys()):
        die(f'套 {SET}：已声明但未渲染：{", ".join(skipped)}；没有发布任何内容')
    old = read_manifest()
    if ONLY and (diff := meta_problem(old, meta)):
        die(f'套 {SET}：这次局部运行改动了它并未渲染的图片下面的套元数据（{"; ".join(diff)}）；'
            f'没有发布任何内容（新图片在 {staged()}）。请完整渲染整套（去掉 --only）')
    sets = old.setdefault('sets', {})
    rec = sets.get(SET) if ONLY else None
    sets[SET] = {'spec': look_spec(A), 'environment': environment_spec(), 'assets': ASSETS,
                 'rendered': {**(rec or {}).get('rendered', {}), **{k: {'blender': bpy.app.version_string, 'samples': A.samples,
                              'scale': A.scale, 'device': bpy.context.scene.cycles.device if A.engine == 'cycles' else 'eevee'} for k in MANIFEST}}}
    old.update(meta)
    old.setdefault('img', {}).update(MANIFEST)
    site = os.path.abspath(A.site); os.makedirs(site, exist_ok=True)
    for name in MANIFEST: shutil.move(os.path.join(staged(), name + '.webp'), os.path.join(site, name + '.webp'))
    tmp = manifest_path() + '.tmp'
    Path(tmp).write_text(manifest_text(old), encoding='utf-8'); os.replace(tmp, manifest_path())
    shutil.rmtree(staged(), ignore_errors=True)
    print(f'clay.js：套 {SET} 的 {len(MANIFEST)} 个资产已发布到 {site}，共 {len(old["img"])} 个；总计 {took:.0f} 秒（搭建、渲染、打包）')


# ---------------------------------------------------------------- 材质

def HOLD():
    """holdout 材质：把它的表面从画面中挖掉（alpha 0），并挡住其后的东西。"""
    m = bpy.data.materials.get('holdout')
    if m: return m
    m = bpy.data.materials.new('holdout'); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    h = nt.nodes.new('ShaderNodeHoldout'); o = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(h.outputs[0], o.inputs['Surface'])
    return m


MATS = {}
SPECKS = ['#f4a48c', '#86c9e8', '#f3c95c', '#ece8dc', '#8fd6b0', '#bba8ee']   # 其他黏土颜色的碎屑

def _m(N, L, op, a, b=None):
    n = N.new('ShaderNodeMath'); n.operation = op
    for i, v in enumerate((a, b)):
        if v is None: continue
        if isinstance(v, (int, float)): n.inputs[i].default_value = v
        else: L.new(v, n.inputs[i])
    return n.outputs[0]


def clay(name, hexcol, rough=0.5, sss=0.08, marks=1.0, specks=1.0, period=0.0, feat=1.0, emit=0.0, stipple=0.0, prints=1.0, vcol=False, spec=0.45):
    """橡皮泥：颜色会缓慢起伏，有拇指大小的按痕、工具划痕、成片的粗糙指纹、几粒其他颜色的碎屑，以及柔和的
    蜡质光泽。

    spec：蜡质光泽（0.45）；光线从相机一侧照来并会反回镜头的地方取接近 0 的值。
    vcol：颜色取自网格的颜色属性 'col'（地球的海、陆、冰），此时 hexcol 不用。
    stipple：用硬毛刷在表面点满（草地）。prints：指纹的强度。
    period：用于沿 x 重复的地面（会首尾相接的道路底板）：痕迹每 `period` 单位重复一次且没有接缝
    （x 在第四个噪声维度上绕成圆）。feat：痕迹的大小（2 = 大两倍）。"""
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name); MATS[name] = m
    m.use_nodes = True
    nt = m.node_tree; N, L = nt.nodes, nt.links
    b = N['Principled BSDF']
    base = srgb(hexcol)
    tc = N.new('ShaderNodeTexCoord')
    P = tc.outputs['Object']; W4 = None
    if period:
        sep = N.new('ShaderNodeSeparateXYZ'); L.new(P, sep.inputs[0])
        th = _m(N, L, 'MULTIPLY', sep.outputs[0], 2 * math.pi / period); R = period / (2 * math.pi)
        cx = N.new('ShaderNodeCombineXYZ')
        L.new(_m(N, L, 'MULTIPLY', _m(N, L, 'COSINE', th), R), cx.inputs[0]); L.new(sep.outputs[1], cx.inputs[1]); L.new(sep.outputs[2], cx.inputs[2])
        P = cx.outputs[0]; W4 = _m(N, L, 'MULTIPLY', _m(N, L, 'SINE', th), R)

    def tex(kind, scale, vec=None, **kw):
        n = N.new(kind)
        if W4 is not None:
            if kind == 'ShaderNodeTexNoise': n.noise_dimensions = '4D'
            else: n.voronoi_dimensions = '4D'
            L.new(W4, n.inputs['W'])
        n.inputs['Scale'].default_value = scale / feat
        for k, v in kw.items(): n.inputs[k].default_value = v
        L.new(vec or P, n.inputs['Vector'])
        return n
    drift = tex('ShaderNodeTexNoise', 1.6, Detail=3.0)
    mix = N.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    mix.inputs[6].default_value = tuple(v * 0.82 for v in base[:3]) + (1,)
    mix.inputs[7].default_value = tuple(min(1, v * 1.12 + 0.004) for v in base[:3]) + (1,)
    L.new(drift.outputs['Fac'], mix.inputs['Factor'])
    col = mix.outputs[2]
    if vcol:
        at = N.new('ShaderNodeAttribute'); at.attribute_name = 'col'
        vm = N.new('ShaderNodeMix'); vm.data_type = 'RGBA'; vm.blend_type = 'MULTIPLY'; vm.inputs['Factor'].default_value = 1.0
        mix.inputs[6].default_value = (0.8, 0.8, 0.8, 1); mix.inputs[7].default_value = (1.1, 1.1, 1.1, 1)
        L.new(at.outputs['Color'], vm.inputs[6]); L.new(col, vm.inputs[7])
        col = vm.outputs[2]
    if specks:   # 碎屑：几个 Voronoi 格，每格取一种其他黏土的颜色
        vor = tex('ShaderNodeTexVoronoi', 8.0)
        ramp = N.new('ShaderNodeValToRGB'); ramp.color_ramp.interpolation = 'CONSTANT'
        els = ramp.color_ramp.elements
        els[0].position = 0; els[0].color = srgb(SPECKS[0]); els[1].position = 1 / 6; els[1].color = srgb(SPECKS[1])
        for i in range(2, 6): e = els.new(i / 6); e.color = srgb(SPECKS[i])
        sepc = N.new('ShaderNodeSeparateColor'); L.new(vor.outputs['Color'], sepc.inputs[0])
        L.new(sepc.outputs[0], ramp.inputs[0])
        dot = _m(N, L, 'LESS_THAN', vor.outputs['Distance'], 0.12)                # 碎屑大小，按格计
        rare = _m(N, L, 'GREATER_THAN', sepc.outputs[1], 1 - 0.03 * specks)      # 每三十格才有一格有
        mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'
        L.new(_m(N, L, 'MULTIPLY', dot, rare), mx.inputs['Factor']); L.new(col, mx.inputs[6]); L.new(ramp.outputs[0], mx.inputs[7])
        col = mx.outputs[2]
    L.new(col, b.inputs['Base Color'])
    rn = tex('ShaderNodeTexNoise', 5.0)
    rr = N.new('ShaderNodeMapRange'); rr.inputs['To Min'].default_value = rough - 0.1; rr.inputs['To Max'].default_value = rough + 0.12
    L.new(rn.outputs['Fac'], rr.inputs['Value']); L.new(rr.outputs['Result'], b.inputs['Roughness'])
    b.inputs['Specular IOR Level'].default_value = spec
    b.inputs['Subsurface Weight'].default_value = sss
    b.inputs['Subsurface Scale'].default_value = 0.06
    b.inputs['Subsurface Radius'].default_value = (1.0, 0.5, 0.35)
    if emit:
        L.new(col, b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = emit
    k = marks * A.marks
    prev = None

    def bump(h, strength, dist):
        nonlocal prev
        bn = N.new('ShaderNodeBump'); bn.inputs['Strength'].default_value = strength; bn.inputs['Distance'].default_value = dist * feat
        L.new(h, bn.inputs['Height'])
        if prev is not None: L.new(prev, bn.inputs['Normal'])
        prev = bn.outputs['Normal']
    if k > 0:
        bump(tex('ShaderNodeTexNoise', 3.2, Detail=1.5).outputs['Fac'], 0.9 * k, 0.03)     # 指纹按痕，直径约三分之一单位
        mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1, 1, 6); mp.inputs['Rotation'].default_value = (0.4, 0.9, 0.2)
        L.new(P, mp.inputs['Vector'])
        bump(tex('ShaderNodeTexNoise', 9.0, vec=mp.outputs['Vector'], Detail=1.0, Roughness=0.3).outputs['Fac'], 0.5 * k, 0.02)   # 工具划痕
        warp = tex('ShaderNodeTexNoise', 6.0)                                              # 指纹：以点为中心的环，成片出现
        wv = N.new('ShaderNodeVectorMath'); wv.operation = 'MULTIPLY_ADD'; wv.inputs[1].default_value = (0.08, 0.08, 0.08)
        L.new(warp.outputs['Color'], wv.inputs[0]); L.new(P, wv.inputs[2])
        vor = tex('ShaderNodeTexVoronoi', 2.2, vec=wv.outputs['Vector'])
        ring = _m(N, L, 'SINE', _m(N, L, 'MULTIPLY', vor.outputs['Distance'], 2 * math.pi / 0.085))   # 按格计：页面尺寸下脊线相距约 4 px
        patch = tex('ShaderNodeTexNoise', 1.8)
        pr = N.new('ShaderNodeMapRange'); pr.inputs['From Min'].default_value = 0.56; pr.inputs['From Max'].default_value = 0.7
        L.new(patch.outputs['Fac'], pr.inputs['Value'])
        if prints: bump(_m(N, L, 'MULTIPLY', ring, pr.outputs['Result']), 0.16 * k * prints, 0.006)
        if stipple: bump(tex('ShaderNodeTexNoise', 55.0 * feat, Detail=2.0, Roughness=0.7).outputs['Fac'], stipple * k, 0.012 / feat)
    if prev is not None: L.new(prev, b.inputs['Normal'])
    return m


# ---------------------------------------------------------------- 形状

def rbox_mesh(size, r, d=0.06):
    """带圆角的长方体，均匀四边形网格，顶点间距约 d。r = 最短边的一半：药丸形或球。"""
    n = [max(2, round(s / d)) for s in size]
    h = [s / 2 for s in size]
    r = min(r, min(h))
    bm = bmesh.new(); V = {}

    def v(key):
        if key not in V:
            p = [-h[a] + size[a] * key[a] / n[a] for a in range(3)]
            c = [max(-(h[a] - r), min(h[a] - r, p[a])) for a in range(3)]
            dv = Vector(p) - Vector(c)
            V[key] = bm.verts.new(Vector(c) + dv.normalized() * r if dv.length > 1e-9 else p)
        return V[key]
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for side in (0, n[a]):
            for i in range(n[b]):
                for j in range(n[c]):
                    q = []
                    for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        key = [0, 0, 0]; key[a] = side; key[b] = i + di; key[c] = j + dj
                        q.append(v(tuple(key)))
                    bm.faces.new(q if side else q[::-1])
    me = bpy.data.meshes.new('rbox'); bm.to_mesh(me); bm.free()
    return me


def lathe_mesh(prof, d=0.06):
    """绕 z 轴旋成的形状：prof = [(z, r), ...] 从下到上，端点 r 为 0 时封口。重采样到约 d 的间距。"""
    pts = [prof[0]]
    for (z0, r0), (z1, r1) in zip(prof, prof[1:]):
        k = max(1, round(math.hypot(z1 - z0, r1 - r0) / d))
        pts += [(z0 + (z1 - z0) * i / k, r0 + (r1 - r0) * i / k) for i in range(1, k + 1)]
    seg = max(8, round(2 * math.pi * max(r for _, r in pts) / d))
    bm = bmesh.new()
    rings = [[bm.verts.new((0, 0, z))] if r < 1e-6 else [bm.verts.new((r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg), z)) for i in range(seg)] for z, r in pts]
    for a, c in zip(rings, rings[1:]):
        if len(a) == 1 and len(c) == 1: continue
        for i in range(seg):
            j = (i + 1) % seg
            if len(a) == 1: bm.faces.new((a[0], c[i], c[j]))
            elif len(c) == 1: bm.faces.new((a[i], c[0], a[j]))
            else: bm.faces.new((a[i], c[i], c[j], a[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new('lathe'); bm.to_mesh(me); bm.free()
    return me


def finish(me, lump=0.03, dents=6, seed=0, dent_r=(0.12, 0.26), lump_size=0.7, keep=None):
    """像捏黏土一样推挤网格：先是大块的缓慢起伏（会改变轮廓），再是拇指按痕：压出一个凹陷，边缘略微隆起。
    keep(points) -> 布尔数组：保持不动的顶点（例如平板的底面）。"""
    rnd = random.Random(seed)
    n = len(me.vertices)
    co = np.empty(n * 3, 'f'); me.vertices.foreach_get('co', co); co = co.reshape(n, 3)
    no = np.empty(n * 3, 'f'); me.vertices.foreach_get('normal', no); no = no.reshape(n, 3)
    off = Vector((rnd.uniform(0, 50), rnd.uniform(0, 50), rnd.uniform(0, 50)))
    disp = np.zeros((n, 3), 'f')
    if lump:
        f = np.array([noise.noise(Vector(p) / lump_size + off) + 0.4 * noise.noise(Vector(p) / (lump_size * 0.35) - off) for p in co], 'f')
        disp += no * (f * lump)[:, None]
    for _ in range(dents):
        i = rnd.randrange(n); c = co[i]; nc = no[i]
        r = rnd.uniform(*dent_r); depth = r * rnd.uniform(0.18, 0.3)
        d = np.linalg.norm(co - c, axis=1)
        near = (no @ nc) > 0.2                     # only the side the thumb is on
        hollow = np.exp(-(d / r) ** 2) - 0.3 * np.exp(-((d - 1.5 * r) / (0.45 * r)) ** 2)
        disp -= nc * (depth * hollow * near)[:, None]
    if keep is not None: disp[keep(co)] = 0
    me.vertices.foreach_set('co', (co + disp).ravel())
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.update()
    return me


def part(name, me, mat, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), parent=None, **fin):
    """一个黏土部件：把网格推挤一下（finish）再放好。返回对象。"""
    fin.setdefault('seed', sum(map(ord, name)))
    finish(me, **fin)
    o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    o.location = loc; o.rotation_euler = rot; o.scale = scale; o.parent = parent
    me.materials.append(mat)
    return o


def box(name, size, mat, loc=(0, 0, 0), r=0.12, d=0.06, **kw):
    return part(name, rbox_mesh(size, r, d), mat, loc, **kw)


def ball(name, r, mat, loc=(0, 0, 0), squash=(1, 1, 1), d=0.05, **kw):
    """一个球，或用 squash (x, y, z) 压成的卵石。"""
    me = rbox_mesh((2 * r, 2 * r, 2 * r), r, d)
    for v in me.vertices: v.co = Vector((v.co.x * squash[0], v.co.y * squash[1], v.co.z * squash[2]))
    return part(name, me, mat, loc, **kw)


def roll(name, p0, p1, r, mat, d=0.05, **kw):
    """从 p0 到 p1 的一根搓出来的黏土条，两端圆头。"""
    p0, p1 = Vector(p0), Vector(p1); v = p1 - p0; ln = v.length
    prof = [(-r, 0)] + [(-r * math.cos(a), r * math.sin(a)) for a in (math.pi * i / 8 for i in range(1, 4))] + [(0, r), (ln, r)] + \
           [(ln + r * math.sin(a), r * math.cos(a)) for a in (math.pi * i / 8 for i in range(1, 4))] + [(ln + r, 0)]
    kw.setdefault('lump', r * 0.12); kw.setdefault('dents', 0)
    return part(name, lathe_mesh(prof, d), mat, p0, v.to_track_quat('Z', 'Y').to_euler(), **kw)


def empty(name, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None); bpy.context.scene.collection.objects.link(e)
    e.location = loc; e.parent = parent
    return e


def copy(o, loc, parent=None):
    """在别处复制一份链接对象（同一网格与痕迹）：可重复的景物。"""
    c = bpy.data.objects.new(o.name, o.data); bpy.context.scene.collection.objects.link(c)
    c.location = loc; c.rotation_euler = o.rotation_euler; c.scale = o.scale; c.parent = parent
    return c


def slab(name, x0, x1, y0, y1, top, mat, thick=0.3, d=0.1, wobble=0.03, period=0.0, lump=0.012, seed=0):
    """在桌上擀平的黏土：从 x0 到 x1、y0 到 y1 的一张，顶面在 z = top，边缘像手工切出（起伏量为 `wobble`），
    表面微微不平。给了 period 时，起伏与鼓包沿 x 重复。"""
    nx, ny = max(2, round((x1 - x0) / d)), max(2, round((y1 - y0) / d))
    rnd = random.Random(seed + 11)
    ph = [rnd.uniform(0, 6.28) for _ in range(8)]
    W = period or (x1 - x0) * 1.37

    def wave(x, k):      # 每 W 重复一次的起伏
        return sum(math.sin(2 * math.pi * f * x / W + ph[k + i]) / (i + 1.5) for i, f in enumerate((3, 7, 13)))
    bm = bmesh.new()
    g = [[None] * (ny + 1) for _ in range(nx + 1)]
    for i in range(nx + 1):
        x = x0 + (x1 - x0) * i / nx
        ya, yb = y0 + wobble * wave(x, 0), y1 + wobble * wave(x, 3)
        for j in range(ny + 1):
            v = j / ny; y = ya + (yb - ya) * v
            edge = min(v, 1 - v) * (yb - ya)                      # 切边处做圆角
            if not period: edge = min(edge, x - x0, x1 - x)       # 不重复的一整块两端也要收边
            z = top - 0.5 * thick * max(0, 1 - edge / (0.5 * thick)) ** 2
            z += lump * (math.sin(2 * math.pi * 5 * x / W + ph[6] + 3 * v) + math.sin(2 * math.pi * 11 * x / W + ph[7] - 5 * v)) * min(1, edge / 0.3)
            g[i][j] = bm.verts.new((x, y, z))
    for i in range(nx):
        for j in range(ny): bm.faces.new((g[i][j], g[i + 1][j], g[i + 1][j + 1], g[i][j + 1]))
    rim = [[g[i][0] for i in range(nx + 1)], [g[i][ny] for i in range(nx + 1)]]      # 切开的侧边，一直落到桌面
    if not period: rim += [[g[0][j] for j in range(ny + 1)], [g[nx][j] for j in range(ny + 1)]]
    for row in rim:
        low = [bm.verts.new((v.co.x, v.co.y, top - thick)) for v in row]
        for i in range(len(row) - 1): bm.faces.new((row[i], low[i], low[i + 1], row[i + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    me.materials.append(mat)
    return o


def fuse(meshes, voxel=0.03, smooth=8):
    """把几个黏土形状压成一块：对它们的并集做体素重网格并平滑，就像拇指抹平接缝。meshes：已经位于同一空间的
    网格数据。返回新网格（输入会被移除）。"""
    bm = bmesh.new()
    for me in meshes: bm.from_mesh(me); bpy.data.meshes.remove(me)
    tmp = bpy.data.meshes.new('fuse'); bm.to_mesh(tmp); bm.free()
    o = bpy.data.objects.new('fuse', tmp); bpy.context.scene.collection.objects.link(o)
    r = o.modifiers.new('remesh', 'REMESH'); r.mode = 'VOXEL'; r.voxel_size = voxel; r.use_smooth_shade = True
    s = o.modifiers.new('smooth', 'SMOOTH'); s.iterations = smooth; s.factor = 0.6
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    bpy.data.objects.remove(o); bpy.data.meshes.remove(tmp)
    return me


def moved(me, dx=0, dy=0, dz=0, taper=None):
    """移动网格顶点；taper=(z0, z1, k)：在 z0 到 z1 之间向顶部把 x、y 收缩 k（汽车的玻璃车厢）。"""
    for v in me.vertices:
        x, y, z = v.co
        if taper:
            z0, z1, k = taper; f = 1 - k * min(1, max(0, (z - z0) / (z1 - z0)))
            x, y = x * f, y * f
        v.co = (x + dx, y + dy, z + dz)
    return me


def ribbon(name, pts, half, z, mat, closed=False, d=0.08, lump=0.006, seed=0):
    """沿 (x, y) 折线、高度 z 的一条半宽 `half` 的扁平黏土带（俯视的道路），边缘向下圆到桌面。"""

    P = [Vector((x, y, 0)) for x, y in pts]
    out = []                                  # 重采样到约 d 的间距
    for a_, b_ in zip(P, P[1:] + ([P[0]] if closed else [])):
        k = max(1, round((b_ - a_).length / d))
        out += [a_.lerp(b_, i / k) for i in range(k)]
    if not closed: out.append(P[-1])
    n = len(out); bm = bmesh.new(); rows = []
    prof = [(-1.0, -0.6), (-0.9, 0.0), (0.9, 0.0), (1.0, -0.6)]   # 横截面：(偏移 / half, 高度 / 0.05)
    for i, p in enumerate(out):
        q0, q1 = out[(i - 1) % n] if (closed or i) else p, out[(i + 1) % n] if (closed or i < n - 1) else p
        t = (q1 - q0).normalized(); nrm = Vector((-t.y, t.x, 0))
        rows.append([bm.verts.new(p + nrm * (half * u) + Vector((0, 0, z + 0.05 * h))) for u, h in prof])
    for i in range(n if closed else n - 1):
        a_, b_ = rows[i], rows[(i + 1) % n]
        for j in range(len(prof) - 1): bm.faces.new((a_[j], b_[j], b_[j + 1], a_[j + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    return part(name, me, mat, lump=lump, dents=0, seed=seed)


# ---------------------------------------------------------------- 自检（纯 Python，不需要 Blender）

def selftest():
    """用编造的输入检查上面的保护：每个用例都是曾经真实出过的一种错（references/core/clay.md）。"""
    class Mat:
        def __init__(s, name): s.name = name

    class Mesh(dict):                # 一个网格：自定义属性与材质槽
        def __init__(s, *names): super().__init__(); s.materials = [Mat(n) for n in names]

    class Obj:
        def __init__(s, name, data): s.name, s.data = name, data
    mats = {n: Mat(n) for n in ('water', 'tile', 'holdout')}
    water, deck = Obj('water', Mesh('water')), Obj('deck', Mesh('tile'))
    groups = {'water': [water], 'deck': [deck]}
    sh = lambda **k: show_groups(groups, k.get('show', ()), (), (), k.get('holdout', ()), mats['holdout'], mats.__getitem__)
    # 连续两次 holdout，然后让水面可见：它拿回自己的材质（此前一直保持 holdout）
    sh(show=['deck'], holdout=['water']); sh(show=['deck'], holdout=['water'])
    assert [m.name for m in water.data.materials] == ['holdout'] and water.data['mats'] == ['water']
    sh(show=['water', 'deck'])
    assert [m.name for m in water.data.materials] == ['water'] and 'mats' not in water.data and water.hide_render is False
    # 可见组里链接共享水面网格的副本也会被一起挖掉：要出警告，不能沉默
    groups['pond'] = [Obj('pond', water.data)]
    assert sh(show=['pond'], holdout=['water']) == ['pond（group pond）与一个 holdout 组共用网格，因此也会被挖掉：请给它独立的网格']
    sh(show=['pond']); assert water.data.materials[0].name == 'water'

    # --only 里出现套中不存在的名字就报错，无论单独出现还是混在正确名字里
    assert unknown({'trcuk'}, ['truck', 'car']) == ['trcuk'] and unknown({'truck', 'trcuk'}, ['truck', 'car']) == ['trcuk']
    assert unknown({'truck'}, ['truck', 'car']) == []

    # 换了相机或灯光的局部运行、或没有记录可核对的局部运行会被拒绝；参数相同的则放行
    class Args: pass
    a = Args()
    for k, v in zip(LOOK, ('cycles', 30.0, 0.26, 5.0, (1.0, 0.22, -0.75), 9.0, 0.5, 'Medium High Contrast', 0.3, 1.0)): setattr(a, k, v)
    rec = {'spec': look_spec(a), 'assets': ['road', 'truck', 'car']}
    assert partial_problem(rec, look_spec(a), {'truck'}, rec['assets']) is None
    a.elev = 45.0
    p = partial_problem(rec, look_spec(a), {'truck'}, rec['assets'])
    assert 'elev 30.0 -> 45.0' in p and 'car, road' in p, p
    assert '没有记录' in partial_problem(None, look_spec(a), {'truck'}, rec['assets'])
    assert json.loads(json.dumps(look_spec(a))) == look_spec(a)    # the record survives the manifest's JSON as it is compared
    # 局部运行会改动的套元数据（45 度时的车道）在发布任何东西之前就被抓住
    assert meta_problem({'road': {'near': 696.94}}, {'road': {'near': 735.33}}) == ["road: {'near': 696.94} -> {'near': 735.33}"]
    assert meta_problem({'road': {'near': 696.94}}, {'road': {'near': 696.94}, 'new': 1}) == []

    # 超过 WebP 限制的条带在渲染前就被发现，并给出能放下的缩放：379 px 的 16 帧叶子，300% 时
    assert strip_size(379, 263, 16, 300) == (18192, 789) and strip_size(379, 263, 16, 200) == (12128, 526)
    s = max_scale(379, 263, 16, 1)
    assert max(strip_size(379, 263, 16, s)) <= WEBP_MAX < max(strip_size(379, 263, 16, s + 1)), s
    assert max_scale(1800, 1100, 1, 2) == 455                      # 缩放 2 的跑道：每增加一个百分点宽 36 px

    # --reuse 只在原始帧按此规格渲染时才打包
    spec = {'rect': [0, 0, 300, 200], 'pct': 100, 'frames': ['0', '1'], 'scene': 'abc'}
    assert reuse_problem(dict(spec), spec) == []
    assert reuse_problem({**spec, 'pct': 200, 'scene': 'old'}, spec) == ['pct', 'scene']
    assert reuse_problem({**spec, 'frames': ['0']}, spec) == ['frames'] and reuse_problem(None, spec)

    # 清单能读回它写出的内容，包括 base 行；旧清单（没有 base 行）也能读
    d = {'U': 100.0, 'img': {'car': {'w': 300, 'h': 200, 'x': -150, 'y': -180}}, 'sets': {'road': rec}}
    assert parse_manifest(manifest_text(d)) == d
    assert parse_manifest('// old\nwindow.CLAY = {"img": {}};\n') == {'img': {}}
    print('claykit 自检通过：holdout 恢复、--only 名字、局部运行、条带尺寸、--reuse 规格、清单')


if __name__ == '__main__' and '--selftest' in sys.argv:
    selftest()
