# Windows 桌面解析助手 v98

先下载完整仓库，在仓库根目录打开 PowerShell。使用带 Tcl/Tk 的 Python 3.14 和 uv 安装依赖。

```powershell
uv venv --python 3.14 .venv
uv pip install --python .venv\Scripts\python.exe -r deliverables\supplier-profile-v80\WeBridge\requirements.txt
```

登录本人有权使用的微信或企业微信账号。打开 `scripts\chat-assistants`，双击对应脚本。

| 助手 | 启动脚本 | 版本 |
| --- | --- | --- |
| 个人微信群聊 | [01-wechat-group.cmd](01-wechat-group.cmd) | 1.51.19 |
| 个人微信私聊 | [02-wechat-direct.cmd](02-wechat-direct.cmd) | 1.20.17 |
| 企业微信群聊 | [03-wecom-group.cmd](03-wecom-group.cmd) | 1.51.19 |
| 企业微信私聊 | [04-wecom-direct.cmd](04-wecom-direct.cmd) | 1.20.17 |

首次使用点击“一键自动配置”。有多个账号时，先核对账号和企业。搜索并勾选会话，选择日期及媒体范围后点击解析。预览中核对发言人、引用、转发与附件缺口，确认后再正式导出。生成供应商画像材料时，请逐条核对原消息和发言人。

## 企微私聊显示 0 个会话时

关闭旧窗口，从 `04-wecom-direct.cmd` 重新启动，核对窗口版本和“账号设置”。1.20.17 可依据双人会话 ID 和同账号通讯录还原联系人。仍然为空时，确认企微客户端已同步该账号的本地私聊记录后刷新。无法确认对方身份的会话不参与画像归属。

图文混排中的文字、图片和表情按原位置标记。原件是否可预览取决于本机缓存。企微群名优先读取会话备注和名称，再读取群资料，未同步时显示群 ID 尾号。

## 核对版本与构建

在仓库根目录运行以下命令，只查询源码版本和会话模式。

```powershell
.\scripts\chat-assistants\04-wecom-direct.cmd -Capabilities
```

结果应包含 `"version": "1.20.17"` 和 `"conversationMode": "direct"`。本目录的 [start.ps1](start.ps1) 优先使用本机 `deliverables/supplier-profile-v80/WeBridge/build/desktop-v98/packages/` 下已构建的对应程序，缺少程序包时从源码启动。仓库提供源码和合成测试，不附带本机数据、密钥或运行包。

[桌面助手源码与构建](../../deliverables/supplier-profile-v80/README.md) · [操作指南](../../deliverables/supplier-profile-v80/WeBridge/docs/local-chat/操作指南.md) · [企微使用说明](../../deliverables/supplier-profile-v80/WeBridge/docs/local-chat/企微使用说明.md)
