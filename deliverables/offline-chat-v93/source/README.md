# 四类聊天离线解析助手 v93

本版在 Windows x64 上读取使用者提供的个微或企微明文 SQLite 副本。个微支持带有 `contact`、`session` 和 `message` 等目录的单账号副本，企微支持包含 `message.db`、`session.db` 和 `user.db` 的单账号副本。原件可另放在附件目录。已经解密的普通附件、消息指向的本地缓存，以及 SQLite 中已提交的 WAL 内容可随导出处理。加密数据库需要先准备相应的明文副本。

群聊时间线保留企微消息提供的毫秒。个微批量核对仅带编号的引用时，会检查发送人和消息类型。遇到类型冲突、部分可读的转发或缺失字段，复核时可查看消息的解析状态和原始字段。

群聊消息出现发送人映射和正文前缀冲突时，消息保留在上下文中，两个来源可在 JSONL 的 provenance 中核对。引用明示来自其他群时可阅读其内嵌正文。个微系统通知按模板中的成员顺序呈现。

## 运行程序包

个微转账卡片在预览、业务阅读和画像证据中保留原卡标示的金额和备注。缺金额的卡片会提示核对原卡；支付状态以原业务记录为准。企微引用的作者账号或发送时间缺失时，可展开查看能独立读出的引用正文。消息末尾截断时，已完整存储的文字块后会显示缺段提示。点击“只看待复核”可集中核对这些记录。

解析完成后，窗口会给出有内容缺口的消息数。点“只看待复核”可筛出这些消息，点“查看上下文”会回到该消息在完整聊天中的位置。转发里有多条待核内容时，窗口分别显示涉及的消息数和缺口处数。

个微转发中的地点支持读取地址、地点名及经纬度。个微引用有内嵌正文时，会在本会话中用服务器编号、已声明的发言人和类型、正文摘要核对本地原文。报价金额有差异时保留内嵌版本并标记待核。企微卡片保留可读取的标题和说明，空卡片或缺失的文本块会进入复核清单。

完整解压与客户端、会话类型对应的 ZIP，双击 `Start.cmd`。选择数据库副本、保存位置，可填写本人 ID、日期范围和附件目录。点击“读取会话”，可输入名称或 ID 筛选，再选择会话并点击“解析”。解析时可查看已处理条数与附件阶段。“预览”打开本地聊天记录；同目录内的 `业务阅读.txt` 和 `messages.md` 可核对附件正文。逐项复核后点击“正式导出”。

生成供应商画像时，请填写供应商名称。群聊会列出所选时段内实际发言的账号、名称和条数，可按 ID 选择一人或多人；选择“仅整理上下文”会保留消息，供应商归属数为零。私聊按已确认的会话对方归属。遇到本人身份缺失时，按报告提示填入本人 ID 后重新解析和导出。画像中每条证据可跳到正式导出的原消息。把画像和正式导出放在同一磁盘并一起移动，保留两者的相对位置即可继续使用链接。《解析结果.md》可随整个复核或正式导出目录移动。

在画像的“供应商直接发送的文件”下可下载《供应商表格摘录.csv》。只要所选时段的供应商文件包含已提取的 XLSX 或 XLS 片段，报告就会显示下载入口。每段保留工作表位置、提取状态和证据 ID。同一份表格发送两次可分别追溯。用 Excel 导入时可将长数字 ID 列指定为文本。

默认提取附件已有的文字。需要识别图片上的文字时，在解析前勾选“文档 OCR”或“聊天图片 OCR”。命令行在 `prepare` 后分别添加 `--document-ocr` 或 `--ocr-images`。识别效果取决于原图和 Windows 已安装的 OCR 语言，具体提取状态可在附件记录中查看。

勾选完整复核清单后，“正式导出”才可用。完成后可用“打开导出目录”直接查看文件。改选会话、日期、附件目录或 OCR 后，需要重新解析和核对。群内同一张表的重复本地编号用 SQLite 来源行区分，原 localId 仍可核对。

## 命令行

以下示例在程序包目录使用 PowerShell。把示例中的路径、本人 ID 和会话 ID 换成当前材料的实际值。复核目录、正式导出目录及报告目录须分别使用尚未创建的新路径。

```powershell
.\Start.cmd list --source D:\Samples\db --self-id SELF_ID
.\Start.cmd prepare --source D:\Samples\db --self-id SELF_ID --attachments D:\Samples\files --chat CHAT_ID --review D:\Output\review-01
.\Start.cmd publish --review D:\Output\review-01 --output D:\Output\export-01 --confirm accountGroup rangeCount content gaps
.\Start.cmd speakers --export D:\Output\export-01
.\Start.cmd profile --export D:\Output\export-01 --output D:\Output\supplier-01 --supplier 合成供应商 --speaker MEMBER_ID
```

`publish` 中的四个选项表示使用者已核对账号与会话、日期与条数、消息正文与发送人、材料缺口。`speakers` 仅在群聊包提供，支持与画像相同的日期区间。`--speaker` 可重复指定多个群成员。私聊画像可省略 `--speaker`。可用 `--start`、`--end` 控制解析或画像日期。命令成功输出 UTF-8 JSON，失败返回非零退出码。

## 从独立源码构建

在 Windows x64 的 Python 3.14（含 Tcl/Tk）环境安装 `requirements-build.txt` 后，从此源码目录运行以下命令。构建器会校验项目模块清单及冻结包内模块，输出四个 ZIP 及各包摘要。

```powershell
python build_plain_packages.py --output .\build-v93
```

已有本地构建依赖目录时，可通过 `--deps` 指定。源码入口可用 `python web_mvp/offline_plain_app.py --package WeChat-Group-Offline` 启动。其余三个入口为 `WeChat-Direct-Offline`、`WeCom-Group-Offline` 和 `WeCom-Direct-Offline`，其后的命令行参数与对应程序包一致。
