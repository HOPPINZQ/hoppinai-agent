"""clayprops.py：claykit 场景用的黏土道具，所有书共用：人物、汽车、卡车、车轮、树、山丘、草地、白天天空、
房子、能写字的板子、桌子、草坪。由在 Blender 里运行的场景脚本导入（blender ... --python scene.py），不单独
运行；方法见 references/core/clay.md。

每个构建函数都在玩具尺寸下创建对象（1 单位 = 100 页面像素）并返回它们（以及镜头需要的部件：可转动的轴、
可写字的板面）；场景把它们放进 group 再拍摄。颜色取自 C——物理黏土书定稿时用的调色板；某本书可以在构建前
改它（clayprops.C.update(car='#e05a46')）。名字很重要：部件的痕迹以名字为种子，材质按名字只创建一次
（claykit.clay），所以同一个名字在每套布景里都会得到相同外观；两个不同的道具需要两个名字。

原点：person() 站在 (x, y, 0)，面向相机或取侧面；car_build() 与 truck_build() 立在车轮上，以 x = 0 为中心，
沿 +x 方向；wheel() 绕其轴转动（rotation_euler.y，正值向 +x 滚）；board() 与 table() 立在深度 y 的地面上。
"""
import math, random
import numpy as np
import claykit as K
from claykit import clay, box, ball, roll, slab, part, empty, copy, group, shot, lathe_mesh, rbox_mesh, moved
import bpy, bmesh
from mathutils import Vector

# 调色板（图上方的标签保留精确的十六进制色值；AgX 会略微降低饱和度）
C = dict(grass='#2c5e3a', hill='#274a35', road='#3d4744', walk='#74817b', line='#ece8dc', wood='#9a7350', slate='#1c2925',
         tyre='#2e3338', hub='#c3ccd3', glass='#d2e8ff', skin='#f0c3a0', hair='#353b47', jeans='#4878d2', shoe='#3a3f4a',
         you='#ab8ff5', friend='#f59a80', truck='#4a8de0', cargo='#b4d0ff', car='#55c486', trunk='#8a5a3c', leaf='#3f9a52',
         lamp='#8597ad', bulb='#ffe9a0', ballw='#f2efe6', balld='#262f2d', dark='#1d2a35', shine='#b9d2e4',
         maya='#f3c95c', leo='#f59a80', runner='#4fb3a6')
LEG = 0.44          # person()：髋到脚，单位；步幅长度由它推出（stride_length）
CW_R = 0.27         # car_build() 的车轮半径，单位
TW_R = 0.31         # truck_build() 的车轮半径


def grass(period=0.0, spec=0.45):
    """草坪的黏土：用硬毛刷点满全身。"""
    return clay('grass', C['grass'], rough=0.6, feat=1.5, stipple=0.5, prints=0.3, specks=0.4, period=period, spec=spec)


def lawn(name, x0, x1, y0, y1, period=0.0):
    """地面：从 x0 到 x1、深度 y0 到 y1 的一张草地黏土，顶面在 z = 0（period：沿 x 重复）。"""
    return slab(name, x0, x1, y0, y1, 0.0, grass(period), thick=0.3, d=0.14, wobble=0, lump=0.02, period=period)


def daysky(WD, x0, x1, zmax, n, seed, period=0.0, copies=(0,)):
    """把布景的后墙画成明亮的白天天空（头顶深蓝，山丘上方发白），并在它前面放黏土云。它立在深度 WD、山丘
    之后，像其他东西一样受布景的太阳照明；一点自发光让它像天空，而不是一堵灰墙。给了 period 时，画面与云
    会重复（道路）。"""
    me = rbox_mesh((x1 - x0, 0.3, zmax), 0.08, 0.22)
    n_ = len(me.vertices)
    co = np.empty(n_ * 3, 'f'); me.vertices.foreach_get('co', co); co = co.reshape(n_, 3)
    t = np.clip(co[:, 2] / zmax + 0.5, 0, 1)[:, None]
    lo, mid, hi = (np.array(K.srgb(h)[:3], 'f') for h in ('#d8ebf4', '#93c4e8', '#4a8bd3'))
    u_ = np.clip(t / 0.22, 0, 1); v_ = np.clip((t - 0.22) / 0.5, 0, 1)
    col = (lo * (1 - u_) + mid * u_) * (1 - v_) + hi * v_
    ca = me.color_attributes.new('col', 'FLOAT_COLOR', 'POINT'); ca.data.foreach_set('color', np.hstack([col, np.ones((n_, 1), 'f')]).ravel())
    out = [part(f'sky{seed}', me, clay('sky', '#ffffff', rough=0.85, vcol=True, specks=0, marks=0.25, spec=0.05, emit=0.45, period=period),
                ((x0 + x1) / 2, WD, zmax / 2), lump=0.0, dents=0)]
    rnd = random.Random(seed)
    cmat = clay('cloud', '#f6f9fb', rough=0.75, sss=0.25, specks=0, marks=0.5, spec=0.1, emit=0.12)
    span = (period or (x1 - x0))
    for i in range(n):
        cx, cz, k = (x0 if not period else 0) + rnd.uniform(0.04, 0.96) * span, rnd.uniform(0.3, 0.85) * zmax, rnd.uniform(0.6, 1.3)
        parts_ = [moved(rbox_mesh((2 * r, 2 * r, 2 * r), r, 0.05), dx=dx, dz=dz) for dx, dz, r in
                  [(-0.7 * k, 0, 0.45 * k), (0, 0.2 * k, 0.62 * k), (0.68 * k, 0.04 * k, 0.48 * k), (0.3 * k, -0.12 * k, 0.4 * k), (-0.3 * k, -0.1 * k, 0.42 * k)]]
        me_c = K.fuse(parts_, voxel=0.04)
        for v in me_c.vertices: v.co.y *= 0.45; v.co.z = max(v.co.z, -0.2 * k)    # 朝我们压扁，底面接近平的
        c = part(f'cloud{seed}_{i}', me_c, cmat, (cx, WD - 0.8, cz), lump=0.03, dents=3, dent_r=(.12, .25), seed=seed + i)
        out += [c] + [copy(c, (cx + dx, WD - 0.8, cz)) for dx in copies if dx]
    return out


def wheel(name, r, w, loc, seed, side=-1):
    """一个沿 y 轴装在轴上的车轮：返回轴的空物体；用 rotation_euler.y 转动它（正值向 +x 滚）。"""
    ax = empty(name + '_axle', loc)
    s = 0.25 * w
    tyre = part(name, lathe_mesh([(-w / 2, 0), (-w / 2, r - s), (-w / 2 + s, r), (w / 2 - s, r), (w / 2, r - s), (w / 2, 0)], 0.035),
                clay('tyre', C['tyre'], rough=0.62, specks=0.5), rot=(-side * math.pi / 2, 0, 0), parent=ax, lump=0.012, dents=2, dent_r=(0.06, 0.1), seed=seed)
    # 旋转体的 +z 现在指向 -y（朝向相机）：轮毂盖与它的痕迹就在这个面上
    part(name + '_hub', lathe_mesh([(0, 0), (0, r * 0.5), (0.05, r * 0.42), (0.06, 0)], 0.03), clay('hub', C['hub'], rough=0.4),
               loc=(0, 0, w / 2 - 0.01), parent=tyre, lump=0.008, dents=0, seed=seed)
    # 偏离中心的一粒奶油色圆点与中心的一颗深色螺母：转动才看得出来
    part(name + '_bead', rbox_mesh((r * 0.3, r * 0.3, 0.07), 0.03, 0.02), clay('line', C['line']), loc=(r * 0.68, 0, w / 2 + 0.005), parent=tyre, lump=0.004, dents=0)
    part(name + '_nut', rbox_mesh((r * 0.2, r * 0.2, 0.06), 0.03, 0.02), clay('tyre', C['tyre']), loc=(0.02, 0.01, w / 2 + 0.05), parent=tyre, lump=0.003, dents=0)
    return ax, [tyre] + list(tyre.children)


def window(name, w, h, loc, glass, shine, lean=0.0, parent=None):
    """朝向相机（-y）那个面上的玩具窗：深色玻璃，左上方有一道柔和的浅色反光。"""
    x, y, z = loc
    return [box(name, (w, 0.06, h), glass, (x, y, z), r=0.05, d=0.03, lump=0.004, dents=0, parent=parent),
            box(name + '_shine', (0.07, 0.03, h * 0.62), shine, (x - w * 0.24, y - 0.035, z + h * 0.06), r=0.025, d=0.02, lump=0.003, dents=0, rot=(0, 0.45 + lean, 0), parent=parent)]


def car_build(name, y, sx=1, wheels=True, both=False):
    """你的绿色小汽车，中心在 (0, y)：车身与车厢压成一体（体素重网格），玻璃车厢向车顶收窄，侧面深色车窗、
    挡风玻璃与后窗。sx = -1 时车头朝左（镜像：车窗与车轮仍留在面向相机的一侧）。both：远侧也有车窗与车轮
    （会掉头的车，或从上方看的车）。返回 (root, 车身对象, 车轴们, 车轮对象)。"""
    root = empty(name, (0, y, 0)); root.scale = (sx, 1, 1)
    green = clay('car', C['car'], rough=0.46)
    dark, shine = clay('dark', C['dark'], rough=0.12, specks=0, marks=0.4), clay('shine', C['shine'], rough=0.3, specks=0, marks=0.2)
    shell = K.fuse([moved(rbox_mesh((2.5, 1.26, 0.5), 0.2, 0.045), dz=0.42),
                    moved(rbox_mesh((1.36, 1.04, 0.66), 0.2, 0.04), dx=-0.12, dz=0.88, taper=(0.55, 1.21, 0.2))], voxel=0.025)
    body = [part(name + '_shell', shell, green, parent=root, lump=0.02, dents=9, dent_r=(.1, .2), seed=4),
            box(name + '_shield', (0.06, 0.8, 0.36), dark, (0.5, 0, 0.95), r=0.03, d=0.03, lump=0.004, dents=0, rot=(0, -0.38, 0), parent=root),
            box(name + '_rear', (0.06, 0.8, 0.3), dark, (-0.75, 0, 0.95), r=0.03, d=0.03, lump=0.004, dents=0, rot=(0, 0.38, 0), parent=root),
            ball(name + '_lamp', 0.07, clay('bulb', C['bulb'], specks=0, emit=0.6), (1.25, -0.38, 0.46), lump=0.004, dents=0, parent=root)]
    body += window(name + '_w0', 0.46, 0.34, (0.16, -0.5, 0.9), dark, shine, parent=root) + window(name + '_w1', 0.46, 0.34, (-0.42, -0.5, 0.9), dark, shine, parent=root)
    if both:
        for j, x in enumerate((0.16, -0.42)):
            body.append(box(f'{name}_v{j}', (0.46, 0.06, 0.34), dark, (x, 0.5, 0.9), r=0.05, d=0.03, lump=0.004, dents=0, parent=root))
    axles, wobjs = [], []
    if wheels:
        for i, x in enumerate((0.76, -0.78)):
            ax, objs = wheel(f'{name}_wh{i}', CW_R, 0.24, (x, -0.63, CW_R), seed=7 + i); ax.parent = root
            axles.append(ax); wobjs.append(objs)
            if both:
                ax2, objs2 = wheel(f'{name}_wb{i}', CW_R, 0.24, (x, 0.63, CW_R), seed=9 + i, side=1); ax2.parent = root
                wobjs.append(objs2)
    return root, body, axles, wobjs


def truck_build(ty, prefix='t'):
    """蓝色厢式卡车，中心在 (0, ty)：底盘、货箱、驾驶室、车头、挡风玻璃、一盏灯与一扇侧窗，装在三个车轮上。
    返回 (车身对象, [(轴, 车轮对象)] 从前到后)；它的车轮半径是 TW_R。"""
    blue, cargo = clay('truck', C['truck'], rough=0.48), clay('cargo', C['cargo'], rough=0.5)
    dark, shine = clay('dark', C['dark'], rough=0.12, specks=0, marks=0.4), clay('shine', C['shine'], rough=0.3, specks=0, marks=0.2)
    p = prefix
    tb = [box(f'{p}_chassis', (3.4, 1.46, 0.3), clay('truckd', '#3566b4'), (0, ty, 0.29), r=0.1, lump=0.012, dents=2),
          box(f'{p}_cargo', (2.2, 1.5, 1.2), cargo, (-0.6, ty, 1.0), r=0.14, d=0.05, lump=0.03, dents=12, seed=2),
          box(f'{p}_cab', (0.98, 1.42, 0.92), blue, (1.1, ty, 0.86), r=0.2, d=0.045, lump=0.025, dents=6, seed=3),
          box(f'{p}_nose', (0.3, 1.36, 0.42), clay('truckl', '#7fb4ee'), (1.62, ty, 0.6), r=0.1, d=0.04, lump=0.012, dents=1),
          box(f'{p}_shield', (0.06, 1.12, 0.4), dark, (1.6, ty, 1.04), r=0.04, d=0.03, lump=0.005, dents=0),
          ball(f'{p}_lamp', 0.07, clay('bulb', C['bulb'], specks=0, emit=0.6), (1.77, ty - 0.45, 0.62), lump=0.004, dents=0)]
    tb += window(f'{p}_win', 0.56, 0.4, (1.14, ty - 0.715, 1.02), dark, shine)
    wheels = [wheel(f'{p}w{i}', TW_R, 0.26, (x, ty - 0.74, TW_R), seed=i) for i, x in enumerate((1.08, -0.62, -1.28))]
    return tb, wheels


def tree(name, x, y, seed, h=1.0):
    rnd = random.Random(seed)
    objs = [roll(name + '_trunk', (x, y, -0.05), (x + rnd.uniform(-.05, .05), y, 0.85 * h), 0.13 * min(h, 1), clay('trunk', C['trunk'], rough=0.6), lump=0.02)]
    for i, (dx, dz, r) in enumerate([(-.32, 1.25, .46), (.3, 1.2, .5), (0, 1.62, .5), (-.05, 1.3, .52)]):
        objs.append(ball(f'{name}_leaf{i}', r * h, clay('leaf', C['leaf'], rough=0.55), (x + dx * h, y + (.12 if i == 3 else -.05 * i), dz * h),
                         squash=(1, .9, .88), lump=0.05, dents=7, seed=seed + i))
    return objs


def hills(xs, y, seed, x_copies=(0,)):
    rnd = random.Random(seed); objs = []
    for i, x in enumerate(xs):
        r = rnd.uniform(1.5, 2.3)
        o = ball(f'hill{i}', r, clay('hill', C['hill'], rough=0.6, feat=2.0), (x, y + rnd.uniform(0, .5), -0.2),
                 squash=(1, .55, rnd.uniform(.34, .5)), d=0.12, lump=0.09, lump_size=1.2, dents=5, dent_r=(.3, .5), seed=seed + i)
        objs.append(o)
        objs += [copy(o, (x + dx, o.location.y, o.location.z)) for dx in x_copies if dx]
    return objs


def tufts(x0, x1, y0, y1, n, seed, x_copies=(0,)):
    """近处地面上捏出的草丛与几粒小花：处在焦外，正好交代纵深。"""
    rnd = random.Random(seed); objs = []
    for i in range(n):
        x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        if rnd.random() < 0.3:
            o = ball(f'bead{i}', rnd.uniform(.07, .11), clay('bead' + str(i % 3), ['#f3c95c', '#e8a0c8', '#ece8dc'][i % 3], specks=0), (x, y, .07), lump=0.01, dents=0, seed=i)
        else:
            h = rnd.uniform(.16, .3)
            o = part(f'tuft{i}', lathe_mesh([(0, .11), (h * .5, .08), (h, 0)], 0.04), clay('tuft', '#3f7a4c', specks=0), (x, y, 0), lump=0.02, dents=0, seed=i)
        objs.append(o)
        objs += [copy(o, (x + dx, y, o.location.z)) for dx in x_copies if dx]
    return objs


def person(role, x, y, pose=0.0, face='cam', seed=0, k=1.1, swing=0.34, tail=False, colour=None):
    """一个简单的小黏土人，站在 (x, y, 0)，高 1.2 * k 单位，没有脸（因此没有嘴型可同步：会说话的人物由
    旁白和它的姿势来表现）。pose：步态，-1..1（0 为站立）：一条腿与另一侧手臂向前那么多，作为替换木偶的
    下一姿势（poses()）。face：'cam' 面向画外（头发在后脑勺、背对我们），'right' / 'left' 为朝该方向行走的
    侧影。上衣是 C[role]（或 colour）；seed 为 0 时从 role 取值，所以同一个人在每套布景里都长得一样。"""
    if colour is None and role not in C: raise KeyError(f'person({role!r})：C[{role!r}] 没有颜色；请传 colour=\'#rrggbb\'，或把它加进 C')
    root = empty(role, (x, y, 0)); root.scale = (k, k, k)
    shirt = clay(role, colour or C[role], rough=0.5)
    seed = seed or sum(map(ord, role))
    jeans, skin = clay('jeans', C['jeans']), clay('skin', C['skin'], sss=0.2, specks=0.3)
    objs = []
    for side in (-1, 1):
        s = pose * side * swing                                     # 这条腿的摆动，弧度
        hip = Vector((0, side * 0.11, 0.5)); foot = hip + Vector((math.sin(s) * LEG, 0, -math.cos(s) * LEG))
        lift = max(0, -pose * side) * 0.03
        objs.append(roll(f'{role}_leg{side}', hip, foot + Vector((0, 0, lift)), 0.1, jeans, parent=root, seed=seed + side))
        side_on = face in ('right', 'left')
        objs.append(ball(f'{role}_shoe{side}', 0.105, clay('shoe', C['shoe']), foot + Vector((0.05 if side_on else 0, -0.04 if face == 'cam' else 0, lift - 0.02)),
                         squash=(1.5, .95, .7) if side_on else (.95, 1.5, .7), parent=root, lump=0.008, dents=0))
        sh = Vector((0, side * 0.25, 0.86)); t = -pose * side * swing * 1.2
        hand = sh + Vector((math.sin(t) * 0.36, side * 0.04, -math.cos(t) * 0.36))
        objs.append(roll(f'{role}_arm{side}', sh, hand, 0.075, shirt, parent=root, seed=seed + 5 + side))
        objs.append(ball(f'{role}_hand{side}', 0.08, skin, hand + Vector((0, 0, -0.03)), parent=root, lump=0.006, dents=0))
    objs.append(part(f'{role}_body', lathe_mesh([(0.42, 0), (0.42, 0.21), (0.6, 0.235), (0.82, 0.21), (0.93, 0.14), (0.96, 0)], 0.035), shirt,
                     scale=(0.92, 1.12, 1), parent=root, lump=0.02, dents=4, dent_r=(.07, .12), seed=seed + 9))
    objs.append(ball(f'{role}_head', 0.215, skin, (0, 0, 1.08), parent=root, lump=0.012, dents=2, dent_r=(.05, .08), seed=seed + 3))
    back = Vector((-0.07, 0, 0)) if face in ('right', 'left') else Vector((0, 0.08, 0))
    objs.append(ball(f'{role}_hair', 0.225, clay('hair', C['hair'], rough=0.45), Vector((0, 0, 1.15)) + back, squash=(1.02, 1.02, .74), parent=root, lump=0.02, dents=3, dent_r=(.05, .08), seed=seed + 4))
    if tail: objs.append(ball(f'{role}_tail', 0.1, clay('hair', C['hair'], rough=0.45), (-0.24, 0, 1.12), squash=(1.3, .8, .8), parent=root, lump=0.01, dents=0))
    if face == 'left': root.rotation_euler = (0, 0, math.pi)     # a profile walking to -x: the right-facing figure turned round
    return root, objs


def gable(w, depth, h, d=0.025):
    """人字屋顶：宽 w、高 h 的三角形（底边在 z = 0），沿 y 的深度为 depth，由 finish() 稍微磨圆。"""
    bm = bmesh.new()
    ny = max(2, round(depth / d))
    tri = [(-w / 2, 0), (0, h), (w / 2, 0)]
    rings = []
    for j in range(ny + 1):
        y = -depth / 2 + depth * j / ny
        ring = []
        for (x0, z0), (x1, z1) in zip(tri, tri[1:] + tri[:1]):
            k = max(1, round(math.hypot(x1 - x0, z1 - z0) / d))
            ring += [bm.verts.new((x0 + (x1 - x0) * i / k, y, z0 + (z1 - z0) * i / k)) for i in range(k)]
        rings.append(ring)
    m = len(rings[0])
    for a_, c_ in zip(rings, rings[1:]):
        for i in range(m): bm.faces.new((a_[i], a_[(i + 1) % m], c_[(i + 1) % m], c_[i]))
    bm.faces.new(rings[0][::-1]); bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new('gable'); bm.to_mesh(me); bm.free()
    return me


def house(name, k=1.0):
    """一栋朝 +z 立着、正面朝 -y 的小黏土房：墙、出檐的屋顶、门，一扇亮着的窗。"""
    root = empty(name)
    objs = [box(name + '_walls', (0.4 * k, 0.3 * k, 0.3 * k), clay('wall', '#e8d9b8', rough=0.55), (0, 0, 0.15 * k), r=0.04 * k, d=0.025, lump=0.006, dents=2, dent_r=(.03, .05), parent=root),
            part(name + '_roof', gable(0.5 * k, 0.36 * k, 0.2 * k), clay('roof', '#a65d4b', rough=0.55), (0, 0, 0.29 * k), parent=root, lump=0.005, dents=2, dent_r=(.03, .05)),
            box(name + '_door', (0.08 * k, 0.03, 0.14 * k), clay('doorc', '#5a3b2a'), (-0.08 * k, -0.15 * k, 0.07 * k), r=0.01, d=0.015, lump=0.002, dents=0, parent=root),
            box(name + '_win', (0.09 * k, 0.03, 0.08 * k), clay('bulb', C['bulb'], specks=0, emit=0.5), (0.09 * k, -0.15 * k, 0.17 * k), r=0.01, d=0.015, lump=0.002, dents=0, parent=root)]
    return root, objs


def poses(role, n, face, k, swing, tail=False, z=0.0):
    """一个步态的 n 个替换姿势（pose = 相位的正弦），各成一个 group；返回它们的对象列表。"""
    out = []
    for i in range(n):
        root, objs = person(role, 0, 0, pose=math.sin(2 * math.pi * i / n), face=face, k=k, swing=swing, tail=tail)
        root.location.z = z
        group(f'{role}_{face}{i}', *objs); out.append(objs)
    return out


def stride_shot(name, sets, Y0, focus, anchor, catch=('ground',), zoom=1):
    """把 poses() 的几组姿势做成一条 strip，第 i 帧显示第 i 个姿势，取景框住全部。"""
    groups = [g for g in K.GROUPS if any(K.GROUPS[g] is objs or K.GROUPS[g] == objs for objs in sets)]
    shot(name, K.union([K.rect_of(objs, Y0, pad=10) for objs in sets]), Y0, focus, show=groups, catch=list(catch),
         frames=K.swap_frames(sets), anchor=anchor, zoom=zoom)


def stride_length(k, swing):
    """person(k=k, swing=swing) 一个完整步态周期（两步）覆盖的页面像素：页面据此选取姿势
    round(distance / stride_length * n) % n，让脚与地面同步。别的人物请量它自己的。"""
    return 4 * LEG * k * math.sin(swing) * K.U


def board(name, x, w, h, leg, Y0, wood, slate, kind='chalk'):
    """一块黑板（或 kind='card'：钉在木板上的纸卡），宽 w、高 h，位于深度 0，底边离地 leg，用两条向外撇的短腿
    支撑；放在 group `name` 里。返回它的对象、板面的页面矩形（相对锚点 [x0, y0, x1, y1]，页面在这里写字：
    claykit 的加载器 clBoard），以及锚点（它在地面上的落脚点）。"""
    zc = leg + h / 2
    if kind == 'chalk':
        objs = [box(name + '_slate', (w, 0.12, h), slate, (x, 0, zc), r=0.03, d=0.06, lump=0.006, dents=0)]
        for j, (dx, dz, w_, h_) in enumerate([(0, h / 2, w + 0.26, 0.15), (0, -h / 2, w + 0.26, 0.15), (w / 2, 0, 0.15, h + 0.26), (-w / 2, 0, 0.15, h + 0.26)]):
            objs.append(box(f'{name}_frame{j}', (w_, 0.18, h_), wood, (x + dx, -0.03, zc + dz), r=0.05, d=0.04, lump=0.008, dents=2))
        objs.append(box(name + '_ledge', (w * 0.9, 0.24, 0.06), wood, (x, -0.13, leg - 0.02), r=0.02, d=0.04, lump=0.004, dents=0))
    else:
        objs = [box(name + '_board', (w, 0.14, h), clay('boardw', '#5b3f2b', rough=0.6, feat=0.8), (x, 0, zc), r=0.06, d=0.06, lump=0.012, dents=5, dent_r=(.2, .4)),
                box(name + '_paper', (w - 0.36, 0.03, h - 0.34), clay('paper', '#efe6d2', rough=0.75, specks=0.15, marks=0.4, sss=0.1), (x, -0.09, zc), r=0.015, d=0.05, lump=0.006, dents=0)]
        for j, (dx, dz) in enumerate([(-1, 1), (1, 1), (-1, -1), (1, -1)]):
            objs.append(ball(f'{name}_pin{j}', 0.07, clay('pin', '#e05a46', specks=0), (x + dx * (w / 2 - 0.3), -0.13, zc + dz * (h / 2 - 0.28)), lump=0, dents=0))
    for j, (fx, dx) in enumerate(((x - w / 2 + 0.4, -0.1), (x + w / 2 - 0.4, 0.1))):
        objs.append(roll(f'{name}_foot{j}', (fx, 0.0, leg + 0.1), (fx + dx, 0.35, -0.02), 0.07, wood, lump=0.006))
    group(name, *objs)
    a0 = K.px(x, 0, 0, Y0); tl, br = K.px(x - w / 2, -0.07, leg + h, Y0), K.px(x + w / 2, -0.07, leg, Y0)
    return objs, [round(tl[0] - a0[0], 1), round(tl[1] - a0[1], 1), round(br[0] - a0[0], 1), round(br[1] - a0[1], 1)], a0


def table(name, x, y, w=2.4, d=1.3, h=1.0, wood=None):
    """一张立在地面 (x, y) 的小木桌：厚桌面宽 w、深 d，桌面在 z = h，由四条搓出的腿支撑。返回它的对象与
    桌面的高度（放在它上面的道具就立在这里）。"""
    wood = wood or clay('tablewood', '#8a6a4c', rough=0.55, feat=0.8)
    objs = [box(name + '_top', (w, d, 0.14), wood, (x, y, h - 0.07), r=0.05, d=0.05, lump=0.01, dents=4, dent_r=(.1, .2))]
    for j, (sx, sy) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        lx, ly = x + sx * (w / 2 - 0.18), y + sy * (d / 2 - 0.16)
        objs.append(roll(f'{name}_leg{j}', (lx, ly, 0.02), (lx + sx * 0.03, ly, h - 0.12), 0.07, wood, lump=0.008, seed=j))
    return objs, h
