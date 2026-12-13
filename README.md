# ChatVeil

用本地模型找出中文聊天中的敏感片段，由程序分配稳定代号、独立加密原值。设计目标是让云端 Agent 默认只读脱敏文字，原值须由用户在本机逐项或批量批准后才能释放。

**当前处于实验阶段，只用虚构数据。** 尚未接入微信、云端 Agent 或操作系统审批。模型会漏检，请勿上传真实聊天、数据库、密钥或含个人信息的日志，包括在 Issue 中。

## 进度

- [第一版设计规范](docs/V1.md)记录确认的范围与权限边界。
- [首轮可行性报告](docs/FEASIBILITY.md)包含 Privacy Filter 中文测试、增量事务、授权和本地 MCP 的独立验证。
- [复现实验](docs/evidence/README.md)包含虚构样本、测试方法和原始统计。

首轮复核集的 32 个字段中，Privacy Filter Q4 加规则完整覆盖 21 个，其中类型与边界完全匹配 11 个。完整覆盖只说明字符被遮住，不能证明匿名或授权范围正确。

## 本地检查

在 Linux x86-64、Python 3.12 环境安装 libseccomp，确保 /dev/shm 可用。以下命令仅运行隔离探针、虚构事务和本地 stdio 协议测试，不下载模型。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install cryptography==50.0.0 mcp==1.29.0
python docs/evidence/guard.py
python docs/evidence/txn.py
python docs/evidence/protocol.py
```

测试脚本依赖断言，请勿使用 Python 优化模式。模型权重和本地数据不随仓库发布。
