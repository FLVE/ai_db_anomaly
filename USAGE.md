# AI Database Anomaly Detection System - 使用指南

## 📋 概述

这是一个基于LSTM的数据库异常检测系统，用于MySQL CPU指标的智能监控和告警。系统分为离线训练和在线推理两部分。

---

## 🚀 快速开始

### 1. 环境准备

```bash
# 安装依赖
pip install -r requirements.txt

# 确保Prometheus可访问
# 默认地址：http://127.0.0.1:9090
```

### 2. 配置系统

编辑配置文件：

**config/settings.yaml** - 全局配置
```yaml
prometheus:
  url: "http://127.0.0.1:9090"  # 修改为实际Prometheus地址

model:
  phase1_path: "model/phase1_lstm_cpu.pt"

baseline:
  phase1_path: "baseline/phase1_bucket_mu_sigma.json"

alert:
  score_threshold: 3.0    # 异常评分阈值（3σ原则）
  cpu_threshold: 0.7      # CPU硬阈值
```

**config/scenarios/phase1.yaml** - Phase 1场景配置
```yaml
instance:
  id: "cdb-xxx"            # 修改为实际实例ID

metric:
  name: "cdb_cpu_use_rate" # Prometheus指标名称
  step: "60s"

train:
  days: 14                 # 训练数据天数
  exclude_fault_periods: []  # 故障时段（可选）

baseline:
  days: 14                 # 基线数据天数
```

---

## 📦 离线训练流程

### Step 1: 训练LSTM模型

```bash
python offline/phase1_single_metric/train_lstm_cpu.py
```

**功能：**
- 从Prometheus拉取最近14天数据
- 自动清洗故障时段（CPU>0.9持续15分钟）
- 训练LSTM模型（20个epoch）
- 输出：`model/phase1_lstm_cpu.pt`

**预期日志：**
```
=== Phase1 LSTM Training Started ===
Training data range: 14 days (...)
Loaded 20160 data points
After cleaning: 19800 data points remain
Built 19740 sequences of shape (19740, 60, 5)
Train: 15792 samples, Val: 3948 samples
[Epoch 1/20] Train Loss: 0.012345, Val Loss: 0.011234
...
=== Training completed! Model saved to model/phase1_lstm_cpu.pt ===
```

### Step 2: 构建残差基线

```bash
python offline/phase1_single_metric/build_baseline_bucket.py
```

**功能：**
- 使用训练好的模型预测健康数据
- 按(hour, dow)分桶统计残差μ和σ
- 构建三级fallback桶：(hour,dow) → hour → global
- 输出：`baseline/phase1_bucket_mu_sigma.json`

**预期日志：**
```
=== Phase1 Baseline Construction Started ===
Baseline data range: 14 days (...)
Loaded 20160 data points
Built 20100 sequences for baseline calculation
Sufficient (hour, dow) buckets: 142
Hour-only fallback buckets created: 24
Global fallback bucket created with 20100 samples
=== Baseline construction completed! ===
```

### 一键离线训练

```bash
bash scripts/run_phase1_offline.sh
```

---

## 🌐 在线推理服务

### 启动Prometheus Exporter

```bash
python online/phase1_single_metric/exporter.py
```

或使用脚本：
```bash
bash scripts/run_phase1_online.sh
```

**服务端点：**
- **健康检查**: `http://localhost:8080/health`
- **指标暴露**: `http://localhost:8080/metrics`

### 暴露的Prometheus指标

```prometheus
# HELP db_ai_cpu_actual Actual CPU usage
# TYPE db_ai_cpu_actual gauge
db_ai_cpu_actual{instanceid="cdb-xxx"} 0.65

# HELP db_ai_cpu_pred Predicted normal CPU usage
# TYPE db_ai_cpu_pred gauge
db_ai_cpu_pred{instanceid="cdb-xxx"} 0.60

# HELP db_ai_cpu_score AI anomaly score for CPU
# TYPE db_ai_cpu_score gauge
db_ai_cpu_score{instanceid="cdb-xxx"} 2.5

# HELP db_ai_cpu_alert Alert status (1=alerting, 0=normal)
# TYPE db_ai_cpu_alert gauge
db_ai_cpu_alert{instanceid="cdb-xxx"} 0

# HELP db_ai_cpu_residual Residual (actual - predicted)
# TYPE db_ai_cpu_residual gauge
db_ai_cpu_residual{instanceid="cdb-xxx"} 0.05
```

---

## 🔍 调试和可视化

### 运行调试脚本

```bash
python offline/phase1_single_metric/debug_plot_cpu_pred.py --days 7 --output logs/debug_plot.png
```

**参数：**
- `--days`: 可视化天数（默认7天）
- `--output`: 输出图片路径

**输出图表包含：**
1. 实际CPU vs 预测CPU曲线
2. 残差（actual - pred）曲线
3. 异常评分曲线（含阈值线）
4. 告警状态时间线

---

## ⚠️ 告警规则

系统使用双重判定机制：

### 1. 主要告警条件（同时满足）
```
alert = (score > 3.0) AND (actual_cpu > 0.7)
```

- **score > 3.0**: AI评分超过3σ阈值
- **actual_cpu > 0.7**: CPU实际使用率超过70%

### 2. SLA强制告警（规划中）
```
如果 CPU > 0.9 且持续 >= 15分钟：强制告警
```

---

## 🔧 集成Prometheus & Alertmanager

### 1. Prometheus配置

在Prometheus配置文件中添加scrape job：

```yaml
scrape_configs:
  - job_name: 'ai_db_anomaly'
    static_configs:
      - targets: ['localhost:8080']
    scrape_interval: 60s
```

### 2. Alertmanager告警规则

创建告警规则文件 `alerts/db_ai_alerts.yml`：

```yaml
groups:
  - name: db_ai_anomaly
    interval: 1m
    rules:
      - alert: DatabaseCPUAnomalyDetected
        expr: db_ai_cpu_alert{instanceid="cdb-xxx"} == 1
        for: 5m
        labels:
          severity: warning
          service: database
        annotations:
          summary: "AI检测到数据库CPU异常"
          description: "实例 {{ $labels.instanceid }} CPU异常评分超过阈值，当前score={{ $value }}"

      - alert: DatabaseCPUHighScore
        expr: db_ai_cpu_score{instanceid="cdb-xxx"} > 5
        for: 2m
        labels:
          severity: critical
          service: database
        annotations:
          summary: "数据库CPU异常评分严重超标"
          description: "实例 {{ $labels.instanceid }} 异常评分达到 {{ $value }}，需要立即关注"
```

### 3. Grafana仪表盘

创建Grafana Panel示例：

**面板1: CPU对比图**
```promql
# 实际CPU
db_ai_cpu_actual{instanceid="cdb-xxx"}

# 预测CPU
db_ai_cpu_pred{instanceid="cdb-xxx"}
```

**面板2: 异常评分**
```promql
db_ai_cpu_score{instanceid="cdb-xxx"}
```

**面板3: 告警状态**
```promql
db_ai_cpu_alert{instanceid="cdb-xxx"}
```

---

## 📂 项目结构

```
ai-db-anomaly/
├── config/                  # 配置文件
│   ├── settings.yaml        # 全局配置
│   └── scenarios/
│       └── phase1.yaml      # Phase1场景配置
├── offline/                 # 离线训练
│   ├── core/                # 通用模块
│   │   ├── data_loader.py   # Prometheus数据加载
│   │   ├── features.py      # 特征工程
│   │   └── model_lstm.py    # LSTM模型定义
│   └── phase1_single_metric/
│       ├── train_lstm_cpu.py           # 训练脚本
│       ├── build_baseline_bucket.py    # 基线构建
│       └── debug_plot_cpu_pred.py      # 调试可视化
├── online/                  # 在线推理
│   ├── core/
│   │   ├── predictor.py     # 预测器
│   │   ├── bucket_loader.py # 基线加载
│   │   └── scoring.py       # 评分计算
│   └── phase1_single_metric/
│       └── exporter.py      # Prometheus指标暴露
├── model/                   # 模型文件（运行后生成）
│   └── phase1_lstm_cpu.pt
├── baseline/                # 基线文件（运行后生成）
│   └── phase1_bucket_mu_sigma.json
├── logs/                    # 日志和调试输出
└── scripts/                 # 运行脚本
    ├── run_phase1_offline.sh
    └── run_phase1_online.sh
```

---

## 🐛 常见问题

### Q1: 训练时提示"No data loaded"

**原因：** Prometheus连接失败或查询参数错误

**解决：**
1. 检查Prometheus地址是否正确
2. 确认实例ID和指标名称正确
3. 手动测试Prometheus查询：
   ```bash
   curl "http://localhost:9090/api/v1/query_range?query=cdb_cpu_use_rate{instanceid=\"cdb-xxx\"}&start=1609459200&end=1609545600&step=60s"
   ```

### Q2: 在线服务启动失败"Model not found"

**原因：** 模型文件不存在

**解决：**
```bash
# 先运行离线训练
bash scripts/run_phase1_offline.sh
```

### Q3: 指标暴露为空

**原因：** 最近60分钟数据不足

**解决：**
- 确保Prometheus有最近60分钟的连续数据
- 检查online服务日志中的错误信息

### Q4: 评分异常高或低

**原因：** 基线数据质量问题

**解决：**
1. 重新构建基线（使用更长时间的健康数据）
2. 检查是否包含了故障时段数据
3. 运行调试脚本查看预测效果

---

## 📈 性能优化建议

1. **训练数据量**: 建议使用14-30天数据训练
2. **基线更新频率**: 每周重新构建一次基线
3. **模型重训练**: 每月或业务模式变化时重新训练
4. **告警阈值调整**: 根据实际告警准确率调整score_threshold

---

## 🔄 系统维护

### 定期任务

**每周：** 重新构建基线
```bash
python offline/phase1_single_metric/build_baseline_bucket.py
```

**每月：** 重新训练模型
```bash
bash scripts/run_phase1_offline.sh
```

**实时：** 监控在线服务健康状态
```bash
curl http://localhost:8080/health
```

---

## 📞 技术支持

遇到问题请检查：
1. 日志文件：`logs/*.log`
2. 系统日志输出
3. Prometheus连接状态
4. 模型和基线文件是否存在

---

## 📝 后续规划

- **Phase 2**: 多指标联合建模（CPU + QPS + 连接数）
- **Phase 3**: 多实例支持
- **Phase 4**: 多数据库类型支持（MySQL + Redis + MongoDB）

详见 CLAUDE.md 第十二章节。
