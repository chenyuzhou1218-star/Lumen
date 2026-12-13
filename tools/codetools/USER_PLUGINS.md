# 自制插件 · Your own plugins

CodeTools 的插件就是一个 Python 文件。自带的在 `plugins/` 里；你自己的放在 Lumen 的数据文件夹里，CodeTools 更新时不会碰它们。

A CodeTools plugin is one Python file. The built-in ones are in `plugins/`; yours live in Lumen's data folder, where an update of
CodeTools never touches them.

## 两种做法 · Two ways

1. **让 Lumen 的团队写。** 在 Lumen 的“插件”页点“自制插件”，用一句话说你要的小工具（比如“把文件夹里的图片按拍摄日期改名”）。
   团队把它写成插件，先在样例上跑一遍，把结果给你看。你在插件页点“装上”，它才进入列表。以后可以“改一下”或“删掉”。
2. **自己写。** 把 [`plugin_template.py`](plugin_template.py) 复制到插件文件夹，改个名字（不要以 `_` 开头），改成你要的样子。
   插件页和 CodeTools 窗口下次打开时就会在“我的插件”里看到它。

1. **Have Lumen's team write it.** On Lumen's 插件 page, press 自制插件 and say in a sentence what the tool should do. The team writes
   it as a plugin and runs it on a sample; you see the result, and it joins the list only when you press 装上 (install). It can be
   changed (改一下) or removed (删掉) later.
2. **Write it yourself.** Copy `plugin_template.py` into the plugin folder, rename it (not starting with `_`) and change it.

## 插件文件夹 · The plugin folder

- `CODETOOLS_USER_PLUGINS`，没有设就是 `<Lumen 的数据>/plugins`（`CODEDOCTOR_HOME`；没有设时是用户目录下的 `.codedoctor`）。
- 以 `_` 或 `.` 开头的文件不算插件。`.waiting/` 是试过、等你确认的；`.removed/` 是删掉的（文件还在，可以拿回来）。

## 格式 · The format

和自带插件完全一样（`kit.py`）：

```python
from kit import Action, Field, Plugin, Stop, done, need, number, path_of

def run(a, out):                 # a: 填的内容（按 Field 的 key）；out: 放结果的文件夹
    ...
    return done('做好了', files=[...], pictures=[...], table=[['甲', 1]], warnings=[...])

PLUGIN = Plugin('my-id', '名字', '我的插件', '一句话说明', [
    Action('go', '按钮上的字', [Field('folder', '文件夹', 'folder')], run, sample={'_setup': make_sample}, changes=False),
])
```

- **id**：小写英文字母、数字、`-`、`_`，最多 40 个，不能和自带插件重名。
- **Field 的种类**：`text` `area` `number` `file` `folder` `choice`（配 `choices`）`check`。`value` 是初始值，`hint` 是提示。
- **结果**：`done(...)` 里的文字、文件、图片（.png）、表格（第一行是表头）、提醒，窗口和 Lumen 都会照样显示。
- **说不行**：`raise Stop('要填文件夹')` —— 用人话说哪里要改，窗口里会照样显示。
- **样例（sample）必须有**：每个动作的 `sample` 是真的输入。要用文件的，写一个 `_setup(out)` 在 `out` 里先做出样例文件，
  返回 `{字段: 路径}`。试插件（`codetools try`）时样例里的路径必须在样例自己的文件夹里，所以试的时候绝不会碰你的真文件。
- **会改文件的动作**要写 `changes=True`：窗口在运行前会先问你。插件不要删除文件；要“整理”就移动或复制，并且先列出计划。
- **结果用新名字写**：`out` 可能就是原文件所在的文件夹，所以不要写成 `out / 原文件名`。没写 `changes=True` 的动作如果改动了它读的文件，试的时候会被拦下。
- **组（group）**：你的插件都放在“我的插件”下，文件里写什么组都一样。
- 载入超过 10 秒、出错、或调用 `exit()` 的文件不会让列表坏掉：它会在“我的插件”下面用文字说清楚哪一行出了什么错。

## 试一试 · Trying one

```bash
python codetools.py try <你的插件.py> --out <一个空文件夹>
```

它载入文件、检查格式，并把每个动作在样例上真的跑一遍；最后一行是 JSON：`ok`、每个动作的文字、文件和图片，出错时是哪一行。

## 安全 · Safety

插件就是代码，运行它就是在你的电脑上运行代码。Lumen 的 AI 用插件时（试插件、运行插件）和用其它做东西的工具一样，
要你在设置里允许“写文件”和“运行命令”，并且按你选的批准方式来问你。只装你看过结果、信得过的插件。

A plugin is code: running it runs code on your computer. When Lumen's AI tries or runs one, it asks for the same permissions as
Lumen's other making tools (writing files and running commands, by your approval setting). Install only plugins you trust.
