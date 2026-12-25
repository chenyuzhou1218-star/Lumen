# Making slides and documents with CodeDeck

Slides are `deck.json`. A document is `doc.md`, in Markdown. `build` makes the PowerPoint or Word file, a PDF with bookmarks, a web page (slides: press F to present) and a picture of each page. In PowerPoint everything stays editable: titles are titles, charts are real charts with their numbers, tables are tables, `notes` are the speaker notes.

## The way of working

1. Who reads it, and what should they do or know at the end? Write that down first.
2. Plan the story as a list of slide titles. Read the titles alone: they should tell the whole thing.
3. Write it, `build`, and LOOK at every page picture.
4. Fix what the warnings say, then what you see. At least two rounds. A page that is reported as not fitting is not finished.

## Slides

```json
{"title": "...", "theme": "清爽", "company": "", "author": "", "date": "", "footer": "", "logo": "logo.png", "accent": "#2458e6", "slides": [
  {"kind": "title", "title": "...", "subtitle": "...", "image": ""},
  {"kind": "agenda", "title": "...", "items": ["...", {"text": "...", "note": "..."}]},
  {"kind": "section", "title": "第一部分", "subtitle": ""},
  {"kind": "points", "title": "...", "points": ["...", {"text": "...", "note": "a smaller line under it"}], "takeaway": "one sentence in a band at the bottom"},
  {"kind": "cards", "title": "...", "cards": [{"title": "...", "text": "...", "image": ""}], "numbered": true},
  {"kind": "two", "title": "...", "left": {"title": "...", "points": []}, "right": {"title": "...", "points": []}, "emphasis": "right"},
  {"kind": "image", "title": "...", "image": "pictures/a.png", "side": "right", "points": []},
  {"kind": "hero", "title": "...", "subtitle": "...", "image": "a.jpg"},
  {"kind": "numbers", "title": "...", "numbers": [{"value": "87%", "label": "...", "note": ""}], "points": []},
  {"kind": "chart", "title": "...", "chart": {"type": "bar", "labels": [], "values": {"去年": [], "今年": []}, "unit": "万", "highlight": "三月"}, "points": [], "source": "..."},
  {"kind": "table", "title": "...", "rows": [["头", "头"], ["甲", "1,200"], ["合计", "1,200"]]},
  {"kind": "steps", "title": "...", "steps": [{"title": "...", "text": "..."}]},
  {"kind": "timeline", "title": "...", "items": [{"when": "2024", "what": "..."}]},
  {"kind": "matrix", "title": "...", "x": "投入 →", "y": "收益", "cells": [{"title": "...", "points": []}]},
  {"kind": "funnel", "title": "...", "items": [{"value": "100", "label": "...", "note": ""}]},
  {"kind": "team", "title": "...", "people": [{"name": "...", "role": "...", "text": "...", "image": ""}]},
  {"kind": "quote", "text": "...", "who": "...", "role": "...", "image": ""},
  {"kind": "big", "text": "one sentence, alone on the page", "note": ""},
  {"kind": "pictures", "title": "...", "images": ["a.png", {"path": "b.png", "caption": "..."}]},
  {"kind": "end", "title": "谢谢", "subtitle": "..."}
]}
```

Any slide may have `notes` (what to say aloud: the PowerPoint notes, and `out/讲稿.md`) and `source`. In any text `**words**` stand out and `[words](https://...)` is a link. `outline <folder> <outline.md>` turns a plain outline into a deck.

Themes: 清爽 商务 暖色 深色 水墨 科技 极简 森林; `accent` puts the user's own colour in. `font`: 微软雅黑 (on every Windows and in Office for Mac), 思源黑体, 思源宋体, 等线, 宋体, 楷体, Arial; the reader's computer needs the font too.

Charts: `bar` `hbar` (long names, ranking) `line` `area` (time) `stack` `percent` (parts over time) `donut` `pie` (one whole) `waterfall` (from one total to another; the first and last label are totals unless `totals` names them). `values` is a list, or `{"name": [...]}` for several. With two series the first is grey and the second in colour: put last year or the plan first. `highlight` keeps one bar in colour. As many labels as values, or it is refused.

Limits: numbers 4, steps 6, timeline 8, cards 8, team 8, funnel 6, pictures 6, matrix 4. A table over 14 rows goes on to further pages by itself. Text shrinks to three quarters to fit; what still does not fit is a warning. `image` paths are relative to the project; jpg, png, webp, any camera rotation.

- **The title is the conclusion.** Not 销售情况 but 华东的销售额占了四成.
- **One idea per slide.** Up to six short points. If it needs more, it is two slides.
- Never invent figures, quotes or names. Use what the user gave you, or leave it out.
- Vary the kinds: a chart or a number says more than a fifth list of points.

## Documents

Markdown: one `#` is the title (several are chapters), `##` to `#####` sections, lists in lists, `- [ ]` boxes, tables (`---:` aligns right), `> quotes`, ``` code, `![说明](picture.png)` (the words become the caption), **bold**, *italic*, ~~struck~~, `` `code` ``, links. `<!-- 换页 -->` starts a new page, `[TOC]` puts the contents there.

Settings go at the very top, all optional:

```
---
title: 运营手册
subtitle: 门店版
company: 山野咖啡
author: 周雨
date: 2026-12-23
version: V1.2
cover: 是          a cover page
toc: 是            a table of contents with page numbers
header: 内部资料    otherwise company · title
theme: 商务         colours of links and tables
---
```

The Word file has real heading styles, a real table of contents (its page numbers come from the PDF; in Word, right-click it and choose Update Field after editing), numbered lists that start again where they should, table headings that repeat on each page, and page numbers.

It does not do: animation, video or sound in slides, editing an existing .pptx or .docx, footnotes, or your company's own PowerPoint template file. Say so if asked.

Write everything the person will read (titles, slide and page text, narration, labels) in the language they wrote to you in; use 中文 only when they did. The examples and theme names in this guide being 中文 is not a reason to answer in 中文.
