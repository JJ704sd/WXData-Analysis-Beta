# 四类聊天离线解析助手 v88 交接

供应商只发表格、未在聊天正文中写出报价时，v88 可以从画像页下载《供应商表格摘录.csv》，按文件名和工作表位置筛选报价并核对原消息。下载对应 Windows x64 程序包，完整解压后运行 `Start.cmd`。输入为使用者准备的明文 SQLite 副本和本地附件。[运行与构建说明](source/README.md) · [v87 原消息定位与目录移动说明](../offline-chat-v87/README.md)

| 入口 | 表格纳入条件 | 验收样本的消息总数 | 首日纳入的文件消息 | 摘录段数 |
| --- | --- | ---: | ---: | ---: |
| [个微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v88/WeChat-Direct-Offline-v88-Windows-x64.zip) | 已确认的会话对方来信 | 5 | 2 | 8 |
| [个微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v88/WeChat-Group-Offline-v88-Windows-x64.zip) | 所选时段内明确指定的群发言人 | 6 | 2 | 8 |
| [企微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v88/WeCom-Direct-Offline-v88-Windows-x64.zip) | 已确认的会话对方来信 | 5 | 2 | 8 |
| [企微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v88/WeCom-Group-Offline-v88-Windows-x64.zip) | 所选时段内明确指定的群发言人 | 6 | 2 | 8 |

## 从表格金额回到原消息

1. 选择本人账号、会话和附件目录，解析并复核后正式导出。群聊画像还需选择属于供应商的发言人。
2. 打开画像的“供应商直接发送的文件”，下载表格摘录。每段对应正式材料已有的一个位置，可能是数据行、表头、隐藏状态或其他注释。可按文件名、工作表、单元格文本查找；金额、单位、隐藏行和隐藏列标记随原文保留。
3. 用 CSV 里的证据 ID 在画像中定位该条发送记录，选择“打开正式导出的原消息”。也可以用复核编号和消息行号核对正式导出的 `messages.jsonl`。Excel 导入时可把长数字 ID 列设为文本。

摘录使用直接归属供应商、时间在所选范围内、含已提取 XLSX 或 XLS 片段的文件消息。相同工作簿发送两次会保留两个消息 ID 和相同的原件 SHA-256。附件作者和条款有效性仍需人工核对。正文关键词维度继续统计对象的发言文本。缺少可摘录的表格时，画像不显示下载入口。

## 金额怎样显示

四个 v87 入口在合成工作表“海运报价”中均能找到 B2 和 C2，原先这两格呈现原始数值和格式代码。v88 可读取常见的单段固定小数货币格式，包括带引号的币种文字、常见货币符号、带地区代码的货币符号以及末尾的单位。显示值发生舍入时，保留原始数值，不进行汇率换算。多段条件格式等复杂格式继续显示原值和格式代码。

本次 B2 的原值是 1234.565，格式为 `"USD "#,##0.00"/柜"`。C2 原值 12.5，格式为 `[$€-407]#,##0.00`。实际摘录如下。

```text
A2=深圳至东京	B2=USD 1,234.57/柜 [原值: 1234.565]	C2=€12.50
```

## 验收与版本交接

2026-12-01 在 Windows x64 分别解压四个 ZIP，从各自的 EXE 运行读取会话、准备复核、正式导出和生成画像。使用同一份合成 XLSX，由供应商重复发送两次，本人另发一次；样本还含次日、日期未知以及群内其他成员发送的记录。

- 四包共收到 22 条合成消息。首日画像共纳入 8 条文件消息和 32 段表格内容。逐段对照正式消息、文件摘要、发送人和证据 ID，核对了 8 行报价及 8 行隐藏旧价。两类群聊的“仅整理上下文”均未生成摘录。
- 用个微私聊包另外解析合成 BIFF8 XLS，核对了 `工作表 audit 行 1` 的百分比和前导零编号。用个微群聊包从 v87 已复核材料生成摘录，既有单元格原文逐字保留。要获得新版格式显示，需从副本重新解析、复核并正式导出。
- 画像的 `report.json` 在有摘录时增添 `spreadsheetExtract`，包含文件名、文件消息条数和提取片段数。`manifest.json` 记录该 CSV 的字节数与 SHA-256。

本轮验证了四个程序包的命令行与桌面共用业务入口，未做鼠标操作、真实客户库耗时或全量 Excel 格式兼容性测试。四包内的 49 个冻结项目模块与本次源码重新编译比对一致。[逐包验收和 ZIP 摘要](validation/packages.json) · [冻结模块记录](validation/frozen-modules.json) · [源码清单](source-manifest.json) · [文件摘要](SHA256SUMS.txt)
