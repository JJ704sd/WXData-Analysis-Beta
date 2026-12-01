# 四类聊天离线解析助手 v91 交接

个微、企微群聊的同一张消息表里出现重复本地编号时，v91 可以分别保留两次发言，并把引用和画像证据链接到对应原消息。桌面端可按名称或 ID 筛选会话，在解析过程中查看进度，完成复核后直接打开正式导出目录。

[个微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v91/WeChat-Group-Offline-v91-Windows-x64.zip) · [企微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v91/WeCom-Group-Offline-v91-Windows-x64.zip) · [个微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v91/WeChat-Direct-Offline-v91-Windows-x64.zip) · [企微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v91/WeCom-Direct-Offline-v91-Windows-x64.zip)

完整解压对应包并运行 `Start.cmd`。输入仍为明文 SQLite 副本和本地附件。命令行及输入布局见[运行说明](source/README.md)，前一版的跨群引用与发送人冲突处理见 [v90 交接](../offline-chat-v90/README.md)。

## 群聊证据与解析质量

- **同编号的两次报价。** 两个群聊包各输入 5 条消息。v90 导出了全部 5 条，但只有 4 个不同的消息 ID，生成画像时因内容冲突中断。v91 产生 5 个不同 ID，保留两个相同的 `localId` 和两个不同的 `provenance.sourceRowId`。引用页面的“查看被引用的原消息”指向第二份报价。只解析第二天时，其 ID 与完整日期范围内的 ID 一致。普通唯一编号继续使用原格式。
- **个微转发缺项。** 原文声明 5 条、实际仅列出 2 条的样本，v90 返回完整。v91 保留两条可读正文，输出 `declared_count_mismatch`，在业务阅读中分别显示声明和实际条数。声明和实际均为 2 的样本正常读取。
- **企微媒体字段缺失。** 图片消息只有未知字段时，v91 保留图片类型和原始载荷，解析状态标为 `unsupported_media_schema`。带摘要和大小的对照图片仍通过。另用“文本、文件、文本”混合转发，核对两侧的文字及中间附件的原始字节和摘要。

要修复已有导出中的重复编号，请从明文副本重新解析。冲突项用当前副本的 SQLite 来源行区分；跨独立重建的数据库是否仍可用同一行号，本轮未验证。[双版本及逐包结果](validation/packages.json)

## 桌面操作

1. 选择副本并读取会话，可按名称或 ID 筛选。同名时按 ID 区分。列表保留仍然匹配的当前选择；只剩一个结果时自动选中。选择保存位置后可开始解析。
2. 窗口显示当前解析阶段、已处理消息条数或附件检查进度。完成后显示所选会话、总条数和正文或字段需复核的条数。“预览”可打开本次材料。该数字按根消息解析状态统计，媒体原件等缺口仍需在预览中核对。
3. 四项复核都完成后可正式导出。用“打开导出目录”查看文件，或选择“供应商画像”。改选会话、日期、附件目录或 OCR 设置后须重新解析，旧复核勾选会清除。

四个入口分别用隐藏的原生 Tk 窗口执行真实业务回调，从选会话到解析、导出和画像共核对 13 条证据。另检查无匹配搜索、忙碌时锁定会话、进度回传及复核按钮状态。测试替代了系统打开文件、供应商名称和发言人弹窗，未做人工鼠标操作或不同屏幕缩放的视觉验收。[桌面回读](validation/desktop.json) · [桌面交互回归](validation/test_desktop_workflow.py)

## 单机解析耗时

Windows x64 本地盘，OCR 关闭。v90 和 v91 从各自 ZIP 中的 EXE 启动，使用同一批合成库，五轮轮换版本和负载顺序，每轮使用新复核目录。表中是完整 `prepare` 的中位数，包括进程启动、快照、正文解析和预览写盘。每轮都核对全部短文本或全部转发子项。

| 入口 | 输入 | v90 | v91 |
| --- | --- | ---: | ---: |
| 个微群聊 | 800 条短文本 | 0.685 秒 | 0.521 秒 |
| 个微群聊 | 60 条纯文本转发，每条 20 个子项 | 0.462 秒 | 0.390 秒 |
| 企微群聊 | 800 条短文本 | 0.522 秒 | 0.484 秒 |
| 企微群聊 | 60 条纯文本转发，每条 20 个子项 | 0.439 秒 | 0.417 秒 |

个微的 800 条短文本原先逐条尝试创建附件目录，v91 每次导出创建一次。对应媒体处理函数的三轮中位耗时由 163.2 毫秒降至 2.4 毫秒。企微先判断转发中是否含媒体，60 条纯文本转发的媒体处理耗时由 22.2 毫秒降至 1.0 毫秒。该分段另在同版源码独立计时。真实群库及附件密集型导出的端到端耗时仍待测量。[逐轮完整耗时](validation/packages.json) · [媒体环节计时和调用数](validation/media-stage.json)

## 验收与维护

2026-12-01 四个 ZIP 均以命令行从读取会话运行到正式导出和画像。两个群聊包额外重放原有的 15 个个微、10 个企微基础场景，核对预设类型、状态和字段。所有包中的 49 个项目模块和启动脚本均与交付源码的编译结果一致。维护人员安装源码依赖后，可运行 `python validation/test_group_parsing.py` 和 `python validation/test_desktop_workflow.py`。

[包内模块与混合附件核对](validation/frozen-modules.json) · [源码清单](source-manifest.json) · [文件摘要](SHA256SUMS.txt)
