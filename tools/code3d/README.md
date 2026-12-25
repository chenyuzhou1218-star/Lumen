# Code3D

做 3D 画面和 3D 模型。写几行代码（或者说一句话让 AI 写），你电脑上的 Blender 在后台把它变成真实的画面。

**先要有 Blender**：它免费、开源，从 [blender.org](https://www.blender.org) 或系统的软件商店装好就行，Code3D 会自己找到它。

**打开：** 在 Lumen 的“插件”里点 Code3D。

## 三步做一张

1. 点“新建”，挑一个带图的场景（静物、客厅、咖啡馆、山湖、海边、城市夜景……），马上就有画面。
2. 在右边点“积木”加东西，或者点“AI 建模”用一句话改：“把杯子换成蓝色，光从左边来”。
3. 点“成片”出高清图，点“导出”拿走模型。

## 导出成什么

| 格式 | 拿去做什么 |
|---|---|
| PNG | 海报、商品图、文章配图 |
| GLB | 网页展示、CodeGame 和其它游戏引擎 |
| USDZ | 发到苹果手机，直接摆到桌上看 |
| FBX、OBJ | Unity、Unreal、3ds Max、C4D |
| STL | 3D 打印，单位是毫米 |
| Blend | 在 Blender 里接着改 |

导出时会把材质画成贴图，颜色、粗糙度、凹凸都带走，所以要等几秒到一分钟。默认只导出东西，不带房间和地面。

## 几个实际情况

- **预览不是实时的。** 窗口里的画面都是真渲染出来的。要实时转动，点“在 Blender 打开”，那是一份副本，在那里改的不会写回代码。
- **速度看电脑。** 弱一点的电脑，预览几秒到一分钟，1280×720 的成片一到五分钟。只用处理器，优先级调低，留一个核给别的程序。
- **大场景适合出图，不适合导出模型。** 一片树林有几百万个面，网页打不开。
- **不做真人和卡通角色**，也不做零件尺寸要对得上的东西，那是 CodeCAD 的事。
- **scene.py 只能读写自己的项目文件夹**，不能联网，不能启动程序。这能挡住误操作，但不是绝对的沙箱。

## 命令行

```bash
python code3d.py init myscene
python code3d.py render myscene --quality final
python code3d.py export myscene --format glb --things
python -m unittest discover -s tests
```

所有命令都用一行 JSON 回答。`code3d schema` 列出全部函数，AI 的写法见 [AI_GUIDE.md](AI_GUIDE.md)，商用说明见 [授权说明.md](授权说明.md)。Blender 装在别处时，设环境变量 `CODE3D_BLENDER`。
