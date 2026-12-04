# Gemini 3D Diorama Project

> [![在线查看效果](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E6%9F%A5%E7%9C%8B%E6%95%88%E6%9E%9C-Gemini%20Share-7c3aed?style=for-the-badge)](https://share.gemini.google/xuurJM5F49IS)
>
> 说明：这是 Blender Python 脚本项目，不是网页，因此**没有可嵌入的网页预览**。
> 上面的「在线查看效果」是 Gemini 原始分享页，可在线看到这个 3D 场景；本地生成方式见下文。

一个由 Gemini 生成的 Blender 程序化 3D 场景脚本：破败双层建筑、巨型榕树、水池、黄色小车、电线挂藤、发光孢子与等轴测长焦相机。

原始分享链接：<https://share.gemini.google/xuurJM5F49IS>

## 文件

- `generate_scene.py`：完整的 Blender Python 生成脚本，兼容 Blender 3.6 ~ 5.0+。

## 使用方法

### 方法一：Blender 文本编辑器

1. 打开 Blender。
2. 切换到 **Scripting** 工作区。
3. 打开 `generate_scene.py`。
4. 点击 **Run Script**。
5. 生成完成后，按小键盘 `0` 进入预设机位，按 `F12` 渲染。

### 方法二：命令行后台运行

```bash
blender --background --python generate_scene.py
```

脚本当前只负责生成场景，未内置命令行渲染参数解析。如需后台渲染，请在脚本末尾添加：

```python
bpy.context.scene.render.filepath = "//render.png"
bpy.ops.render.render(write_still=True)
```

## 场景内容

- 固定随机种子 `random.seed(108)`，每次生成布局一致
- 手绘做旧材质库（AO + 噪波斑驳）
- 树冠按世界高度 Z 自动渐变
- Eevee 渲染、AgX 色彩管理、辉光合成器
- 分组管理：`01_Base`、`02_Building`、`03_Tree`、`04_Props`、`05_Foliage_Atmosphere`、`06_Camera_Lights`
