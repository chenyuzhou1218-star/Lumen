# CodeDeck

**打开：** 在 Lumen 的插件页点它。

做幻灯片和文档，直接得到 PowerPoint、Word、PDF 和网页。不用装 Office，也不用联网。

## 怎么用

**幻灯片**：左边是每一页的缩略图，中间是当前这一页，右边填字。改一个字，画面马上跟着变。点“加一页”从 20 种版式里挑，拖动缩略图换顺序，“整份”里换主题、放标志和公司名、换成自己品牌的颜色。点“生成”出文件，点“放映”在浏览器里全屏讲（方向键翻页，Esc 退出）。

**文档**：用 Markdown 写，出 Word 和 PDF，可以带封面和目录。

在 Lumen 里输入 `@CodeDeck`，说清楚给谁看、讲什么，AI 也能做。写法见 [AI_GUIDE.md](AI_GUIDE.md)。

## 成品能做什么

- PPT 在 PowerPoint、WPS、Keynote 里都是能改的：标题是标题、图表是真图表（右键能编辑数据）、表格是真表格、讲稿在备注里、颜色跟着主题走。
- 从 Excel 复制一块，粘进图表或表格的格子就行。
- 图片自动转正、裁成合适的比例，不会拉变形；放不下的字会缩小，还放不下就告诉你是哪一页。
- PDF 带书签，Word 有导航目录，长表格自动续页、表头每页重复。

## 做不到的

动画、插入视频和声音、套用公司自己的 PPT 模板文件、改已有的 PPT 或 Word、脚注。

## 命令

```bash
python codedeck.py init 汇报            # 新建幻灯片，加 --doc 是文档
python codedeck.py outline 汇报 大纲.md   # 从大纲生成
python codedeck.py build 汇报           # 成品在 out/
python -m unittest discover -s tests   # 测试
```

你做出来的文件归你，可以商用，见 [授权说明.md](授权说明.md)。
