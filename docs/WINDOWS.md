# ChatVeil · Windows x64 虚构数据预览版

这是本地演示。不会打开微信、扫描聊天数据库或上传聊天。程序只处理随代码内置的14 条虚构消息，不接受用户提供的聊天内容。建议 Windows 11 x64，Windows 10 至少需要 1903 的 WebAuthn 接口。未在每个桌面版本上实测。

## 直接运行

1. 将 ZIP 全部解压到本地普通目录。保留 ChatVeil.exe 与旁边的 _internal 目录。使用普通 Windows 账户运行，无需管理员权限。测试包未签名，若系统拦截，请使用下方源码方式，不要关闭系统防护。
2. 双击 ChatVeil.exe。首次确认后从 Hugging Face 下载约 945 MB 的 OpenAI Privacy Filter 官方 Q4 模型，校验固定的 SHA-256。下载期间保留控制台窗口。模型保存在当前用户的 %LOCALAPPDATA%\ChatVeil-Models\privacy-filter。
3. 检查本地预览。若有原值漏出，点“拒绝整批”。确认保存后点“查看脱敏结果”。已完成的批次在下次打开时复用。
4. 无需注册凭据就能演示脱敏和拒绝请求。要测试原值释放，先通过“注册 Windows 验证”明确同意创建 chatveil.localhost 的本机测试凭据。它是本地 WebAuthn 标识，不需要网站。系统可根据设备配置要求 PIN、指纹或人脸。ChatVeil 不读取这些验证信息。
5. 点“模拟解密申请”。先看请求方和范围，再勾选具体字段。确认并通过系统验证后，只在本机显示一次所选虚构原值。未注册、不支持、取消、超时或验证失败均不释放。直接关闭窗口停止本次演示。

## 随时调整过滤类型

点窗口上方的“过滤设置”，勾选表示隐藏，取消勾选表示直接显示原文。初次使用默认开启全部 16 类。网址与链接共用一个开关，包含 http、https、www 和常见裸域名。除原有类型外，可分别控制财务、健康、身份、位置和商业秘密。新类型由中文规则辅助识别，不能保证覆盖所有口语和隐含信息。

可以逐项调整、全部开启、全部关闭，或恢复上次保存的选择。首次确认入库后可在设置窗口实时预览。保存前，取消或关闭窗口不会生效。关闭过滤时需再次确认。新设置影响现有和以后读取的虚构消息，跨重启保留。每次实际更改会取消本进程所有待批及未领取授权。已发送的内容无法撤回。

入库复核始终显示完整脱敏的存储版本。数据库继续保留完整脱敏文字和加密映射。只有读取时才依据开关从内置虚构样本拼回未过滤的片段，设置不会触发历史密文解密。若同一段被多类规则同时命中，只要其中一类开启，该段仍会隐藏。自定义词项控制内置示例词“雾蓝风筝”。设置入口仅在 Windows 本地桌面提供，MCP 无权修改。

本版本使用独立的 v3 虚构测试目录。旧 v2 目录和原有凭据不会被修改，模型缓存可复用。首次使用新版需要重新确认样本，若要测试授权可另行注册本机验证凭据。

## 限制

测试库固定在 %LOCALAPPDATA%\ChatVeil-Synthetic-v3。密钥以当前用户 DPAPI 保护。数据库和凭据文件使用当前 Windows 用户与 SYSTEM 的访问控制表。SQLite 仅保存脱敏文字、映射和审批审计等本机测试状态。密钥损坏或权限异常时拒绝打开。不会自动覆盖旧库。移除压缩包不会移除这些文件或本机验证凭据。

同账户运行的其他程序仍可能接触用户数据。这个预览版没有完成 Windows 跨账户隔离、模型网络隔离、交换文件与崩溃转储防护验收。桌面 UI 与审批服务在同一进程。不要用它处理真实数据或交给云端 Agent。Windows Hello 真人审批须在支持的 Windows 桌面上验证。

## 从源码运行

需要官方 CPython 3.12 x64 和 Tk。在仓库根目录用 PowerShell 运行以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[windows,model]"
.\.venv\Scripts\python.exe -X utf8 -m experiments.weights .\models\privacy-filter
.\.venv\Scripts\python.exe -I -X utf8 -m chatveil.windows --model .\models\privacy-filter
```

可选的 --mcp 模式在当前桌面进程中将 query、read、request、status 暴露给启动它的本机 stdio 测试客户端。不会开启网络监听。入库复核、凭据注册和最终批准都只在本机 GUI 进行。只允许可信的本地测试宿主，尚未实现云端身份映射。

自动测试运行 `python -X utf8 -m unittest discover -s tests -p test_windows.py -v`。把环境变量 CHATVEIL_WEIGHTS 设为模型目录可包含真实推理。自动测试不会注册 Windows 通行密钥或执行真人验证。

## 本次交付核验

[Windows Server 2022 x64 测试与构建](https://github.com/LingLuo0712/ChatVeil/actions/runs/49085146326) 对应程序提交 def4409。包含设置弹窗、16 类逐项开关、持久化、真实模型推理、DPAPI 重开和打包程序自检。未用真实身份做 PIN 或生物识别验收。

ChatVeil-Windows-x64-0.1.0a3.zip 的 SHA-256 为 `a9cb8275ca63a4556b87413d287ae9ed2a64a5052223b42c64305d1adccb0cf0`。
