# 四类聊天离线解析助手 v89 交接

群聊复核最直接的两处变化是引用来源和消息顺序。个微引用声明的类型与本群原消息冲突时会标出冲突，企微同一秒内的消息按原始毫秒顺序展示。需要用修正后的时间线或引用证据生成供应商画像时，从明文副本重新解析、复核并正式导出，再生成画像。

[个微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v89/WeChat-Group-Offline-v89-Windows-x64.zip) · [企微群聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v89/WeCom-Group-Offline-v89-Windows-x64.zip) · [个微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v89/WeChat-Direct-Offline-v89-Windows-x64.zip) · [企微私聊 ZIP](https://github.com/JJ704sd/WXData-Analysis-Beta/releases/download/chat-assistants-v89/WeCom-Direct-Offline-v89-Windows-x64.zip)

完整解压对应包，运行 `Start.cmd`。支持的输入布局、附件选项、群聊发言人选择和命令行示例见[运行与构建说明](source/README.md)。历史导出仍记录当时解析的结果。[v88 交接](../offline-chat-v88/README.md)

## 修复及复核位置

| 影响 | v88 表现 | v89 验证结果 |
| --- | --- | --- |
| 引用证据归属 | 个微仅凭来源编号、发送人可能将声明为图片的引用关联到文本 | 类型冲突返回 `source_type_conflict`，不写来源消息 ID。跨分库、跨日期的唯一原文仍可找回；同群两个分库存在相同编号时保留歧义。带子类型的文件卡片和错误的链接卡片引用分别验证。 |
| 消息时序 | 企微丢失毫秒，同一秒内可能按本地编号倒序 | 正式导出和画像证据均核对原时间。另用秒与毫秒混存、跨两张消息表的样本检查排序及日期过滤。JSON 的 `timestamp` 延用整数秒，`time` 保留来源的非零毫秒。 |
| 转发完整性 | 个微含未知子项的转发仍报完整，企微外层也可报完整 | 两端的转发记录和外层均标出部分解析，已读子项保留正文和作者。另覆盖嵌套转发。 |
| 类型和字段 | 企微大写协议链接卡片归入系统消息。个微部分位置或引用只识别出类型 | 企微保留原样的 `HTTPS://` 地址。个微可读取 `locationdetail` 的坐标、地点名和标签；位置字段全空和缺少引用结构分别给出解析状态，保留已有标题。 |

逐条复核可以看正式导出的 `messages.jsonl` 中的 `parseStatus`、`quote`、`record` 和原始字段。画像的 `evidence.jsonl` 保留对应正式导出行号、发送人和原时间。个微已经内嵌且可读的引用沿用内嵌正文，可能没有可跳转的本地来源。

## 群聊解析速度

两版 Windows x64 群聊 ZIP 在同一台机器独立解压。每组 300 条消息，逐轮轮换负载和版本顺序，新进程、新复核目录，OCR 关闭。表中为五轮 `prepare` 中位数，单位为秒，包含快照、解析、回查及预览写盘。正式导出和画像另行核对，耗时未计入此表。

| 合成负载 | 个微 v88 → v89 | 企微 v88 → v89 |
| --- | ---: | ---: |
| 300 条纯文本 | 0.394 → 0.361 | 0.337 → 0.326 |
| 150 条原文、150 条内嵌原文的引用 | 0.409 → 0.414 | 0.423 → 0.368 |
| 150 条原文、150 条仅带编号的引用 | 0.551 → 0.396 | 0.409 → 0.378 |

个微将仅带来源编号的引用合并查询。150 条引用在此单分库样本分 5 批查找，每条均核对原消息 ID 和正文。企微在同次解析中复用来源查询连接，并在内嵌原文已通过来源匹配时复用正文，150 条已内嵌的引用减少了 150 次重复正文解码。个微内嵌引用这组的五轮中位数略有增加。[逐轮耗时与四包验收](validation/packages.json) · [来源边界与分段计数](validation/source-cases.json)

## 验收范围

2026-12-01 使用合成明文库逐包执行读取会话、准备复核、正式导出和生成画像。个微群聊核对 15 个基础场景，企微群聊核对 10 个，包括消息正文、结构化 @、富媒体标识、引用和转发作者。两组分别导出 21 和 16 条，含专门构造的不完整消息；个微和企微私聊分别用 1 和 2 条消息回归。四包逐条将画像证据回指到正式导出行，并核对发送人和原时间。媒体场景核对消息中的标识、时长等字段。真实客户库上的类型占比、大群耗时和成功率仍待实测。

四个 ZIP 均已独立校验，包内 49 个项目模块及启动脚本与交付源码的编译结果一致。[冻结模块核对](validation/frozen-modules.json) · [源码清单](source-manifest.json) · [文件摘要](SHA256SUMS.txt)。维护人员可在已安装源码依赖的环境运行 `python validation/test_group_parsing.py` 复测引用来源和跨表毫秒排序。
