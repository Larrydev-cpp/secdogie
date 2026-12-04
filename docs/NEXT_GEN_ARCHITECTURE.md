# SecDogie 下一代架构方案文档：生产级代码智力、多节点同步思考与 `secdogie.com` Cloudflare 边缘平台

## 一、总体架构与核心分工：`secdogie.com` 边缘平台 vs 本机发行版

| 层级 | 承载载体 | 核心职责 | 关键技术栈 |
| --- | --- | --- | --- |
| **边缘入口与控制面** | `secdogie.com`（Cloudflare Pages + Workers + Durable Objects） | 1. 全球多语言官网与油画花园注册/登录页（Google / GitHub OAuth）；<br>2. 节点注册、WebRTC 信令握手与 E2EE 加密对话历史索引；<br>3. 浏览器/边缘端轻量推理与坐标检索；<br>4. 统一 HTTPS 域名解决手机端 WebCrypto Ed25519 签名受限问题（并辅以纯 JS Ed25519 兜底）。 | Cloudflare Pages, Workers, Durable Objects, R2, WASM / WebGPU |
| **多自有节点协同思考层** | 用户自有设备集群（PC / Mac / 闲置主机 / 平板） | 1. 模式 A：并行 VTE 树分支推演（同步探索多条代码/推理路径与跑测试）；<br>2. 模式 B：容错流水线并行（按层切分 1.58-bit 稀疏网络）；<br>3. 仅主控 Hub 持有演化签名权，所有帧 E2EE 端到端加密。 | HybridTunnel（LAN → WebRTC P2P → E2EE 中继）, `seq_id` 幂等续传, `DistributedVTECoordinator`, `TernaryPipelineMesh` |
| **本机极速操作模块** | 独立按需下载模块 + 完整桌面发行版 | 1. `< 1.5 ms` 零像素、零 MCP 桌面感知与操控（C++ `native/atlas/`）；<br>2. 本地代码仓库确定性 AST `CodeGraph`、编译与单测验收；<br>3. 14 项 `action_gate` 强门控与手机 Gate 2 6 位签名审批。 | C++ UIA 批量缓存 / AXObserver / AT-SPI2, `ShadowSemanticTree`, 二进制 IPC (`SDAT`), `UIMacroCache` |

---

## 二、攻克最大短板：从“只会对话”到“懂代码构建的生产级智力”

1. **极高密度纯原理训练数据（`citadel/secdogie_citadel/cortex/corpus.py`）**：
   - 严格数据准入（`CorpusGate` 拒绝闲聊废话，只收 4 类高密度语料）：
     1. 第一性原理与系统架构（OS、网络协议、数据结构、编译原理、分布式因果律）；
     2. 纯数学与形式逻辑（离散数学、线性代数、概率因果推理、形式化验证）；
     3. 结构化代码构造四元组：`需求规约 → AST 依赖子图 → 实现代码 → 编译器/单元测试断言`；
     4. 高密度精炼语言（诗与格言，锤炼抽象压缩与类比迁移）。
   - 对话自然度、零指代省略与语气承接彻底解耦交由 `dialogue/secdogie_dialogue/microplanner.py` 独立承担。
2. **1.58-bit 三值稀疏神经元网络与 1,024–4,096 维坐标系（`citadel/secdogie_citadel/cortex/ternary_core.py`）**：
   - 权重严格三值化 `{-1, 0, +1}`（2-bit 紧凑打包，16× 显存/内存压缩），前向推演零浮点乘法（纯加减法 + 位掩码），原生适配 CPU 与浏览器/边缘端快跑；
   - 1,024–4,096 维 1-bit 二值坐标系（128–512 B/条，`HighDimCoordStore`）通过 `XOR + POPCNT` 毫秒级定位，精确符号与历史执行结果外置到 152 字节定长 `ConcreteTrace` 与本地确定性 AST `CodeGraph`。
3. **验证驱动的代码构建闭环（`citadel/secdogie_citadel/mind/code_builder.py`）**：
   - `GoalStack` 拆解任务 → `CodeGraph.query_ego_graph()` 毫秒切出局部调用子图 → `1.58-bit` 核心与宏技能生成补丁 → 本地 `py_compile` + `pytest` 验收，失败堆栈转化为确定性反馈驱动下一轮 VTE 分支修正，失败安全回滚。

---

## 三、多自有节点同步思考架构（`distributed_vte.py` & `ternary_core.py`）

- **模式 A：并行 VTE 树分支思考（首选）**：主控 Hub 将复杂推理/代码任务拆分为 $N$ 条独立分支并发派发至在线自有设备；率先通过全部安全约束与单测的分支立即上报收敛并取消其余冗余分支，单节点掉线自动重派零中断。
- **模式 B：容错流水线并行**：按层切分 1.58-bit 稀疏网络至不同自有设备，层间激活采用 8-bit 块量化 + Ed25519 DID 验签传输；节点掉线时自动热重排层区间不中断推理。

---

## 四、有限信息与错词联想引擎（`citadel/secdogie_citadel/mind/fuzzy_recall.py`）

- 三通道并行模糊召回（全程零正则、零第三方权重，满足 `test_no_text.py`）：
  1. **语音骨架通道**：英文 Double Metaphone 辅音骨架 + 中文无声调拼音骨架（`hugfield` / `higfield` / `hug` → `Higgsfield`）；
  2. **子词局部敏感哈希（Char 2/3-gram LSH）**：不依赖首字母精确匹配；
  3. **ACT-R 上下文扩散激活**：叠加 `WorkingMemory`（4–7 焦点实体）关联权重。
- 低置信度输入（错词 / OOV 缩写）自动产出 Top-3 候选经轻量零 Key 网页搜索验证，命中后写入 `LearnedAliasStore` 128 字节坐标，下次毫秒级直达。

---

## 五、`secdogie.com` 边缘平台与视觉/图标规范（`site/`）

- **Cloudflare 技术栈**：Cloudflare Pages 静态托管 + `site/worker.js`（Google / GitHub OAuth、多语言 `/zh` / `/en` / `/ja` 路由、校验下载清单）+ `UserEdgeHub` Durable Object（心跳拓扑、WebRTC 信令、E2EE 密文对话索引、流水线热重排）。可选外部 API Key 仅加密保存在用户本地设备，绝不明文落盘云端。
- **视觉与交互**：精细印象派「油画花园」背景、大圆角磨砂玻璃卡片、弹簧动效、标志性物理水滴凝聚/滴落/波纹刷新与思考加载动效。
- **全新「海洋珊瑚」纯矢量图标**：黄金圆角容器内一条对角抛物线主柄分出 5 条粗细渐变海洋珊瑚枝（`site/assets/coral-icon.svg` 与 `studio/packaging/icons/` 统一同步）。

---

## 六、分阶段交付状态

- **Stage 1**：杀软去误报 + 无 Key 搜索/错 Key 显式报错/手机纯 JS Ed25519 签名 + `secdogie.com` Cloudflare Pages/Workers/Durable Objects 平台 + 海洋珊瑚纯矢量图标（`site/` & `studio/packaging/icons/`）。
- **Stage 2**：三通道音形上下文模糊联想引擎（`fuzzy_recall.py` + `WDYM` 两层缩写学习）+ 多自有节点并行 VTE 树分支思考（`distributed_vte.py`）。
- **Stage 3**：高密度纯原理四元组训练语料库（`corpus.py`）+ 1.58-bit 三值稀疏核心 & 1,024–4,096 维坐标系 & 容错流水线并行（`ternary_core.py`）+ 验证驱动代码构建闭环（`code_builder.py`）。
