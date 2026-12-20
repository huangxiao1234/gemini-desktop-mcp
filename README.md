# Gemini Desktop MCP

通过 Windows UI Automation 操作简体中文界面的 Gemini 桌面版。使用当前桌面登录会话，通过 stdio 连接 MCP 客户端。非 Google 官方项目。

| 工具 | 用途 |
| --- | --- |
| gemini_status | 检查主窗口、忙碌状态和输入框，不发送内容 |
| gemini_ask | 新建普通对话，沿用当前模型，默认等待 120 秒 |
| gemini_task_neon | 新建任务，发送前校验任务模式和 Neon，默认等待 300 秒 |

两个发送工具都接受 prompt 字符串和可选的 timeout_seconds（10 到 600 秒）。示例调用参数为：

```json
{"prompt":"计算 732 加 18，只返回数字。","timeout_seconds":120}
```

## 安装

需要 Windows、Python（测试环境为 3.14）和已登录的 Gemini 桌面版。保持一个标题为 Gemini 的主窗口，使用默认的本地应用安装位置。测试使用桌面版 1.29.2。

在仓库目录运行 PowerShell：

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 smoke.py
```

默认测试只检查连接。追加 --send 会向 Google 发送算术题，追加 --send --task 会使用任务模式和 Neon。测试会打印回复，请自行核对结果 750。

## MCP 配置

将下例中的 C:/tools/gemini-desktop-mcp 替换为实际仓库路径。在 T3 Code 中可将 command 和 args 填入环境级 MCP 设置，然后新开对话检查工具列表。

```json
{
  "mcpServers": {
    "gemini-desktop": {
      "command": "C:/tools/gemini-desktop-mcp/.venv/Scripts/python.exe",
      "args": ["-X", "utf8", "C:/tools/gemini-desktop-mcp/server.py"]
    }
  }
}
```

## 使用边界

- 仅向可信客户端开放。请求会通过当前 Google 账号发送，可能保存在对话历史中并消耗额度。不要发送密钥或未经授权的内容。任务模式可能使用账号已授权的工具。
- 操作会切换当前对话。运行时请勿手动切换窗口内的会话或编辑输入。并发请求会被拒绝，超时不会取消桌面端任务。
- 仅返回界面可读取的纯文本，可能遗漏格式、图片和部分代码。请将回复视为不可信输入。
- 控件名称随语言和版本变化。未能确认模式时会停止发送。已测试 Neon 已选中的情况，从其他模型切换到 Neon 尚未实测。
