# CodeData

**打开：** 在 Lumen 的插件页点它。

把 Excel 或 CSV 变成一份能发出去的分析报告。报告里每个数字都是从原始文件算出来的，能重算、能追到出处。

## 怎么用

1. 点“加入文件”，放进 Excel、CSV、TSV 或 JSON。
2. 左边会列出每一列是什么、有没有重复行、空格子、离得特别远的数，并替你选好看哪个数、按什么分。不合适就改。
3. 点“做报告”。右边就是成品：合计、走势、每组的排名和图表，另有 A4 的 PDF，每组一个 Excel。

想更细，点右上角“代码”改那份分析脚本，再点“生成报告”；“复核”会全部重算一遍，对比每个数字。也可以让 Lumen 的团队来做：`@CodeData`。写法见 [AI_GUIDE.md](AI_GUIDE.md)。

## 说清楚的几件事

- 编码 UTF-8、GBK、UTF-16，分隔符逗号、分号、制表符、竖线都能读。十万行的表，体检约 3 秒，整份报告约 10 秒。
- 完全一样的行当作重复录入去掉，去了几行、哪些格子没算，都写在报告最后。原文件不会被改动。
- 它只说数字是多少，不替你下“因为”的结论。每组不到 30 条会提醒。
- 做不到的：老的 .xls（先另存成 .xlsx）、超过内存大小的表、统计检验和预测模型（脚本里可以自己写）。

## 命令

```bash
python codedata.py init 分析
python codedata.py auto 分析                      # 自动选列，出整份报告
python codedata.py auto 分析 --value 金额 --by 城市
python codedata.py xlsx 报价 --text-file 表.txt    # 把文字做成真的 Excel
python -m unittest discover -s tests              # 测试
```

你做出来的报告和表格归你，可以商用，见 [授权说明.md](授权说明.md)。
