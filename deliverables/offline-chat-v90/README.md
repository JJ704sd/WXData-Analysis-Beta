# 四类聊天离线解析助手 v90 交接

v90 修复了个微群聊的两处证据归属问题。发送人映射与已认识的账号前缀冲突时，报价仍保留在上下文，等待核对发言人。引用明示来自另一个群时，即使本群有相同编号和发言人，也不会生成本群原消息链接。需要更新历史时间线或引用依据时，请用明文副本重新解析、复核、导出并生成画像。

[个微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v90/WeChat-Group-Offline-v90-Windows-x64.zip) · [企微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v90/WeCom-Group-Offline-v90-Windows-x64.zip) · [个微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v90/WeChat-Direct-Offline-v90-Windows-x64.zip) · [企微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v90/WeCom-Direct-Offline-v90-Windows-x64.zip)

解压后运行 `Start.cmd`。输入布局、群成员选择与 CLI 示例见[运行说明](source/README.md)。毫秒时序和混合转发完整性的处理沿用 [v89](../offline-chat-v89/README.md)。

## 复核群聊材料

| 场景 | v89 实测 | v90 实测 |
| --- | --- | --- |
| 个微发送人冲突 | 同一条报价的映射指向供应商、正文前缀指向本人。记录已标出冲突，画像仍计为供应商发言 | 消息正文保留，方向和发言人待核。画像计入群聊上下文。可在正式消息的 `provenance.mappedSenderId` 和 `contentSenderId` 核对两个来源。引用这条消息也会提示来源发送人冲突 |
| 个微引用的来源群 | 引用来自另一个群，本群同编号的文本被选为原话 | `sourceChatId` 保留声明的群，`sourceLinkStatus` 为 `source_chat_conflict`。有内嵌正文时仍可读，无内嵌正文时保留缺口。同群、同编号的对照样本正常定位 |
| 个微群系统通知 | 导出正文包含模板变量、账号和昵称，难以判读谁邀请了谁 | 同一条导出为“甲邀请乙、丙加入了群聊”。缺少成员名单时保留未填的模板位置，标记 `partial_system_template`。普通文本通知保留原文 |
| 企微群系统事件 | 只有二进制字段的样本显示提示语，状态仍为可读通知 | 类型保留为系统事件，缺正文标记 `unsupported_system_payload`，原始字段随正式消息保留。可读公告继续输出原文 |

旧材料中已经保存 `senderConflict=true` 的消息，用 v90 重新生成画像即可纠正该条的归属。旧材料里已写入的引用链接要从明文库重新解析。本轮重放了同一份 v89 正式导出，确认冲突报价进入群聊上下文。[修复前后逐条结果](validation/packages.json)

## 解析速度

Windows x64 本地盘，两个版本分别从解压后的群聊 EXE 启动，每组五轮交替运行，使用新复核目录，OCR 关闭。表中是完整 `prepare` 从进程启动到预览写完的中位数。引用组另加 1,600 个会话条目，每轮逐一核对 150 条引用的来源 ID 和正文。长文本组每条含 1861 至 1863 个字符，全部逐字对照。

| 群聊入口 | 输入 | v89 | v90 |
| --- | --- | ---: | ---: |
| 个微 | 300 条短文本 | 0.354 秒 | 0.350 秒 |
| 个微 | 150 条原文＋150 条仅带编号的引用 | 0.394 秒 | 0.392 秒 |
| 企微 | 300 条短文本 | 0.309 秒 | 0.291 秒 |
| 企微 | 150 条原文＋150 条仅带编号的引用 | 0.342 秒 | 0.336 秒 |
| 企微 | 300 条多行报价文本 | 0.444 秒 | 0.407 秒 |

在同版源码独立计时中，仅解码企微这 300 条多行报价的七轮中位数由 35.30 毫秒降至 8.63 毫秒。两端回查 150 条引用时复用已选会话，按 ID 选择会话的次数均从 152 次降至 2 次。引用组端到端中位数变化较小。上述结果适用于合成负载，真实客户库的成功率及大群耗时尚待测量。[各轮耗时](validation/packages.json) · [源码分段实测](validation/source-timings.json)

## 交付验证

2026-12-01 逐包从命令行执行会话列表、准备复核、正式导出和生成画像，覆盖两个群聊包和两个共用解析代码的私聊包。新增样本共 16 条，每条画像证据均按行号、消息 ID、原时间和正文回指正式导出。个微私聊的普通多行文本保留完整，未触发群聊的发送人冲突规则。此外重放已有基础样本，个微群聊 15 个、企微群聊 10 个场景的类型、解析状态和预设字段全部通过。媒体类核对的是消息元数据。

四个 ZIP 内的 49 个项目模块及启动脚本已与源码重新编译的结果比对。维护人员安装源码依赖后，可运行 `python validation/test_group_parsing.py` 复现跨群来源、发送人冲突和毫秒排序回归。[逐包源码核对](validation/frozen-modules.json) · [源码清单](source-manifest.json) · [文件摘要](SHA256SUMS.txt)
