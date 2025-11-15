# CLAUDE.md（无歧义优化版）

以下内容为 Claude 编写 **LSTM + 时间特征 + 时间段残差基线** 的 AI 异常检测系统所需的清晰、无歧义的技术规范。Claude 可完全根据本文件生成可运行代码（训练、推理、残差统计、告警、Prometheus 指标暴露）。

---

# 🎯 目标
构建一个用于 **MySQL CPU 指标** 的 AI 异常检测引擎，具备：

- 最近 **60 分钟** 时序窗口
- 使用 **时间特征（hour_of_day / day_of_week 的周期 sin/cos 编码）**
- LSTM 预测 "当前时刻的正常 CPU"
- 计算残差 residual = actual - pred
- 按 **(hour, dow)** 的时间桶统计历史残差分布 **μ, σ**
- 在线异常评分：`score = |residual - μ_bucket| / σ_bucket`
- **每天 / 每周固定时间的高峰不报**，但高峰内出现异常偏离时可正确告警
- 暴露 Prometheus 指标，用于 Grafana 展示 & Alertmanager 告警

---

# 🧩 一、数据来源（无歧义版本）

### 数据源
从 Prometheus 获取：
```
cdb_cpu_use_rate{instanceid="xxx"}
```

### 时间分辨率
**step=60s（每分钟一条数据）**

### 数据格式（DataFrame / CSV）
必须包含列：
```
timestamp (datetime)
instanceid (string)
cpu (float)
```

---

# 🧩 二、特征工程（无歧义版本）

对每一分钟 t 构造特征向量 x_t：

## 1. 原始特征
```
cpu_t
```

## 2. 时间特征（必须是周期编码）
```
hour = timestamp.hour                # 0-23
dow = timestamp.weekday()            # Monday=0

hour_sin = sin(2π * hour / 24)
hour_cos = cos(2π * hour / 24)
dow_sin  = sin(2π * dow / 7)
dow_cos  = cos(2π * dow / 7)
```

## 3. 单点输入格式
```
[ cpu_t, hour_sin, hour_cos, dow_sin, dow_cos ]  # 长度为 5
```

## 4. 滑动窗口（序列长度固定为 60）
```
X_t = [ x_{t-59}, ..., x_t ]        # 形状 (60, 5)
y_t = cpu_{t+1}                     # 下一分钟 CPU
```

窗口必须覆盖每 1 分钟的数据，跨实例的窗口允许混合训练。

---

# 🧩 三、训练数据清洗（无歧义版本）

必须遵循：

### ✔ 剔除故障时段
由用户提供的“业务事故时间段”，例如：
- 主机故障
- 死锁 / SQL 写炸
- CPU > 90% 且持续 ≥ 15 分钟的时段

这些必须从 "正常模型训练集" 中移除。

### ✔ 自然业务波动保留
只要不是明确事故，均视为“健康模式”，必须保留，因为它们代表“真实业务形态”。

### ✔ 健康历史数据范围
用于统计残差 μ/σ 时：
- 推荐使用 **最近 14 天** 的健康数据
- 若不足 14 天，则使用全部可用健康数据

---

# 🧩 四、LSTM 模型训练规范

### PyTorch 模型结构
- 输入维度：5（cpu + 4 个时间特征）
- LSTM：2 层
- hidden_size：64
- batch_first=True
- 输出：Linear(64 → 1)

### 优化器与损失函数
- optimizer：Adam(lr=1e-3)
- loss：MSELoss

### 数据处理要求
- 不同实例的数据可混合训练
- DataLoader 必须 shuffle=True
- 训练 15–30 epochs

### 输出模型
```
lstm_cpu_model.pt
```

---

# 🧩 五、残差统计（无歧义版本）

### 运行方式
对“健康历史数据”跑一遍模型预测：
```
pred_cpu(t) = LSTM(X_t)
residual(t) = actual_cpu(t) - pred_cpu(t)
```

### 时间桶定义（重要）
#### 每条数据根据：
```
hour = timestamp.hour          # 0–23

# dow 是星期几，但用于桶时按 hour+dow 精确匹配
# 10:00~10:59 全部属于 bucket (10, dow)
```

### 桶划分规则
1. 主桶： (hour, dow)
2. 若此桶样本 < 50：退化为 hour 桶（忽略 dow）
3. 若 hour 桶仍不足：使用全局 μ_global, σ_global
4. σ < 1e-4 时强制设定为 0.05（避免除 0）

### 输出格式（必须保存）
```
{
  "10,1": {"mu": 0.03, "sigma": 0.02},
  "23,2": {"mu": -0.01, "sigma": 0.04},
  ...
}
```

---

# 🧩 六、在线推理逻辑（无歧义版本）

### 输入
- 拉取实例最近 60 分钟 CPU（必须连续且按时间排序）
- 构造 60×5 的输入序列

### 推理
```
pred_cpu = model(X_seq)
residual = actual_cpu - pred_cpu
```

### 查桶统计
```
key = (hour, dow)
if key 不存在：按退化规则查 hour → global
```

### 异常评分（必须使用绝对值）
```
score = |residual - μ_bucket| / σ_bucket
```

---

# 🧩 七、告警规则（无歧义版本）

必须满足两个条件：

## (1) score 判定
```
score > score_threshold    # 默认 3（3σ 原则）
```
score_threshold 必须可配置。

## (2) CPU 硬阈值
```
actual_cpu > cpu_alert_threshold    # 默认 0.7
```
cpu_alert_threshold 也必须可配置。

## 最终告警：
```
alert = (score > 3) AND (actual_cpu > 0.7)
```

## SLA 强制告警兜底（必须实现）
```
如果 actual_cpu > 0.9 且持续 >= 15 分钟：强制告警（忽略模型）
```

---

# 🧩 八、Prometheus 指标输出（无歧义版本）

HTTP /metrics 输出格式必须包含：

```
# HELP db_ai_cpu_pred Predicted normal CPU value
# TYPE db_ai_cpu_pred gauge
db_ai_cpu_pred{instanceid="xx"} 0.63

# HELP db_ai_cpu_score AI anomaly score
# TYPE db_ai_cpu_score gauge
db_ai_cpu_score{instanceid="xx"} 4.21
```

---

# 🧩 九、Claude 必须生成的模块（无歧义版本）

Claude 编写代码必须包含：

1. **Prometheus 数据拉取模块**（历史 & 最近 60 分钟）
2. **特征工程模块**（周期编码、序列构建）
3. **LSTM 模型类（PyTorch）**
4. **训练脚本（包含清洗 & 滑动窗口）**
5. **残差桶统计脚本（含退化策略）**
6. **在线推理模块（模型加载 + score 计算）**
7. **告警判定模块（可配置阈值）**
8. **Prometheus /metrics 服务**（Flask/FastAPI）
9. **示例 JSON 输出**

Claude 的所有代码必须：
- 完整、可运行
- 不跳过细节（如张量维度、排序、异常处理）
- 严格符合上述“无歧义规范”



---

# 🧩 十、系统重启后的状态恢复与持久化策略

为了确保系统在 **重启后无需重新训练模型、不用重新学习基线、不用重新构建时间桶**，必须对模型、基线数据、配置状态进行持久化。Claude 编写代码时必须保证：**所有学习步骤只发生在离线阶段，在线服务永远只加载，不训练**。

---

# 🎯 目标
当系统（服务容器、主机、AIOps 服务等）重启后：

1. **LSTM 不重新训练**，直接加载权重文件
2. **时间桶残差基线（μ、σ）不重新计算**，直接加载
3. 在线服务能立即恢复正常运行并开始提供预测和异常评分
4. 避免因重启导致告警异常抖动

---

# 🧩 一、需要持久化的关键内容

系统必须保存以下 3 类文件，以便重启后直接读取：

## 1. 模型权重（必须持久化）
```
model/
└── lstm_cpu_model.pt
```
- LSTM 的训练结果
- 离线训练完成后保存
- 重启后只需 `load_state_dict()` 加载即可
- **不重新训练**

## 2. 时间桶残差统计 μ、σ（必须持久化）
```
baseline/
└── bucket_mu_sigma.json
```
其中包含每个 `(hour, dow)` 桶的统计值，例如：
```json
{
  "10-1": {"mu": 0.03, "sigma": 0.02},
  "23-2": {"mu": -0.01, "sigma": 0.04}
}
```

- 这是“每天/每周固定时间的业务基线”
- 重启后直接加载，不重新统计
- bucket 样本不足时的 fallback 规则仍然生效

## 3. 配置文件（建议持久化）
```
config/
└── settings.yaml
```
包含：
- Prometheus 地址
- score_threshold（默认 3）
- cpu_alert_threshold（默认 0.7）
- 模型文件路径
- baseline 路径
- 可选的告警开关

---

# 🧩 二、系统重启后的加载流程（Claude 必须实现）

重启后在线服务必须执行以下流程：

```
1. 读取 settings.yaml（获取路径/阈值）
2. 加载 lstm_cpu_model.pt
3. 加载 bucket_mu_sigma.json
4. 从 Prometheus 拉取最近60分钟CPU
5. 构造输入序列（60×5）
6. LSTM 推理得到 pred_cpu
7. 计算 residual = actual - pred
8. 查找对应时间桶的 μ、σ
9. 计算 score = |residual - μ| / σ
10. 暴露 /metrics 数据（pred_cpu、score）
```

### ❗ 重要约束（Claude 必须遵守）
- **在线服务不能训练模型**（GPU/CPU 波动会导致业务不稳定）
- **在线服务不能重新统计 μ、σ**（需要离线稳定产生）
- **所有学习均发生在离线批处理阶段**

---

# 🧩 三、初学者可理解的目录结构（建议）

Claude 必须生成的项目结构：

```
/opt/ai_anomaly/
│
├── model/                  # LSTM 权重存放目录
│   └── lstm_cpu_model.pt
│
├── baseline/               # 时间桶残差基线
│   └── bucket_mu_sigma.json
│
├── config/
│   └── settings.yaml       # 阈值、Prometheus 配置
│
├── logs/
│
└── service/                # 在线推理和 exporter
    ├── predict.py
    ├── exporter.py
    └── run.sh
```

这套目录便于：
- 快速部署
- 更新模型不影响服务逻辑
- 多环境（国内/海外）对齐
- 故障排查

---

# 🧩 四、是否需要持久化“最近 60 分钟数据”？
**不需要。**

因为系统重启后可以直接向 Prometheus 拉取：
```
query_range?start=now-60m&end=now&step=60s
```
Prometheus 本身就是“短期指标存储”，不需要在本地缓存窗口数据。

---

# 🧩 五、告警状态是否要持久化？（可选）
如果你想避免：
- 系统重启后，Alertmanager 误判为“告警恢复/再触发”

可以持久化：
```
ai_state/
└── last_alert_status.json
```
示例：
```json
{
  "cdb-xxx": {
    "is_alerting": true,
    "last_alert_time": "2025-11-16 10:00:00"
  }
}
```

但这是可选项，特别是 Alertmanager 自带抑制机制（`for: 5m`）时。

---

# 🧩 六、Claude 代码必须支持的行为

Claude 编写的在线服务代码必须：

1. **只加载，不训练**：
   - 加载模型权重
   - 加载桶基线
2. **离线任务单独存在**：
   - 训练模型的脚本不在在线服务中执行
   - 统计 μ、σ 的脚本也是离线执行
3. **路径可配置**：
   - 模型路径和基线路径来自 settings.yaml
4. **出现文件不存在时的行为**：
   - 必须错误提示，而不是静默重新训练
5. **支持热更新模型**：
   - 新权重文件可替换旧文件
   - 服务自动 reload 或运维重启即可生效

---

# 🧩 十一、训练与离线构建脚本清单（Claude 必须实现）

本节明确列出 **需要训练的脚本** 与 **离线构建脚本**，便于 Claude 直接按照文件粒度实现，用户也可按脚本顺序逐步执行与调试。

---

## 1. 训练脚本：`train_lstm_cpu.py`

### 功能
- 从 Prometheus 或本地 CSV 加载历史 CPU 数据
- 进行数据清洗（剔除故障时段）
- 构造特征（含时间周期特征）
- 构造 60 分钟滑动窗口数据集
- 训练 LSTM 回归模型
- 保存模型权重到 `model/lstm_cpu_model.pt`

### 必须包含的步骤
1. 参数读取（可从 `config/settings.yaml` 读取）：
   - Prometheus 地址 / 或 CSV 路径
   - 训练起止时间
   - 实例过滤规则（可选）
2. 加载并拼接多实例数据
3. 清洗：剔除 CPU >90% 且持续 ≥15 分钟的明显故障时段（或按照用户传入的故障时间段列表）
4. 特征工程：
   - 计算 hour, dow
   - 计算 hour_sin/hour_cos、dow_sin/dow_cos
5. 构造窗口：
   - X: `[batch, 60, 5]`
   - y: `[batch]`
6. 切分 train/val 数据集（按时间切分）
7. 定义并训练 LSTM 模型（含 loss 打印、val loss 打印）
8. 保存最优模型权重到 `model/lstm_cpu_model.pt`

---

## 2. 残差基线构建脚本：`build_baseline_bucket.py`

### 功能
- 加载训练好的 LSTM 模型
- 使用一段“健康历史数据”（推荐最近 14 天）
- 计算每个时间点的预测值与残差
- 按 (hour, dow) 分桶统计 μ、σ（含样本不足 fallback）
- 输出 `baseline/bucket_mu_sigma.json`

### 必须包含的步骤
1. 加载 `model/lstm_cpu_model.pt`
2. 加载历史 CPU 数据（同样做特征工程与窗口构造）
3. 对每条样本 t：
   - `pred_cpu(t) = model(X_t)`
   - `residual(t) = actual_cpu(t) - pred_cpu(t)`
   - 根据 timestamp 计算 hour,dow
4. 分桶统计：
   - 主桶 key = `"{hour}-{dow}"`
   - 若样本数 < 50，则只按 hour 聚合
   - 若仍不足，则纳入全局桶
5. 对每个桶计算：
   - μ_bucket, σ_bucket（σ < 1e-4 时强制设置为 0.05）
6. 将所有桶信息输出为 JSON：
   - 路径：`baseline/bucket_mu_sigma.json`

---

## 3. 调试用脚本（建议）：`debug_plot_cpu_pred.py`

### 功能
- 读取某个实例在指定日期范围内的 CPU 数据
- 加载 `lstm_cpu_model.pt` 与 `bucket_mu_sigma.json`
- 画出：
  - 实际 CPU vs 预测 CPU 曲线
  - 残差曲线
  - score 曲线
- 用于人工验证训练效果与异常检测效果

### 必须包含的步骤
1. 参数：instanceid、起止时间
2. 从 Prometheus / CSV 拉取数据
3. 执行特征工程与序列构造
4. 模型推理得到 pred_cpu
5. 根据 bucket μ、σ 计算 score
6. 使用 matplotlib 输出多图对比

---

## 4. Claude 实现要求汇总（针对训练相关脚本）

Claude 在实现训练相关脚本时必须：

1. 将训练、基线构建、调试绘图拆分为 **独立脚本文件**：
   - `train_lstm_cpu.py`
   - `build_baseline_bucket.py`
   - `debug_plot_cpu_pred.py`
2. 确保每个脚本：
   - 可以单独运行
   - 有清晰的命令行参数（如输入时间范围、实例 ID）
   - 有日志输出（打印当前阶段与关键统计信息）
3. 脚本之间通过文件交互：
   - `train_lstm_cpu.py` 产生 `model/lstm_cpu_model.pt`
   - `build_baseline_bucket.py` 产生 `baseline/bucket_mu_sigma.json`
   - `debug_plot_cpu_pred.py` 使用上述两个文件进行可视化验证
4. 所有脚本均可使用同一份 `config/settings.yaml` 作为配置来源，减少硬编码。

---

# 🧩 十二、分阶段演进与项目结构设计（单实例→多实例→多数据库）

本节定义项目在功能演进上的 4 个阶段，以及对应的目录规划，确保：
- 第 1 阶段只做 **一个实例的一个指标预测** 就能跑通；
- 后续阶段在不推翻已有代码的前提下，逐步扩展到 **多指标、多实例、多数据库类型**；
- Claude 在实现时，需严格按本结构预留扩展点。

---

# 🎯 阶段划分概览

1. **Phase 1**：单实例 & 单指标（例如：一个 MySQL 实例的 CPU）
2. **Phase 2**：单实例 & 多指标（例如：一个 MySQL 实例的 CPU + QPS + 连接数）
3. **Phase 3**：多实例 & 多指标（同一种数据库类型，多台 MySQL 实例）
4. **Phase 4**：多数据库类型 & 多实例 & 多指标（MySQL + Redis + MongoDB 等）

---

# 🧩 顶层目录结构（含阶段扩展规划）

项目根目录保持不变，但在 offline/online 之下通过 **子包 / 子目录** 支持不同阶段的场景：

```bash
ai-db-anomaly/
├── CLAUDE.md
├── README.md
├── config/
│   ├── settings.yaml                 # 通用配置（Prometheus、阈值、模型路径）
│   └── scenarios/                    # 不同阶段/场景的配置
│       ├── phase1_single_metric.yaml
│       ├── phase2_multi_metric.yaml
│       ├── phase3_multi_instance.yaml
│       └── phase4_multi_db.yaml
├── offline/
│   ├── core/                         # 核心通用逻辑（后续阶段也复用）
│   │   ├── data_loader.py            # 通用数据拉取（支持实例列表、指标列表）
│   │   ├── features.py               # 通用特征工程（含时间特征、多指标拼接）
│   │   ├── model_lstm.py             # 通用 LSTM / 多输入结构
│   │   └── utils.py
│   ├── phase1_single_metric/
│   │   ├── train_lstm_cpu.py         # 单实例单指标训练
│   │   ├── build_baseline_bucket.py  # 单指标残差基线
│   │   └── debug_plot_cpu_pred.py    # 单指标调试画图
│   ├── phase2_multi_metric/
│   │   ├── train_lstm_metrics.py     # 单实例多指标训练（输入维度>5）
│   │   ├── build_baseline_bucket.py  # 可按“主指标”（CPU）统计残差基线
│   │   └── debug_plot_metrics_pred.py
│   ├── phase3_multi_instance/
│   │   ├── train_lstm_multi_instance.py  # 多实例数据混合训练
│   │   ├── build_baseline_multi_instance.py
│   │   └── debug_plot_instance_compare.py
│   └── phase4_multi_db/
│       ├── train_lstm_multi_db.py       # 支持 db_type 维度（MySQL/Redis/etc.）
│       ├── build_baseline_multi_db.py   # 按 db_type+instance 维度构建基线
│       └── debug_plot_multi_db.py
├── online/
│   ├── core/
│   │   ├── predictor.py              # 通用预测接口（支持实例、指标、db_type 参数）
│   │   ├── bucket_loader.py          # 通用 bucket_mu_sigma 加载 & 查询
│   │   └── scoring.py                # 通用 score 计算与告警逻辑
│   ├── phase1_single_metric/
│   │   ├── exporter.py               # 只暴露单指标（例如 db_ai_cpu_pred/score）
│   │   └── app.py                    # 可选 REST 接口（仅支持单实例/单指标）
│   ├── phase2_multi_metric/
│   │   ├── exporter.py               # 暴露 CPU/QPS/连接数预测与评分
│   │   └── app.py
│   ├── phase3_multi_instance/
│   │   ├── exporter.py               # 支持实例维度 label
│   │   └── app.py
│   └── phase4_multi_db/
│       ├── exporter.py               # 增加 db_type label（mysql/redis/…）
│       └── app.py
├── model/
│   ├── phase1_lstm_cpu.pt
│   ├── phase2_lstm_metrics.pt
│   ├── phase3_lstm_multi_instance.pt
│   └── phase4_lstm_multi_db.pt
├── baseline/
│   ├── phase1_bucket_mu_sigma.json
│   ├── phase2_bucket_mu_sigma.json
│   ├── phase3_bucket_mu_sigma.json
│   └── phase4_bucket_mu_sigma.json
├── logs/
│   ├── offline_phase1.log
│   ├── offline_phase2.log
│   ├── online_phase1.log
│   └── ...
└── scripts/
    ├── run_phase1_offline.sh
    ├── run_phase1_online.sh
    ├── run_phase2_offline.sh
    ├── run_phase2_online.sh
    ├── run_phase3_offline.sh
    ├── run_phase3_online.sh
    ├── run_phase4_offline.sh
    └── run_phase4_online.sh
```

---

# 🧩 各阶段实现策略（Claude 实现时必须遵循）

## Phase 1：单实例 & 单指标

### 目标
- 只支持：一个 MySQL 实例、一个指标（CPU）
- 跑通完整链路：训练 → 基线 → 在线预测 → /metrics

### 特点
- 特征维度：5（cpu + 时间特征）
- 模型：最简单的 LSTM 回归
- bucket 基线：只针对 CPU 残差构建

### 脚本位置
- 训练 & 基线：`offline/phase1_single_metric/`
- 在线服务：`online/phase1_single_metric/`
- 模型/基线文件：`model/phase1_lstm_cpu.pt`、`baseline/phase1_bucket_mu_sigma.json`

---

## Phase 2：单实例 & 多指标

### 目标
- 支持同一个 MySQL 实例的多个指标联合建模，例如：
  - CPU、QPS、连接数、线程数、rows_read、慢 SQL 数量
- 使用多维输入，让 LSTM 学到指标之间的关联
- 仍以 CPU 为“主告警指标”（残差/score 针对 CPU 计算）

### 特点
- 特征维度 > 5（例如：5 + N 指标）
- LSTM 输入增加多个数值特征
- 残差与 score 默认仍对 CPU 做（也可扩展对其他指标做）

### 实现方式
- 复用 `offline/core/` 中的数据加载和特征工程
- 在 `offline/phase2_multi_metric/train_lstm_metrics.py` 中：
  - 从配置读取 `metrics: [cpu, qps, connections, ...]`
  - 构造多维特征序列
- 在 `online/phase2_multi_metric/exporter.py` 中：
  - 暴露多个预测值 & score（例如 `db_ai_cpu_score`, `db_ai_qps_score`）

---

## Phase 3：多实例 & 多指标（同一种数据库类型）

### 目标
- 支持多个 MySQL 实例（例如 cdb-xxx、cdb-yyy ...）
- 同一模型可以共享多个实例的数据进行训练
- 在线指标中增加 `instanceid` 维度

### 特点
- 训练数据集：按 instanceid 分组，再合并训练
- 模型仍是同一套 LSTM 结构（共享权重）
- bucket 基线可以：
  - 按实例独立统计（推荐）
  - 或按实例+时间桶组合统计

### 实现方式
- `offline/phase3_multi_instance/train_lstm_multi_instance.py`：
  - 遍历多个实例，统一构造训练样本
- `baseline/phase3_bucket_mu_sigma.json`：
  - key 可以扩展为：`"{instanceid}|{hour}-{dow}"`
- `online/phase3_multi_instance/exporter.py`：
  - 暴露：`db_ai_cpu_score{instanceid="cdb-xxx"}`

---

## Phase 4：多数据库类型 & 多实例 & 多指标

### 目标
- 支持：
  - 多种数据库类型：MySQL、Redis、MongoDB、Doris 等
  - 每种 DB 有多个实例
  - 每个实例有多个指标
- 为后续“统一 AI 异常检测平台”预留扩展空间

### 特点
- 数据维度增加 `db_type`，建议作为：
  - one-hot 编码 或 embedding 特征
- 指标集合按 db_type 配置：
  - MySQL 指标：CPU、QPS、连接数、IOPS ...
  - Redis 指标：内存使用、命中率、ops、evicted_keys ...
- 模型可以：
  - 共用一套多任务模型
  - 或按 db_type 拆分多套模型（配置中控制）

### 实现方式
- `config/scenarios/phase4_multi_db.yaml` 配置：
  - 支持 db_type → 指标列表映射
- `offline/phase4_multi_db/train_lstm_multi_db.py`：
  - 在特征中加入 db_type 维度
- `baseline/phase4_bucket_mu_sigma.json`：
  - key 可设计为：`"{db_type}|{instanceid}|{hour}-{dow}"`
- `online/phase4_multi_db/exporter.py`：
  - Prometheus label 中增加 `db_type="mysql"|"redis"|...`

---

## Claude 的扩展要求

Claude 在实现代码时必须：

1. **Phase 1 优先完成**，其他阶段可以先留空脚本框架（含 TODO 注释）。
2. 所有阶段应尽量复用 `offline/core/` 和 `online/core/` 的通用逻辑，避免复制粘贴。
3. 阶段切换应通过：
   - 不同的 config 文件（`config/scenarios/*.yaml`）
   - 不同的脚本入口（`scripts/run_phaseX_*.sh`）
4. Phase 2/3/4 的代码必须兼容 Phase 1 设计，不推翻原始结构。

---

# ✔ 文档完毕
Claude 必须严格遵循本章节的持久化策略，确保系统在任何重启场景中都无需重新训练或重新学习基线。
Claude 必须严格按本规范实现全部模块。

