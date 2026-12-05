# Lumen 团队作为 MCP 服务

让 Claude Code、Codex、OpenClaw 等支持 MCP 的程序直接把任务交给 Lumen 团队。服务走 stdio：客户端启动它，用标准输入输出说话。

> 方向说明：`codedoctor/mcp_bridge.py` 是反方向的——Lumen 把自己的工具交给它启动的引擎用。这里的 `codedoctor/mcp_server.py` 是把整个 Lumen 团队交给别的程序用。

## 工具

| 工具 | 做什么 |
|---|---|
| `lumen_projects` | 列出这台电脑上的 Lumen 项目，以及它是不是正开在 Lumen 窗口里 |
| `lumen_start_task` | 发起任务，立即返回任务编号。可选：`project`、`model`（写成 服务/模型）、`engine`（claude_code / codex / antigravity）+ `engine_model` + `effort`、`tier`（综合模式档位 t1–t6）、`thinking` |
| `lumen_task_status` | 进度（可读的一行行记录）和是否结束；`after` 只取新的 |
| `lumen_wait` | 等到任务结束（最多 600 秒）再返回状态 |
| `lumen_task_result` | 结果：回答、团队分工、改了哪些文件、测试结论；`diff: true` 附上每个文件的差异 |
| `lumen_cancel_task` | 停止任务（连同子任务） |
| `lumen_undo_task` | 撤回一次已结束任务改动过的文件（只撤 Lumen 的 Agent 写的、之后没人再改过的） |

不给模型参数时，用你最后一次在 Lumen 输入框里选的模型和档位。

## 项目开着和没开着

- **项目开在 Lumen 窗口里**：一个项目同一时间只能有一个服务。任务、停止、撤回会交给窗口（`codedoctor/inbox.py`），像你在窗口输入框里发的消息一样运行：你能在窗口里看到它，需要批准的操作按你在窗口里选的“批准方式”问你（也可以在手机上同意，见 设置 → 通知与遥控）。
- **项目没开**：任务在 MCP 服务自己的进程里运行，和 `codedoctor fix` 一样。
- 查进度、取结果两种情况都能用。

## 在 Claude Code 里添加

便携版（把路径换成你解压 Lumen 的位置）：

```powershell
claude mcp add lumen --scope user -- "D:\Lumen\python\python.exe" -m codedoctor.mcp_server
```

从源码运行（setup.ps1 建的 .venv）：

```powershell
claude mcp add lumen --scope user -e PYTHONPATH=D:\CodeDoctor\code-doctor\daemon -- "D:\CodeDoctor\code-doctor\.venv\Scripts\python.exe" -m codedoctor.mcp_server
```

加好后在 Claude Code 里输入 `/mcp` 能看到 `lumen`。然后可以说：“用 lumen 团队修一下 site 项目里登录失败的问题，等它做完把结果告诉我。”

## 在 Codex 里添加

在 `%USERPROFILE%\.codex\config.toml` 里加：

```toml
[mcp_servers.lumen]
command = 'D:\Lumen\python\python.exe'
args = ["-m", "codedoctor.mcp_server"]
startup_timeout_sec = 30
tool_timeout_sec = 660
```

或用命令：`codex mcp add lumen -- "D:\Lumen\python\python.exe" -m codedoctor.mcp_server`。

`tool_timeout_sec` 要比 `lumen_wait` 的等待时间长。

## 在 OpenClaw 或其他 MCP 客户端里添加

大多数客户端用同样的 JSON 写法（`mcpServers`）：

```json
{
  "mcpServers": {
    "lumen": {
      "command": "D:\\Lumen\\python\\python.exe",
      "args": ["-m", "codedoctor.mcp_server"]
    }
  }
}
```

从源码运行时再加 `"env": {"PYTHONPATH": "D:\\CodeDoctor\\code-doctor\\daemon"}`。如果你的 Lumen 数据不在默认位置，也在 `env` 里设 `CODEDOCTOR_HOME`。

## 测试

`tests/daemon/test_mcp_server.py` 用一个最小的 MCP 客户端（stdio 上的 JSON-RPC）跑完整流程：initialize → tools/list → 发起任务 → 等待 → 取结果（含差异）→ 撤回；另一个测试让项目开在窗口里，任务经窗口运行。模型是脚本模型，不调用真模型。
