# 四类聊天离线解析助手 v87 交接

v87 让接手人可以从供应商画像的一条报价直接打开正式导出中的原消息。下载对应的 Windows x64 程序包，完整解压后运行 `Start.cmd`。选择明文 SQLite 副本和本地附件，解析、预览并复核，正式导出后生成画像。[运行示例与源码构建](source/README.md) · [v86 交接](../offline-chat-v86/README.md)

| 客户端 | 私聊入口 | 群聊入口 |
| --- | --- | --- |
| 个微 | [个微私聊](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v87/WeChat-Direct-Offline-v87-Windows-x64.zip)，按联系人和收发方向识别对方 | [个微群聊](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v87/WeChat-Group-Offline-v87-Windows-x64.zip)，按时段内的根消息发言人 ID 选择，可多选 |
| 企微 | [企微私聊](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v87/WeCom-Direct-Offline-v87-Windows-x64.zip)，按会话成员及本人 ID 识别对方 | [企微群聊](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v87/WeCom-Group-Offline-v87-Windows-x64.zip)，按时段内的根消息发言人 ID 选择，可多选 |

## 移交正式导出与画像

从 `report.html` 展开证据，选择“打开正式导出的原消息”。链接使用消息的稳定 ID 定位 `chat.html` 内对应条目，同一份附件被多人转发或发送时，仍可逐条核对发言人和上下文。每条证据也保留复核编号及 `messages.jsonl` 的行号。历史材料缺少聊天阅读页时，可按文本定位信息查证。

正式导出与画像在同一磁盘时，链接使用相对路径。把两者放在同一上级目录并整体移交，保留相对位置即可继续跳转。分盘保存时，画像链接使用生成时的文件位置。正式导出单独换位置后，可以从新位置重新生成画像。复核和正式目录中的《解析结果.md》也改为目录内的相对链接，宿主使用的 `manifest.json` 展示路径仍记录生成时的位置。

## 日期与身份

群聊桌面候选名单和命令行 `--speaker` 使用同一口径。所选群成员在该时段须有至少一条已知日期的根消息。只有未知日期发言的账号无法单独绑定到该时段。时间未知的原文仍收录在画像证据中，单独计数。私聊继续依据已确认的对方及收发方向归属。两类客户端的清单会分别说明聊天图片 OCR、文档 OCR 的启用状态，实际识别结果见对应消息或附件。

## 逐包验收

2026-12-01 在 Windows x64 上逐一解压四个 ZIP 并启动各自 EXE。每个合成会话含 4 条原始消息，其中两人分别发送同一份工作簿，另一条报价在次日，另有一条日期未知。画像选择首日后，每包纳入统计 2 条、归属供应商 1 条，另保留 1 条时间未知的证据。

| 检查 | 验收结果 |
| --- | --- |
| 复核目录、正式目录分别改名 | 四包分别验证 32 个预览入口和 32 个正式导出入口，全部可定位到新目录内的文件。v86 个微群聊复现时，目录改名后有 8 个链接失效。 |
| 将画像和正式导出一起移动 | 12 条画像链接全部回到对应的原消息锚点，并与复核编号、消息行号、发言人和数据库位置逐条比对。正式目录名包含中文、空格、井号和百分号。 |
| XLSX 发送人与报价 | 8 条引用逐条核对原件 SHA-256、工作表“报价”、B2 和原值。对应显示为“B2=1,234.57元/柜 [原值: 1234.565]”。供应商文件表每包仅列入该供应商发送的 1 条。 |
| 群聊日期边界 | 个微和企微均保留日期未知原文；界面使用的候选命令与画像命令均排除了只有未知日期发言的账号。 |
| 上一版正式材料 | 从已移动的 v86 合成群聊正式导出生成 v87 画像，并另从 C 盘画像定位到 D 盘正式导出。跨盘的 4 条原消息链接全部匹配。 |

本轮覆盖命令行和桌面共用的解析、复核及画像逻辑。未使用鼠标操作桌面窗口，未测真实客户库耗时或 OCR 精度。正式导出性能的上一轮分段测量可查 [v85 报告](../offline-chat-v85/README.md)。

四个 ZIP 内的 49 个项目模块与交付源码重新编译比对一致。包名、大小与 SHA-256 见[逐包验收记录](validation/packages.json)。源码交接时可凭[源码清单](source-manifest.json)、[冻结模块记录](validation/frozen-modules.json)和[文件摘要](SHA256SUMS.txt)逐项核对。
