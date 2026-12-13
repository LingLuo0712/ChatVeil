# 本地后端 0.1.0a1 · Linux 测试交付

本版本用于虚构数据验收。仅处理已获授权、已在本机内存解密的文字批次。未实现微信采集或客户端解密，未连接真实微信、远端服务或云端账号。无定时任务。此前规范和验证报告保留原稿，本页记录目前的实现差异。

## 最短验收路径

Linux x86-64，CPython 3.12，系统需有 libseccomp.so.2、可写的 /dev/shm，GUI 另需 Tk。以下命令在本仓库根目录执行。第一次安装依赖和下载权重需要联网，模型工作进程离线运行。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install '.[model]'
python -m unittest discover -s tests -v
python -m experiments.weights ./models/privacy-filter
python -m experiments.demo ./models/privacy-filter
python -m experiments.quality ./models/privacy-filter
```

权重工具校验固定版本三个文件的 SHA-256，约 945 MB。已有文件会重新校验。不要用 Python 优化模式运行测试。无图形环境时一项 Tk 测试会跳过，在专用测试显示器下设 CHATVEIL_TEST_GUI=1 可执行。demo 在临时内存文件系统中运行，真实调用模型、SQLite、Unix 套接字和 MCP stdio 子进程。它自动确认虚构预览、模拟身份验证，结束即销毁临时库。没有将此模拟开关接入服务。

## 本地数据流

1. 可信数据源在每批解密后调用 `chatveil.source.submit(socket_path, messages)`。Message 需要会话、稳定来源消息 ID、Unix 秒和正文，可选 identities 是原文码点区间到已确认身份引用的映射。按输入顺序提交。不接受附件、表格或文件路径。外部游标仅在成功回复后推进。丢失回复时重放原批次。相同来源 ID 配不同正文或时间会被拒绝，尚不支持编辑和撤回。
2. 整批最多 256 条、65,536 个 Unicode 码点，单条最多 16,384 码点、200 个字段。每条独立分词，512 token 窗、128 重叠，按原文偏移合并。与原先单次 16K token 设想不同。无上下文跨消息推理。每批启动独立模型进程，输入走匿名管道，模型校验或推理失败即拒绝，退出后再进行本地复核。规则锚点外的模型命中保留，越过边界的多余部分单独标成「敏感」，避免把周围文字一并授权给电话号码等具体字段。
3. **新增入库前本地复核。** 当前漏检不能满足无人值守外发要求。预览可能仍有漏遮内容，仅给 UI 账户显示。确认后才在一个事务中保存脱敏消息、出现位置、加密映射和去重标识。拒绝、超时 180 秒、崩溃或失败均不提交本批。复核独立于原值释放授权。未提供自动绕过复核的服务选项。
4. 私有库用 32 字节随机主密钥和每库随机标识经 HKDF 分离 AES-256-GCM 与 HMAC 密钥。96 位随机 nonce 和唯一约束防止库内重复使用。认证数据绑定库、编号、类型及索引。来源会话和去重标识仅存带密钥摘要。已确认身份和原始字节一致时复用姓名代号。未知身份按消息和位置独立编号。显示相似但字节不同的号码分开保存。丢失密钥或库后需使用新目录、新凭据和新库标识重建。没有备份功能。
5. 请求在内存中保存快照，120 秒内有效。弹窗默认空选，支持逐项、全选本次、取消和拒绝。非空选择必须由服务调用系统 polkit 验证。服务校验快照和对端后，原子消耗一次性授权，按编号逐行查询密文并核验 GCM。任何一项失败均不返回原值。重启或连接失效后旧授权不可领取。暂停拒绝新操作，撤销尚未领取的授权。彻底停止应停止服务进程。
6. audit 表仅记时间、主体、接收方、会话、请求、状态及范围，不存理由或原值。released 表示已批准内容在本地解密、记账并交给响应路径，不能证明远端收到，传输失败也不会再次释放。原值一旦发给接收方就无法保证撤回，同号记录可能被关联推断。

## MCP 边界

本地宿主以专用 gateway 账户启动 `python -I -B -m chatveil.gateway /run/chatveil/broker.sock`，只使用 stdio。单个网关账户对应一个固定申请者和接收方。数据库不授予网关访问权。没有用于批准、执行命令、读文件、改库或读取密钥的工具。

| 工具 | 参数和返回 |
|---|---|
| query | 返回库标识 library、会话伪标识 chat 和消息数 |
| read | library、chat、after、count，按 seq 顺序读至多 100 条。返回脱敏文字、时间及字段位置引用 |
| request | library、chat、reason。可组合 start/end 时间区间 [start,end)、after/until 消息序号区间 (after,until]、kinds、numbers、occurrences。最多 200 处，超出须缩小范围。编号列表如有不存在的项则拒绝 |
| status | request_id 默认只查状态。仅原连接显式提交 collect=true 且本机已批准时释放一次；以后只返回状态 |

显示代号不用于解析授权，以结构化 occurrence 为准。聊天和申请理由均是不可信文本。工具调用方不能自选身份或接收方。不同的远端主体不能共用同一 gateway 账户。对端时序、数量和代号仍可构成关联信息。无公网监听或自建远程服务器。云端身份绑定、云端宿主日志、工具结果保留策略尚需结合具体客户端验证。

## 系统隔离验收模板

以下为目标机测试设计，未在用户机器部署，不可直接授权真实数据。

- 需要 Linux systemd、systemd-creds、polkit、pkcheck、图形身份验证代理。四个不同的本地 UID 对应 broker、source、gateway、ui，均不使用 root。只有 broker 拥有私有库。IPC 目录由 broker 拥有，群组 chatveil-ipc 只能遍历和连接。禁止 gateway 账户控制桌面、获得管理员权限、读取其他用户家目录或访问原始数据。使用隔离的桌面会话，不能共享不受信任的 X11 客户端。
- 管理员审核 [部署模板](../deploy/) 后，在只读程序目录 /opt/chatveil/venv 安装 wheel 和 model 依赖，权重放在 /opt/chatveil/model。将 policy.example.json 按实际 UID 和非敏感标识填写为 /etc/chatveil/policy.json，仅管理员可改。模板中的数字不能照抄。org.chatveil.release.policy 需由管理员审核后安装到 polkit actions 目录，不应有绕过每次认证的缓存或放行规则。
- 通过已审核、已安装包的 Python 解释器运行 `python -I deploy/issue_key.py /etc/chatveil/master.cred`，调用 systemd-creds 的宿主密钥保护，目标已存在则拒绝覆盖。可选自定义词通过加密的 keywords 凭据载入，每行一个。宿主管理员仍是信任边界。私有密钥不得写入仓库、命令行或日志。
- 初次创建在与 chatveil.service 相同的服务上下文中一次性给 ExecStart 添加 --init，完成后移除该参数，再正常启动。已存在的库不会被重建。UI 用户运行 `python -I -B -m chatveil.popup /run/chatveil/broker.sock`。源进程和网关也应由宿主限制网络、交换、转储与文件权限。连接超时后重新启动本地适配器，不能重试旧授权。
- 模型子进程与 broker 目前同 UID，首次读取批次前第二层 seccomp 禁止新开文件和执行程序。权重来自固定摘要。此措施不等同独立账户隔离。需在目标机检查已有文件描述符、同 UID 访问、缓存、休眠、交换、故障转储、UI 劫持、网络和进程内存残留。不能承诺 Python 堆被逐字节清零。对接真实数据前，还必须验证 polkit 在真实桌面上逐次挑战、密钥重启恢复、断电及磁盘满回滚、并发暂停、云端投递和日志脱敏。
