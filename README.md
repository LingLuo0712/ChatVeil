# ChatVeil

ChatVeil 用本地模型和规则识别中文聊天中的敏感片段，给每个片段分配代号，独立加密原值。当前目标是让本机 Agent 在本地完成任务，聊天和工具结果不出网。

**当前只用虚构数据，尚未接入微信。** 已有本地 MCP 接口和系统身份验证流程。Windows 真人审批、权限隔离和全流程不落盘仍待验收。模型会漏检，请勿上传真实聊天、数据库、密钥或含个人信息的日志，包括在 Issue 中。

## Agent 何时需要申请原值

1. **采集与入库**。目标是由受信任的本地程序把已获授权的新增文字从内存交给 ChatVeil。禁止先导出整份明文再删除。当前预览版在保存前请用户检查漏遮，确认入库不授予任何原值读取权。
2. **日常查询**。普通 Agent 通过本机 MCP 的 `query` 和 `read` 读取过滤后的结果。用代号就能完成的任务，无需申请解密，也无需重新读取微信。
3. **按需恢复**。确实需要某个被遮住的值时，Agent 向 ChatVeil 提交 `request`。用户在本机勾选具体字段并通过系统验证后，原连接才可用 `status` 加 `collect=true` 领取一次。拒绝或超时不返回原值。没有整条原消息读取工具。

详见[本地工作流与审批示例](docs/LOCAL_WORKFLOW.md)。Windows 双击启动的是模拟演示，接入本地客户端需使用 [MCP 模式](docs/WINDOWS.md#从源码运行)。支持 MCP 的客户端仍需配置连接，宿主也必须符合离线要求。

## 0.1.0a3 · Windows x64 虚构数据预览版

[Windows 运行说明](docs/WINDOWS.md) · [Windows 自动测试和构建](https://github.com/LingLuo0712/ChatVeil/actions/workflows/windows.yml)

解压完整程序包，双击 ChatVeil.exe。首次运行需确认下载约 945 MB 的官方模型。可查看 14 条内置虚构消息的脱敏效果、尝试拒绝申请，或选择注册 Windows 本机验证凭据来测试单次授权。程序不读取微信，不接受真实聊天。当前用户的 DPAPI 和访问控制表无法隔离同账户程序，桌面真人验证和独立账户边界仍需验收。

在“过滤设置”里可实时预览并保存 16 类开关，包括网址、财务、健康、身份、位置和商业秘密。默认全开。关闭某类后，读取方无需单独审批就能看到对应的虚构原文。重新开启对下一次读取生效，无法撤回此前已读的内容。这里描述的是本仓库的 Windows 预览程序。下面的 Linux 0.1.0a1 独立后端采用全量过滤。使用其他桌面程序时，请核对该程序的版本和界面。

## 0.1.0a1 · Linux 本地后端

[安装、演示和边界说明](docs/BACKEND.md) · [本轮测试报告](docs/QUALITY.md) · [第一版规范](docs/V1.md)

现在可以运行从内存文字批次、离线模型识别、入库前本地复核到 AES-256-GCM 映射、增量事务和 MCP 一次性领取的虚构演示。微信采集解密、真实系统身份验证和云端投递仍未完成实机验收。不要处理真实记录。

在 Linux x86-64、Python 3.12、libseccomp 和 /dev/shm 环境下，从仓库根目录运行。模型文件约 945 MB，下载完成后由本机推理。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install '.[model]'
python -m unittest discover -s tests -v
python -m experiments.weights ./models/privacy-filter
python -m experiments.demo ./models/privacy-filter
python -m experiments.quality ./models/privacy-filter
```

0.1.0a1 冻结后新增测试中，39 个隐私字段里有 36 个完整遮住。修复发现的 3 处漏检后，全部 264 条已知消息的 243 个标注字段都能遮住，其中 225 个类型与边界完全准确。仍需人工复核，尤其注意称呼、联系方式和上下文隐含身份。

## 历史实验

- [Qwen3.5 与 Privacy Filter 对照实验](docs/COMPARISON.md)对比同一批虚构中文消息的字段覆盖、误报和长输入资源占用。
- [第一版设计规范](docs/V1.md)记录确认的范围与权限边界。
- [首轮可行性报告](docs/FEASIBILITY.md)包含 Privacy Filter 中文测试、增量事务、授权和本地 MCP 的独立验证。
- [复现实验](docs/evidence/README.md)包含虚构样本、测试方法和原始统计。
