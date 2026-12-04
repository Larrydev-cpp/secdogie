# SecDogie 终极演进总计划（Master Engineering Plan）

> 百万稀疏神经元（PEER） · 16,384 维 Kanerva 稀疏超维坐标 · SDT158 v2 极限压缩 · PowerInfer NVMe 热冷流式推理 · Absolute Zero 自博弈训练 · `secdogie.com` Cloudflare 边缘平台

---

## 一、不可逾越的六条工程红线（全阶段持续门禁）

1. **零第三方预训练权重**：严禁加载外部开源大模型权重（BERT / bge / Llama / GGUF 等）；底座权重必须由自有高密度语料与可验证自博弈管线从零训练并导出为 `SDT158 v2` 格式。
2. **决策路径零正则、零敏感词表**：`citadel/` 核心决策路径严禁引入 `re` / `regex` / `fnmatch` 或硬编码关键词黑名单，持续通过 `citadel/tests/test_no_text.py`。
3. **绝对零像素、零截屏**：全仓严禁引入 DIB、`BitBlt`、`GetDIBits`、`DXGI`、`GraphicsCapture`、`ScreenCaptureKit` 或任何截屏/视觉像素采集，持续通过 `studio/tests/test_purity.py` 与零像素静态扫描。
4. **零中心云端明文存储**：`secdogie.com`（Cloudflare Workers + Durable Objects）严禁落盘任何明文对话或用户外部 API Key，任何携带 `plaintext` / `api_key` / `messages` 的请求必须 Fail-Closed 返回 HTTP 400。
5. **零内核驱动、零内存写入、杀软零误报**：禁止内核 HID 驱动、DLL 注入与 `PROCESS_VM_WRITE`；主发行版彻底清除 `token_wall.cpp` 中的明文敏感进程名，并将 `ReadProcessMemory` 剥离为独立可选插件（`atlas_inspect`）。
6. **代际兼容不破坏**：冻结 `cortex/senses.py` 与 `cortex/born/` 摘要，确保 Gen 1 基线与 Gen 2+ 双半球（`right >= 261/265`, `wrong_go == 0`）回归全绿。

---

## 二、核心模型架构升级（Phase C 实现位置：`citadel/secdogie_citadel/cortex/ternary_core.py`）

1. **16,384 维 Kanerva 稀疏超维坐标系（`SparseKanervaCoordStore`）**：
   - 维度 $D = 16,384$、激活稀疏度 $\approx 0.78\%–1\%$（每条坐标仅激活 128 个有序 `uint16` 位索引）；
   - 采用 **Delta-Varint（差分无符号 LEB128）** 编码，单条 16K 维坐标仅占 **~150–256 字节**（比稠密 2 KB 节省 8–10×）；
   - 基于倒排位索引 + 有序整数交集，在千条以上库中检索耗时 **< 1 ms**；精确实体细节仍由 152 字节定长 `ConcreteTrace` 100% 无损外置。
2. **PEER 百万微专家稀疏神经元池（`PeerTernaryLayer`）**：
   - 借鉴 DeepMind PEER（arXiv:2407.04153），通过两段式 **Product Key**（$C \times C = N$，支持 $C = 1024 \Rightarrow N = 1,048,576$ 级微专家寻址空间）在 $O(\sqrt{N})$ 时间内选出 Top-$k$ 活跃三值微神经元；
   - 每个微专家仅由 `{-1, 0, +1}` 权重组成，前向全程零浮点乘法，在线更新只触碰 Top-$k$ 活跃专家，大幅缓解灾难性遗忘。
3. **SDT158 v2 两级无损极限压缩（`MAGIC_SDT158_V2`）**：
   - **第一级 5-in-1 Base-3 打包**：利用 $3^5 = 243 \le 256$ 将每 5 个三值权重压入 1 个 `uint8` 字节（精确 **1.60 bit/权**）；
   - **第二级块级并行规范哈夫曼熵编码（Canonical Huffman + Block Offset Table）**：针对稀疏三值网络中 `0` 权重占比高的分布按块压缩至 **~0.85–1.35 bit/权**（相对 FP16 压缩比 **≥ 12×**，100 GB FP16 → ~6–8 GB），并支持按块 O(1) 随机解压。
4. **PowerInfer 热冷分层 + NVMe `mmap` 按簇流式加载（`PowerInferExpertStore`）**：
   - 高频热微专家（Top 5%–10%）常驻 RAM；
   - 90%+ 冷微专家按共激活簇以 `SDT158 v2` 打包写入索引化二进制 Slab（`SDNVME01`），由 OS `mmap` + LRU 缓存按簇毫秒级流式加载（`< 15 ms`）。

---

## 三、离线高密度数据管线、1.58-Bit STE 训练与 AZR 自博弈（Phase D & E：`training/`）

1. **四大高密度公开数据流 ETL（`training/etl_corpus.py`）**：
   - 接入 `nvidia/OpenCodeReasoning-2`、`bigcode/the-stack-v2`（联合 `CodeGraph` 抽取跨文件 AST 子图四元组）、`project-numina/NuminaMath-LEAN`、`nvidia/OpenMathReasoning`、`TextbookReasoning` / `OpenStax` 与精炼古典诗词/格言；
   - 全量强制通过 `CorpusGate`，零闲聊语料混入核心权重。
2. **离线 1.58-Bit STE 量化感知训练（`training/train_peer_sdt158.py`） & 导出（`training/export_sdt158_v2.py`）**：
   - 支持 FP32 影子权重 + Straight-Through Estimator（STE）三值 absmean 前向量化（有 PyTorch GPU 自动加速，无 GPU 时纯 NumPy 确定性可复现运行）；
   - 训练后自动产出 `SDT158 v2` 压缩权重包、PowerInfer 热冷 NVMe Slab 与 `SHA-256` 校验清单，并联动 `VerificationCodeBuilder` 跑通离线代码修复 pass@1 基准。
3. **Absolute Zero 可验证自博弈（`training/azr_self_play.py`）**：
   - Proposer 盯紧能力边缘（中等难度区间）生成新的代码/数学可执行测试任务，Solver 驱动 `VerificationCodeBuilder` 经真实 `ast.parse` + `py_compile` + `pytest` 校验获取二值可验证奖励；
   - 空闲期由 `DistributedVTECoordinator` 调度用户多台自有设备并发跑 AZR 自博弈，仅将实测通过轨迹沉淀为 152 字节 `ConcreteTrace` 宏技能并受单 Hub Ed25519 演化锁与防退化考题门禁保护。

---

## 四、分阶段执行与状态追踪（Phase A → Phase F）

| 阶段 | 核心内容 | 状态 |
| --- | --- | --- |
| **Phase A** | 杀软去误报 + 无 Key/错 Key/手机纯 JS Ed25519（PR #86/#87）+ 验收合入 PR #88 & 打 V1.2.0 Tag | PR #86/#87 已合入；PR #88 25/25 CI 全绿待合入 |
| **Phase B** | `secdogie.com` Cloudflare 正式绑定域名、`wrangler secret` 与 `wrangler deploy` 上线 | 工程与部署脚本就绪（见 `site/DEPLOY.md`） |
| **Phase C** | 16K Kanerva 稀疏坐标 + SDT158 v2（5-in-1 + 块级熵编码）+ PEER 百万微专家层 + PowerInfer NVMe `mmap` 流式加载 | 本分支全量实现并单测覆盖 |
| **Phase D** | `training/` 离线高密度 ETL + 1.58-Bit STE QAT 训练器 + SDT158 v2 导出与代码基准 | 本分支全量实现并单测覆盖 |
| **Phase E** | `training/azr_self_play.py` AZR 自博弈闭环 + 多自有节点空闲期并发调度器 + 防退化门禁 | 本分支全量实现并单测覆盖 |
| **Phase F** | 三端真机桌面线束延迟与手机断线续传压测、首页演示与公开发布 | 待真机与域名上线后收口 |
