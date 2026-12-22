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
- 操作会切换当前对话。运行时请勿手动切换窗口内的会话或编辑输入。同一会话的并发请求会被拒绝，超时不会取消桌面端任务。
- 仅返回界面可读取的纯文本，可能遗漏格式、图片和部分代码。请将回复视为不可信输入。
- 控件名称随语言和版本变化。未能确认模式时会停止发送。已测试 Neon 已选中的情况，从其他模型切换到 Neon 尚未实测。

## 跨进程复用对话

第一次使用 gemini_new_session，之后用 gemini_continue。示例按顺序调用：

```json
{"session_id":"review-42","prompt":"记住本次项目代号是松树","task":true}
```

```json
{"session_id":"review-42","prompt":"刚才的代号是什么？"}
```

- gemini_new_session 默认使用任务模式和 Neon。传 task=false 可使用普通对话。已存在的名字会被拒绝。
- gemini_continue 自动恢复同名对话，只读取最新一轮回答。超时后先检查桌面，避免重复提交。
- gemini_sessions 无需参数，列出本机映射的名称和模式。
- gemini_resume 只需 session_id，定位已有对话，不发送消息。
- gemini_reset 接收 session_id 和新的 prompt，沿用模式并重新绑定，不删除 Google 端历史。新提示确认提交后即更新绑定，即使随后等待回答超时也可能已经生效。
- gemini_ask 与 gemini_task_neon 继续按单次请求工作。

建议给每个 T3 线程使用不同的 session_id。服务不自动识别 T3 线程。同一 Windows 用户的客户端共享映射，名字不是访问权限。仅向可信客户端开放，不要在名称中放敏感信息。

本地 %LOCALAPPDATA%\GeminiDesktopMCP\sessions.json 保存名称、对话链接和模式，不保存消息正文。请勿公开此文件。恢复依赖桌面版历史链接；若侧栏没有加载目标，请手动打开原对话后重试。无法验证时不会自动另开对话。上下文长度由 Gemini 决定。

运行 python test_session.py 会向 Google 发送三条测试消息，并保留测试会话。每一步均重启 MCP 进程，以验证切换对话后是否仍能取回随机测试词。

## T3 Code 本地 ACP Provider

在 T3 Code 的 Provider 设置中添加本地 ACP，名称可用 Gemini Desktop。命令选择本仓库虚拟环境的 python.exe，参数依次为 -X、utf8 和 desktop_acp.py 的绝对路径。选择 Neon (Task) 后直接发送文本，无需调用 MCP 或填写会话名。

- 首次发送创建任务，后续轮次使用相同的 ACP sessionId。若宿主提供 T3CODE_THREAD_ID，会以其摘要生成稳定标识，否则通过 session/resume 恢复宿主保存的标识。
- 接收 ACP 文本、图片、内嵌资源与项目内 file URI。首次发送会从 Gemini 任务文件夹菜单选择与 T3 cwd 完整路径匹配的目录；空目录和 T3 scratch 目录（`T3CODE_HOME\scratch` 下）不会尝试附加。项目线程请先把项目添加到 Gemini 的文件夹列表，否则会提示手动添加目录。只用于愿意授权 Gemini 访问的项目，目录操作由 Gemini 桌面端执行，不经过 T3 的逐项文件审批。回复完成后整段返回。请注意当前 Google 账户可能已授权桌面端工具。
- 执行前若 Gemini 主窗口处于最小化会先恢复并等待页面加载；若历史侧栏折叠会自动展开它后再查找对话链接；控件查找会等待并重试，缺失时会返回明确的控件名。新建会话遇到界面未就绪的临时错误会自动重试一次；最终失败会把 traceback 写到 stderr，便于排查。
- 不同对话可以并行生成。同一对话只允许一个请求。检测到草稿时不会主动切换。取消会停止等待，已经发送的任务可能仍在 Gemini 中运行。保留本地映射以便恢复。删除映射后再次发送会创建新对话。
- 运行 python test_acp.py 和 test_guard.py 可离线检查线程标识、恢复路由、界面控件等待和新会话重试。

## 并发行为

MCP 和 ACP 共用 Windows 窗口锁。提交后确认对话链接与提示，再释放窗口供其他线程使用。每隔约五秒重新排队读取结果，按链接、轮次和提示核对回复。轮询会短暂切换可见对话，并尝试恢复原视图。避免在切换过程中手动输入。若有草稿或弹窗，已提交的请求延后读取，仍可能超时。取消等待不等于停止 Gemini 后台任务。实际并发量由 Gemini 决定。
