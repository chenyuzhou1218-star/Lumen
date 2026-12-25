# CodePDF

PDF 的常见操作：照片转 PDF、合并、拆分、压缩、扫描件转文字（OCR）、水印和盖章、加页码、加密码、去密码、改页面大小、旋转、保留或删除页、提取文字、每页转图片。原文件不会被改动或删除，结果是新文件，默认放在原文件旁边的 `CodePDF` 文件夹（或 `--out`）。

```
codepdf run <tool> --args-file args.json [--out 文件夹]
```

`schema` 列出每个 tool 要填什么。tool：`images`、`merge`、`split`、`compress`、`ocr`、`stamp`、`number`、`lock`、`unlock`、`size`、`rotate`、`pick`、`text`、`pictures`。页码写成 `1-3,5,8-`（从 1 开始，空 = 全部）。

`images` 的 `files` 里可以放一个文件夹，代表里面按文件名排好的全部图片（扫描件、拍的文档）。
`images` 会连子文件夹一起放；相机拍的 JPG 原样放进去，不再压一遍；打不开的跳过，写在 `warnings`。
`merge` 给每个文件加一个书签。
`text` 只读 PDF 自带的文字层：扫描件没有文字层，`warnings` 会说，这时用 `ocr`。
`ocr` 用 Windows 或 Mac 自带的识别（离线），得到能搜索能复制的 PDF 和一份 .txt。会有错字：名字、数字、金额要提醒用户核对，不要当成准确的引用。Linux 上没有。
`stamp` 放水印文字（`text`）或图片（`image`，标志或电子章）。替用户盖章之前，先确认是他自己的章、他要盖在这份文件上。
`lock` 是 AES-256。密码由用户给，不要自己编，也不要写进文件名或报告里。
`pictures` 把页画成 PNG 或 JPG，`dpi` 36 到 600（72 看屏幕，150 阅读，300 打印）。

1. 先问清用户要对哪个文件做什么；路径是这台电脑上的路径。
2. 运行，读 `lines` 和 `files`，告诉用户结果在哪里。
3. 出错时 `error` 是一句人话，照实告诉用户。
