import bpy
import bmesh
import math
import random
from mathutils import Vector

# 固定随机种子，保证每次生成布局一致
random.seed(108)

# ==========================================
# 1. 场景清理与渲染/合成器设置（兼容 Blender 3.6 ~ 5.0+）
# ==========================================
def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)

def get_collection(name):
    if name not in bpy.data.collections:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return bpy.data.collections[name]

def link_obj(obj, col_name):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    get_collection(col_name).objects.link(obj)
    return obj

def setup_render_and_compositor():
    scene = bpy.context.scene
    try:
        scene.render.engine = 'BLENDER_EEVEE_NEXT'
    except TypeError:
        scene.render.engine = 'BLENDER_EEVEE'

    scene.render.resolution_x = 1280
    scene.render.resolution_y = 960

    try:
        vt_items = [i.identifier for i in scene.view_settings.bl_rna.properties['view_transform'].enum_items]
        scene.view_settings.view_transform = 'AgX' if 'AgX' in vt_items else 'Standard'
        scene.view_settings.look = 'None'
    except Exception:
        pass

    # 灰绿色插画背景
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("World")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    if world.node_tree:
        bg = world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs[0].default_value = (0.33, 0.38, 0.37, 1.0)
            bg.inputs[1].default_value = 0.85

    # 兼容 Blender 4.x 与 5.0+ 的后期辉光合成器设置
    try:
        if hasattr(scene, "compositing_node_group"):
            tree = bpy.data.node_groups.new("DioramaCompositor", 'CompositorNodeTree')
            scene.compositing_node_group = tree
        else:
            scene.use_nodes = True
            tree = scene.node_tree

        nodes = tree.nodes
        links = tree.links
        nodes.clear()

        rl = nodes.new('CompositorNodeRLayers')
        rl.location = (-300, 0)
        glare = nodes.new('CompositorNodeGlare')
        glare.location = (0, 0)
        if hasattr(glare, "glare_type"):
            glare.glare_type = 'FOG_GLOW'
        if hasattr(glare, "quality"):
            glare.quality = 'HIGH'
        if hasattr(glare, "threshold"):
            glare.threshold = 1.2
        if hasattr(glare, "size"):
            glare.size = 7
        comp = nodes.new('CompositorNodeComposite')
        comp.location = (300, 0)

        links.new(rl.outputs['Image'], glare.inputs['Image'])
        links.new(glare.outputs['Image'], comp.inputs['Image'])
    except Exception as e:
        print("跳过合成器自动配置（不影响3D建模）:", e)

# ==========================================
# 2. 程序化手绘做旧材质库
# ==========================================
MATS = {}

def make_weathered_mat(name, col_light, col_dark, roughness=0.88, noise_scale=6.0, ao_dist=0.6, metallic=0.0):
    """带 AO 阴影与噪波斑驳的手绘感材质"""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12

    tex_coord = nodes.new('ShaderNodeTexCoord')
    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = noise_scale
    noise.inputs['Detail'].default_value = 4.0
    noise.inputs['Roughness'].default_value = 0.65

    ao = nodes.new('ShaderNodeAmbientOcclusion')
    ao.samples = 8
    ao.inputs['Distance'].default_value = ao_dist

    mix_fac = nodes.new('ShaderNodeMath')
    mix_fac.operation = 'MULTIPLY'

    mix_col = nodes.new('ShaderNodeMix')
    mix_col.data_type = 'RGBA'
    mix_col.inputs[6].default_value = (*col_dark, 1.0)
    mix_col.inputs[7].default_value = (*col_light, 1.0)

    links.new(tex_coord.outputs['Object'], noise.inputs['Vector'])
    links.new(noise.outputs['Fac'], mix_fac.inputs[0])
    links.new(ao.outputs['AO'], mix_fac.inputs[1])
    links.new(mix_fac.outputs['Value'], mix_col.inputs[0])
    links.new(mix_col.outputs[2], bsdf.inputs['Base Color'])

    MATS[name] = mat
    return mat

def make_canopy_gradient_mat():
    """巨树树冠专用：按世界高度 Z 自动过渡（底深蓝绿 -> 中翠绿 -> 顶暖黄绿）"""
    mat = bpy.data.materials.new(name="CanopyGradient")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.78
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.10

    geom = nodes.new('ShaderNodeNewGeometry')
    sep = nodes.new('ShaderNodeSeparateXYZ')
    map_r = nodes.new('ShaderNodeMapRange')
    map_r.inputs['From Min'].default_value = 5.3
    map_r.inputs['From Max'].default_value = 8.6

    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 1.6
    noise.inputs['Detail'].default_value = 3.0
    add_n = nodes.new('ShaderNodeMath')
    add_n.operation = 'ADD'
    mul_n = nodes.new('ShaderNodeMath')
    mul_n.operation = 'MULTIPLY'
    mul_n.inputs[1].default_value = 0.22

    ramp = nodes.new('ShaderNodeValToRGB')
    elts = ramp.color_ramp.elements
    elts[0].position = 0.08
    elts[0].color = (0.07, 0.26, 0.15, 1.0)   # 底部深蓝绿
    elts[1].position = 0.90
    elts[1].color = (0.48, 0.84, 0.18, 1.0)   # 顶部暖黄绿
    mid = ramp.color_ramp.elements.new(0.48)
    mid.color = (0.19, 0.58, 0.17, 1.0)       # 中部饱和翠绿

    links.new(geom.outputs['Position'], sep.inputs['Vector'])
    links.new(geom.outputs['Position'], noise.inputs['Vector'])
    links.new(sep.outputs['Z'], map_r.inputs['Value'])
    links.new(noise.outputs['Fac'], mul_n.inputs[0])
    links.new(map_r.outputs['Result'], add_n.inputs[0])
    links.new(mul_n.outputs['Value'], add_n.inputs[1])
    links.new(add_n.outputs['Value'], ramp.inputs['Fac'])
    links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])

    MATS["CanopyGradient"] = mat
    return mat

def make_simple_mat(name, color, roughness=0.75, metallic=0.0, emission=0.0, alpha=1.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.15
    if emission > 0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*color, 1.0)
            bsdf.inputs["Emission Strength"].default_value = emission
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "blend_method"):
            mat.blend_method = 'BLEND'
    MATS[name] = mat
    return mat

def init_materials():
    make_weathered_mat("Asphalt", (0.16, 0.18, 0.21), (0.07, 0.08, 0.10), roughness=0.90, noise_scale=2.5, ao_dist=0.9)
    make_weathered_mat("Soil", (0.42, 0.22, 0.13), (0.20, 0.10, 0.06), roughness=0.95, noise_scale=4.0)
    make_weathered_mat("Concrete", (0.78, 0.80, 0.78), (0.48, 0.52, 0.50), roughness=0.88, noise_scale=3.2, ao_dist=0.8)
    make_weathered_mat("ConcreteDark", (0.50, 0.54, 0.53), (0.28, 0.31, 0.30), roughness=0.92, noise_scale=3.5)
    make_weathered_mat("FloorWetDark", (0.24, 0.34, 0.36), (0.12, 0.18, 0.20), roughness=0.28, noise_scale=2.0)
    make_weathered_mat("Trunk", (0.32, 0.20, 0.13), (0.15, 0.09, 0.06), roughness=0.92, noise_scale=5.0)
    make_weathered_mat("CyanWall", (0.24, 0.48, 0.50), (0.14, 0.30, 0.32), roughness=0.85, noise_scale=3.0)
    
    make_canopy_gradient_mat()
    
    make_simple_mat("WhitePaint", (0.88, 0.88, 0.85), roughness=0.82)
    make_simple_mat("Water", (0.40, 0.82, 0.78), roughness=0.10, alpha=0.86)
    make_simple_mat("VineRoot", (0.20, 0.14, 0.10), roughness=0.90)
    make_simple_mat("LeafLight", (0.40, 0.78, 0.18), roughness=0.72)
    make_simple_mat("LeafMid", (0.22, 0.58, 0.16), roughness=0.78)
    make_simple_mat("FlowerPink", (0.90, 0.22, 0.38), roughness=0.65)
    make_simple_mat("CarYellow", (0.88, 0.68, 0.28), roughness=0.42)
    make_simple_mat("CarGlass", (0.15, 0.22, 0.26), roughness=0.18)
    make_simple_mat("TireBlack", (0.05, 0.05, 0.06), roughness=0.88)
    make_simple_mat("MetalDark", (0.22, 0.24, 0.25), roughness=0.48, metallic=0.55)
    make_simple_mat("RedAccent", (0.78, 0.18, 0.16), roughness=0.58)
    make_simple_mat("YellowPlank", (0.86, 0.62, 0.16), roughness=0.75)
    make_simple_mat("GlowSpore", (1.0, 0.96, 0.82), roughness=0.1, emission=12.0)

# ==========================================
# 3. 几何体辅助函数
# ==========================================
def add_box(name, loc, scale, mat, col, rot=(0, 0, 0), bevel=0.02):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    if bevel > 0:
        mod = obj.modifiers.new("Bevel", 'BEVEL')
        mod.width = bevel
        mod.segments = 2
    obj.data.materials.append(MATS[mat])
    return link_obj(obj, col)

def add_cyl(name, loc, radius, depth, mat, col, rot=(0, 0, 0), verts=12):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(MATS[mat])
    return link_obj(obj, col)

def add_soft_foliage(name, loc, scale, mat, col, detail=2, flat_bottom=True):
    """创建圆润手绘感粘土树叶/云团"""
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=detail, radius=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    for v in bm.verts:
        n = 1.0 + 0.12 * math.sin(v.co.x * 3.1 + loc[0]) * math.cos(v.co.y * 2.7 + loc[1])
        v.co.x *= scale[0] * n
        v.co.y *= scale[1] * n
        v.co.z *= scale[2] * n
        if flat_bottom and v.co.z < 0:
            v.co.z *= 0.55
    bm.to_mesh(obj.data)
    bm.free()

    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.materials.append(MATS[mat])
    return link_obj(obj, col)

# ==========================================
# 4. 底座、道路与水池
# ==========================================
def build_base():
    col = "01_Base"
    add_box("Base_Soil", (0, 0, -0.56), (10.2, 10.2, 0.92), "Soil", col, bevel=0.03)
    add_box("Base_Asphalt", (0, 0, -0.02), (10.3, 10.3, 0.20), "Asphalt", col, bevel=0.02)

    for i in range(22):
        side = i % 2
        offset = random.uniform(-4.6, 4.6)
        z = random.uniform(-0.85, -0.22)
        if side == 0:
            add_cyl(f"CutRoot_X_{i}", (offset, -5.2, z), 0.035, 0.55, "VineRoot", col, rot=(math.radians(90), 0, random.uniform(-0.3, 0.3)), verts=6)
        else:
            add_cyl(f"CutRoot_Y_{i}", (5.2, offset, z), 0.035, 0.55, "VineRoot", col, rot=(0, math.radians(90), random.uniform(-0.3, 0.3)), verts=6)

    add_box("Sidewalk_Main", (0.65, 0.65, 0.16), (6.3, 6.3, 0.22), "Concrete", col, bevel=0.03)

    for i in range(5):
        add_box(f"Zebra_Front_{i}", (-1.4 + i * 0.70, -3.75, 0.09), (0.35, 1.55, 0.02), "WhitePaint", col, bevel=0.0)
    for i in range(4):
        add_box(f"Zebra_Right_{i}", (3.45, -2.4 + i * 0.70, 0.09), (1.55, 0.35, 0.02), "WhitePaint", col, bevel=0.0)

    puddles = [(-2.6, -2.9, 1.40), (-3.5, -2.2, 1.00), (-1.7, -3.6, 0.90), (-2.3, -2.1, 0.85)]
    for idx, (px, py, pr) in enumerate(puddles):
        add_cyl(f"Puddle_{idx}", (px, py, 0.095), pr, 0.03, "Water", col, verts=20)

    for i in range(9):
        lx = random.uniform(-3.6, -1.6)
        ly = random.uniform(-3.6, -2.0)
        add_cyl(f"LilyPad_{i}", (lx, ly, 0.115), random.uniform(0.11, 0.22), 0.02, "LeafLight", col, verts=10)
    add_box("Koi_1", (-2.6, -2.8, 0.12), (0.30, 0.09, 0.05), "RedAccent", col, rot=(0, 0, 0.65), bevel=0.02)
    add_box("Koi_2", (-3.1, -2.4, 0.12), (0.24, 0.07, 0.04), "YellowPlank", col, rot=(0, 0, -0.45), bevel=0.02)

# ==========================================
# 5. 破败双层建筑与高架平台
# ==========================================
def build_architecture():
    col = "02_Building"
    add_box("Floor_1_Wet", (0.55, 0.55, 0.28), (4.6, 4.6, 0.03), "FloorWetDark", col, bevel=0.0)

    pillars = [
        (-2.05, -2.05, 2.2), (0.2, -2.05, 2.2), (2.4, -2.05, 2.2),
        (-2.05, 0.4, 2.2),   (2.4, 0.4, 2.2),
        (-2.05, 2.8, 2.2),   (0.2, 2.8, 2.2),   (2.4, 2.8, 2.2)
    ]
    for i, (px, py, ph) in enumerate(pillars):
        add_box(f"Pillar_L1_{i}", (px, py, 0.27 + ph / 2), (0.28, 0.28, ph), "Concrete", col, bevel=0.02)

    add_box("Slab_L2_Left", (-1.45, 0.35, 2.55), (1.8, 5.4, 0.22), "Concrete", col, bevel=0.02)
    add_box("Slab_L2_Back", (0.6, 2.3, 2.55), (4.8, 1.5, 0.22), "Concrete", col, bevel=0.02)
    add_box("Slab_L2_Right", (2.1, 0.35, 2.55), (1.4, 5.2, 0.22), "Concrete", col, bevel=0.02)

    for i, (px, py) in enumerate([(-2.05, -1.95), (-2.05, 2.7), (2.4, 2.7), (2.4, -0.8)]):
        add_box(f"Pillar_L2_{i}", (px, py, 3.75), (0.26, 0.26, 2.2), "Concrete", col, bevel=0.02)

    add_box("Wall_Left_L2", (-2.05, 0.6, 3.65), (0.20, 3.2, 2.0), "Concrete", col, bevel=0.02)
    add_box("Wall_Back_L2", (0.2, 2.75, 3.75), (4.5, 0.20, 2.2), "Concrete", col, bevel=0.02)
    add_box("Roof_Beam_1", (-2.05, 0.4, 4.85), (0.30, 5.2, 0.24), "Concrete", col, bevel=0.02)
    add_box("Roof_Beam_2", (0.2, 2.75, 4.85), (4.8, 0.30, 0.24), "Concrete", col, bevel=0.02)

    add_box("AC_Unit", (2.6, 2.0, 3.6), (0.45, 0.75, 0.55), "ConcreteDark", col, bevel=0.02)
    add_cyl("AC_Fan", (2.83, 2.0, 3.6), 0.18, 0.04, "MetalDark", col, rot=(0, math.radians(90), 0), verts=12)

    add_box("Balcony_Ext", (3.85, 1.4, 2.45), (2.6, 2.0, 0.26), "Concrete", col, bevel=0.03)
    add_cyl("Balcony_BigPillar", (4.35, 1.2, 1.2), 0.36, 2.35, "ConcreteDark", col, verts=16)
    add_box("Shop_Box", (2.3, 1.2, 1.1), (1.3, 1.8, 1.8), "CyanWall", col, bevel=0.02)

    def add_railing(p1, p2, z, prefix):
        v1, v2 = Vector((p1[0], p1[1], z)), Vector((p2[0], p2[1], z))
        dist = (v2 - v1).length
        mid = (v1 + v2) / 2
        ang = math.atan2(v2.y - v1.y, v2.x - v1.x)
        add_box(f"{prefix}_Top", (mid.x, mid.y, z + 0.65), (dist, 0.04, 0.04), "MetalDark", col, rot=(0, 0, ang), bevel=0)
        add_box(f"{prefix}_Mid", (mid.x, mid.y, z + 0.35), (dist, 0.03, 0.03), "MetalDark", col, rot=(0, 0, ang), bevel=0)
        steps = max(2, int(dist / 0.55))
        for s in range(steps + 1):
            pos = v1.lerp(v2, s / steps)
            add_box(f"{prefix}_Post_{s}", (pos.x, pos.y, z + 0.33), (0.04, 0.04, 0.66), "MetalDark", col, bevel=0)

    add_railing((-2.35, -2.15), (-2.35, 1.8), 2.66, "Rail_Left")
    add_railing((2.7, 0.45), (5.05, 0.45), 2.58, "Rail_Ext_Front")
    add_railing((5.05, 0.45), (5.05, 2.35), 2.58, "Rail_Ext_Right")
    add_railing((2.7, 2.35), (5.05, 2.35), 2.58, "Rail_Ext_Back")

# ==========================================
# 6. 巨型舒展云团榕树与垂坠气根
# ==========================================
def build_giant_tree():
    col = "03_Tree"
    add_cyl("Tree_Trunk_Base", (0.2, 0.4, 1.6), 0.76, 3.0, "Trunk", col, rot=(0.04, -0.05, 0), verts=12)
    add_cyl("Tree_Trunk_Upper", (0.1, 0.45, 4.1), 0.62, 3.2, "Trunk", col, rot=(-0.05, 0.04, 0), verts=12)

    for i in range(7):
        ang = i * (math.pi * 2 / 7) + 0.2
        rx = 0.2 + math.cos(ang) * 0.78
        ry = 0.4 + math.sin(ang) * 0.78
        add_cyl(f"Root_Flare_{i}", (rx, ry, 0.65), 0.21, 1.45, "Trunk", col, rot=(math.sin(ang)*0.65, -math.cos(ang)*0.65, 0), verts=8)

    branches = [
        ((-1.2, -0.4, 5.5), (0.5, -0.75, 0.2)),
        ((1.4, -0.2, 5.6),  (0.4, 0.78, -0.1)),
        ((0.1, 1.6, 5.7),   (-0.75, 0.1, 0.2)),
        ((-0.7, 1.3, 5.4),  (-0.5, -0.55, 0.0)),
    ]
    for i, (loc, rot) in enumerate(branches):
        add_cyl(f"Branch_{i}", loc, 0.34, 2.5, "Trunk", col, rot=rot, verts=8)

    center = Vector((0.15, 0.35, 6.75))

    for i in range(18):
        ang = (i / 18) * math.pi * 2 + random.uniform(-0.15, 0.15)
        rad = random.uniform(2.1, 3.5)
        loc = center + Vector((math.cos(ang)*rad, math.sin(ang)*rad, random.uniform(-0.65, 0.15)))
        scale = (random.uniform(1.15, 1.65), random.uniform(1.15, 1.65), random.uniform(0.60, 0.95))
        add_soft_foliage(f"Canopy_Outer_{i}", loc, scale, "CanopyGradient", col, detail=2)

    for i in range(22):
        ang = random.uniform(0, math.pi * 2)
        rad = random.uniform(0.5, 2.6)
        loc = center + Vector((math.cos(ang)*rad, math.sin(ang)*rad, random.uniform(0.15, 0.95)))
        scale = (random.uniform(1.05, 1.55), random.uniform(1.05, 1.55), random.uniform(0.65, 0.95))
        add_soft_foliage(f"Canopy_Mid_{i}", loc, scale, "CanopyGradient", col, detail=2)

    for i in range(20):
        ang = random.uniform(0, math.pi * 2)
        rad = random.uniform(0.0, 2.1)
        z_off = 1.55 - (rad * 0.25) + random.uniform(-0.15, 0.30)
        loc = center + Vector((math.cos(ang)*rad, math.sin(ang)*rad, z_off))
        scale = (random.uniform(0.75, 1.20), random.uniform(0.75, 1.20), random.uniform(0.48, 0.78))
        add_soft_foliage(f"Canopy_Top_{i}", loc, scale, "CanopyGradient", col, detail=2)

    for i in range(38):
        ang = random.uniform(0, math.pi * 2)
        rad = random.uniform(0.9, 3.4)
        rx = center.x + math.cos(ang) * rad
        ry = center.y + math.sin(ang) * rad
        length = random.uniform(2.8, 5.9)
        top_z = center.z - 0.45
        add_cyl(f"AerialRoot_{i}", (rx, ry, top_z - length / 2), random.uniform(0.014, 0.032), length, "VineRoot", col, verts=6)

# ==========================================
# 7. 精致场景道具与电线挂藤
# ==========================================
def build_props():
    col = "04_Props"

    car_pos = Vector((-3.65, 0.15, 0.44))
    car_rot = math.radians(-12)
    add_box("Car_Body", car_pos, (1.22, 2.25, 0.48), "CarYellow", col, rot=(0, 0, car_rot), bevel=0.06)
    add_box("Car_Cabin", car_pos + Vector((0, 0.12, 0.42)), (1.02, 1.20, 0.44), "CarYellow", col, rot=(0, 0, car_rot), bevel=0.06)
    add_box("Car_Glass", car_pos + Vector((0, 0.12, 0.42)), (1.05, 1.06, 0.30), "CarGlass", col, rot=(0, 0, car_rot), bevel=0.02)
    add_cyl("Car_Light_L", car_pos + Vector((-0.38, -1.12, 0.02)), 0.10, 0.05, "WhitePaint", col, rot=(math.radians(90), 0, car_rot), verts=10)
    add_cyl("Car_Light_R", car_pos + Vector((0.38, -1.12, 0.02)), 0.10, 0.05, "WhitePaint", col, rot=(math.radians(90), 0, car_rot), verts=10)

    for i, (wx, wy) in enumerate([(-0.58, 0.65), (0.58, 0.65), (-0.58, -0.65), (0.58, -0.65)]):
        rx = wx * math.cos(car_rot) - wy * math.sin(car_rot)
        ry = wx * math.sin(car_rot) + wy * math.cos(car_rot)
        add_cyl(f"Car_Wheel_{i}", (car_pos.x + rx, car_pos.y + ry, 0.26), 0.24, 0.18, "TireBlack", col, rot=(0, math.radians(90), car_rot), verts=14)
    add_soft_foliage("Car_Moss_Roof", car_pos + Vector((0.05, 0.1, 0.76)), (0.52, 0.48, 0.34), "LeafLight", col, detail=2)
    add_soft_foliage("Car_Moss_Hood", car_pos + Vector((0.22, -0.78, 0.30)), (0.36, 0.32, 0.15), "LeafLight", col, detail=2)

    add_cyl("Pole_Left", (-4.4, -2.5, 2.45), 0.11, 5.0, "ConcreteDark", col, rot=(0, math.radians(-5), 0), verts=10)
    add_cyl("Pole_Right", (4.0, -3.2, 2.35), 0.11, 4.8, "ConcreteDark", col, rot=(0, math.radians(5), 0), verts=10)
    add_box("Pole_L_Cross1", (-4.6, -2.5, 4.55), (0.95, 0.08, 0.08), "Concrete", col, rot=(0, 0, 0.4), bevel=0.01)
    add_box("Pole_L_Cross2", (-4.55, -2.5, 4.15), (0.80, 0.08, 0.08), "Concrete", col, rot=(0, 0, 0.4), bevel=0.01)
    add_box("Pole_R_Cross1", (4.2, -3.2, 4.35), (0.95, 0.08, 0.08), "Concrete", col, rot=(0, 0, -0.3), bevel=0.01)

    def add_wire_with_vines(name, p1, p2, sag=0.55, with_vines=False):
        curve_data = bpy.data.curves.new(name, type='CURVE')
        curve_data.dimensions = '3D'
        curve_data.bevel_depth = 0.018
        spline = curve_data.splines.new('POLY')
        steps = 14
        spline.points.add(steps - 1)
        for i in range(steps):
            t = i / (steps - 1)
            pt = p1.lerp(p2, t)
            pt.z -= math.sin(t * math.pi) * sag
            spline.points[i].co = (pt.x, pt.y, pt.z, 1.0)
            if with_vines and 0.25 < t < 0.78 and i % 2 == 0:
                add_soft_foliage(f"{name}_Leaf_{i}", pt + Vector((0, 0, -0.05)), (0.14, 0.14, 0.10), "LeafLight", col, detail=1, flat_bottom=False)
                if i % 4 == 0:
                    hlen = random.uniform(0.45, 0.95)
                    add_cyl(f"{name}_Hang_{i}", pt + Vector((0, 0, -hlen/2)), 0.012, hlen, "LeafMid", col, verts=5)
        obj = bpy.data.objects.new(name, curve_data)
        obj.data.materials.append(MATS["MetalDark"])
        link_obj(obj, col)

    add_wire_with_vines("Wire_1", Vector((-4.5, -2.5, 4.55)), Vector((-2.05, -1.6, 3.85)), sag=0.45, with_vines=True)
    add_wire_with_vines("Wire_2", Vector((-4.5, -2.5, 4.15)), Vector((-2.05, -1.6, 3.55)), sag=0.58, with_vines=True)
    add_wire_with_vines("Wire_3", Vector((4.2, -3.2, 4.35)), Vector((2.4, -1.2, 3.65)), sag=0.42, with_vines=False)

    add_cyl("Traffic_Pole", (1.2, -2.6, 1.6), 0.07, 3.0, "ConcreteDark", col, rot=(0.12, 0.08, 0), verts=8)
    add_box("Traffic_Arm", (1.85, -2.4, 2.75), (1.3, 0.08, 0.08), "ConcreteDark", col, rot=(0, 0.25, 0.1), bevel=0.01)
    add_box("Traffic_Box", (2.35, -2.35, 2.55), (0.65, 0.24, 0.26), "MetalDark", col, rot=(0, 0.25, 0.1), bevel=0.02)
    add_cyl("Traffic_RedLight", (2.25, -2.48, 2.58), 0.07, 0.04, "RedAccent", col, rot=(math.radians(90), 0, 0), verts=8)

    add_box("Vending_Machine", (-2.65, 1.2, 0.95), (0.75, 0.95, 1.55), "RedAccent", col, bevel=0.03)
    add_box("Vending_Window", (-3.04, 1.2, 1.15), (0.04, 0.72, 0.78), "WhitePaint", col, bevel=0.01)

    bx, by, bz = 1.05, -2.25, 0.52
    add_cyl("Bike_Wheel_1", (bx - 0.32, by, bz), 0.22, 0.04, "TireBlack", col, rot=(math.radians(90), 0, 0.2), verts=14)
    add_cyl("Bike_Wheel_2", (bx + 0.32, by, bz), 0.22, 0.04, "TireBlack", col, rot=(math.radians(90), 0, 0.2), verts=14)
    add_box("Bike_Frame", (bx, by, bz + 0.22), (0.62, 0.04, 0.04), "MetalDark", col, rot=(0, 0, 0.2), bevel=0)

    add_cyl("Tire_Stack_1", (-3.7, -2.4, 0.18), 0.32, 0.18, "TireBlack", col, verts=14)
    add_cyl("Tire_Stack_2", (-3.65, -2.45, 0.36), 0.30, 0.18, "TireBlack", col, rot=(0.08, -0.05, 0), verts=14)
    add_box("Fallen_Sign", (-0.3, -4.35, 0.14), (1.15, 0.65, 0.08), "WhitePaint", col, rot=(0, 0, 0.18), bevel=0.01)
    add_box("Fallen_Sign_Red", (-0.3, -4.35, 0.19), (0.98, 0.18, 0.02), "RedAccent", col, rot=(0, 0, 0.18), bevel=0)
    add_box("Yellow_Plank", (0.75, -3.75, 0.13), (0.24, 1.25, 0.06), "YellowPlank", col, rot=(0, 0, -0.45), bevel=0.01)

# ==========================================
# 8. 高密度爬藤、花丛与发光孢子
# ==========================================
def build_foliage_and_spores():
    col = "05_Foliage_Atmosphere"

    ground_bushes = [
        (-2.2, -0.8, 0.44, 0.34), (-1.8, -1.4, 0.38, 0.28),
        (-0.8, -2.5, 0.30, 0.22), (2.4, -1.8, 0.36, 0.26),
        (3.8, -1.5, 0.28, 0.18),  (0.6, -4.2, 0.32, 0.20),
        (-1.2, -3.9, 0.26, 0.16), (3.1, -3.6, 0.30, 0.18),
        (4.1, 0.2, 0.32, 0.22),   (-2.8, 2.0, 0.42, 0.34),
        (1.6, -4.1, 0.24, 0.15),  (4.3, -2.5, 0.25, 0.16)
    ]
    for i, (gx, gy, gr, gz) in enumerate(ground_bushes):
        mat = "LeafLight" if i % 2 == 0 else "LeafMid"
        add_soft_foliage(f"Ground_Moss_{i}", (gx, gy, gz), (gr, gr * 0.9, gr * 0.62), mat, col, detail=2)

    vine_zones = [
        ((-2.35, -0.8, 2.85), (0.45, 2.8, 0.65), 24),
        ((0.2, -2.05, 2.45),  (3.6, 0.45, 0.65), 26),
        ((2.4, -0.2, 2.85),   (0.55, 2.8, 1.40), 28),
        ((3.85, 1.4, 2.85),   (2.2, 1.6, 0.55),  24),
        ((-2.05, -2.05, 1.4), (0.45, 0.45, 1.4), 10),
    ]
    for z_idx, (center, spread, count) in enumerate(vine_zones):
        for i in range(count):
            lx = center[0] + random.uniform(-spread[0]/2, spread[0]/2)
            ly = center[1] + random.uniform(-spread[1]/2, spread[1]/2)
            lz = center[2] + random.uniform(-spread[2]/2, spread[2]/2)
            r = random.uniform(0.16, 0.28)
            add_soft_foliage(f"VineLeaf_{z_idx}_{i}", (lx, ly, lz), (r, r, r * 0.8), random.choice(["LeafLight", "LeafMid"]), col, detail=1, flat_bottom=False)
            if i % 3 == 0:
                add_soft_foliage(f"Flower_{z_idx}_{i}", (lx + 0.08, ly - 0.08, lz + 0.08), (0.10, 0.10, 0.10), "FlowerPink", col, detail=1, flat_bottom=False)

    for i in range(36):
        ang = random.uniform(0, math.pi * 2)
        rad = random.uniform(0.55, 2.1)
        sx = 0.2 + math.cos(ang) * rad
        sy = 0.3 + math.sin(ang) * rad
        sz = random.uniform(1.0, 4.9)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=random.uniform(0.032, 0.068), location=(sx, sy, sz))
        sp = bpy.context.active_object
        sp.name = f"Spore_{i}"
        sp.data.materials.append(MATS["GlowSpore"])
        link_obj(sp, col)

# ==========================================
# 9. 灯光与等轴测长焦相机
# ==========================================
def setup_camera_and_lights():
    col = "06_Camera_Lights"

    bpy.ops.object.light_add(type='SUN', location=(-10, -8, 15))
    sun = bpy.context.active_object
    sun.name = "Key_Sun"
    sun.data.energy = 3.4
    sun.data.color = (1.0, 0.96, 0.86)
    sun.data.angle = math.radians(14)
    sun.rotation_euler = (math.radians(46), math.radians(14), math.radians(-40))
    link_obj(sun, col)

    bpy.ops.object.light_add(type='AREA', location=(11, -5, 6.5))
    fill = bpy.context.active_object
    fill.name = "Fill_Light"
    fill.data.energy = 280
    fill.data.size = 9.0
    fill.data.color = (0.72, 0.90, 0.96)
    fill.rotation_euler = (math.radians(65), 0, math.radians(65))
    link_obj(fill, col)

    bpy.ops.object.camera_add(location=(-18.0, -18.5, 13.8))
    cam = bpy.context.active_object
    cam.name = "Diorama_Camera"
    cam.data.lens = 85
    target = Vector((0.15, 0.0, 3.65))
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.camera = cam
    link_obj(cam, col)

# ==========================================
# 主入口
# ==========================================
def main():
    clear_scene()
    setup_render_and_compositor()
    init_materials()
    build_base()
    build_architecture()
    build_giant_tree()
    build_props()
    build_foliage_and_spores()
    setup_camera_and_lights()
    print("✅ V2 精修版场景生成完成！按小键盘 0 进入预设机位，按 F12 渲染成品图。")

if __name__ == "__main__":
    main()
