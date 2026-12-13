# 验证附件

仅用于复核虚构数据实验。所有脚本均为一次性测试，不能接入真实数据。运行需要 Linux、libseccomp、可用的 /dev/shm 及 Python 3.12，不能开启 Python 优化模式，否则断言会被禁用。日志不包含密钥、原值或真实聊天。两份 txt 是专门编写的虚构测试用例，方括号内标明预期类型和片段。证件号码刻意使用无效日期，电话仅为合成格式样例，禁止实际拨打。

## 模型实验

在独立环境预装 numpy 2.3.5、onnxruntime 1.32.0、tokenizers 0.23.3。在工作目录预置 [OpenAI 官方仓库快照](https://huggingface.co/openai/privacy-filter/tree/7ffa9a043d54d1be65afb281eddf0ffbe629385b) 的以下三个文件，保留相对路径，实测 SHA-256 如下。

```text
0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3  tokenizer.json
8f7dee8b46d096f052b359375dfba5d983cc4d18c44a783bf548615c472f8dea  onnx/model_q4.onnx
f30998e28c71c5374cc7e8b7de8f0f83e981592c0c2d652d2ad4928454dbb496  onnx/model_q4.onnx_data
```

将 E 指向本附件的绝对路径，在上述工作目录分别执行。实测将新装的推理库放在临时 PYTHONPATH。限制每个推理进程的虚拟地址空间为 5 GiB，避免大张量占满共享环境。16K 直跑预期失败。每次调用独立退出。

```bash
export OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
(ulimit -v 5242880; python -u "$E/bench.py")
(ulimit -v 5242880; DATA=holdout.txt python -u "$E/bench.py")
for n in 512 2048 4096 16384; do
  (ulimit -v 5242880; python -u "$E/bench.py" "$n")
done
(ulimit -v 5242880; python -u "$E/bench.py" 16384 window)
```

samples.log、holdout.log 每行依次给出消息序号、预期片段、预测片段。偏移按 Python Unicode 码点计，左闭右开。人、电、证、邮、址、日、密、账、链、词依次代表姓名或称呼、电话、身份证、邮箱、地址、私人日期、秘密或验证码、账号、链接和自定义词。每个 bias 下前 32 行只测模型，后 32 行加入规则。full 为完整覆盖数，exact 为边界与类型严格匹配数，negative 为有误报的纯阴性消息数。speed.log 中 4096b 为排除并发干扰后的复测，独立数字 0 和 1 为退出码。16K 仅摘录错误末尾。

## 独立机制实验

另需 cryptography 50.0.0、mcp 1.29.0。在附件目录分别运行以下命令，输出见 checks.log。guard.py 只影响自身及其子进程。txn.py 使用临时内存文件系统和随机密钥，结束清理。protocol.py 只在本地启动临时 stdio 测试进程。三者没有接入生产流程。

```bash
python guard.py
python txn.py
python protocol.py
```
