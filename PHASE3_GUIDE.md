# Phase 3: 多实例单指标训练指南

## 🎯 概述

Phase 3 支持**多个 MySQL 实例共享一个 LSTM 模型**进行 CPU 异常检测：

- **共享模型**：多个实例的数据合并训练一个模型
- **独立监控**：每个实例独立预测和暴露指标
- **灵活基线**：支持按实例独立统计或全局统计两种策略
- **Prometheus 集成**：指标带 `instanceid` 标签

---

## 📋 前置条件

1. Phase 1 已完成（了解基本流程）
2. 已配置 Prometheus 数据源
3. 有多个 MySQL 实例需要监控

---

## 🔧 配置步骤

### 1. 编辑实例列表

编辑 `config/scenarios/phase3.yaml`：

```yaml
instances:
  - id: "cdb-6gkk27fm"
    description: "主数据库"
  - id: "cdb-xxxxxxxx"
    description: "从库1"
  - id: "cdb-yyyyyyyy"
    description: "从库2"
  # 添加更多实例...
```

**说明**：
- `id`：实例ID，必须与 Prometheus 中的 `instanceid` 标签匹配
- `description`：实例描述（可选）

---

### 2. 选择基线策略

在 `config/scenarios/phase3.yaml` 中配置：

```yaml
baseline:
  days: 14
  strategy: "per_instance"  # 或 "global"
```

**策略说明**：

| 策略 | 适用场景 | Bucket Key 格式 | 优点 | 缺点 |
|------|----------|----------------|------|------|
| **per_instance** | 实例负载模式差异大 | `{instanceid}\|{hour}-{dow}` | 精准，考虑实例差异 | 需要每个实例有足够数据 |
| **global** | 实例负载模式相似 | `{hour}-{dow}` | 数据利用率高 | 忽略实例差异 |

**推荐**：默认使用 `per_instance`

---

### 3. 配置故障排除（可选）

如需排除特定实例的故障时段：

```yaml
train:
  days: 14
  exclude_fault_periods:
    - instanceid: "cdb-6gkk27fm"
      start: "2025-11-10T10:00:00Z"
      end: "2025-11-10T12:00:00Z"
      reason: "主机故障"
    - instanceid: "cdb-xxxxxxxx"
      start: "2025-11-12T14:00:00Z"
      end: "2025-11-12T15:00:00Z"
      reason: "慢SQL导致CPU飙升"
```

---

## 🚀 运行流程

### 一键执行离线流程

```bash
cd /root/studio/ai_db_anomaly
bash scripts/run_phase3_offline.sh
```

**执行内容**：
1. 从所有配置的实例拉取 CPU 数据
2. 合并数据并训练共享 LSTM 模型
3. 为每个实例构建残差基线

**输出文件**：
- `model/phase3_lstm_cpu.pt` - 共享模型权重
- `baseline/phase3_bucket_mu_sigma.json` - 多实例基线

---

### 启动在线服务

```bash
bash scripts/run_phase3_online.sh
```

**服务功能**：
- 监听端口：8080
- 为所有实例提供实时预测
- 暴露 Prometheus 指标（带 `instanceid` 标签）

---

## 📊 Prometheus 指标格式

访问 http://localhost:8080/metrics，输出示例：

```prometheus
# 实例1
db_ai_cpu_actual{instanceid="cdb-6gkk27fm"} 0.45
db_ai_cpu_pred{instanceid="cdb-6gkk27fm"} 0.42
db_ai_cpu_score{instanceid="cdb-6gkk27fm"} 1.2
db_ai_cpu_alert{instanceid="cdb-6gkk27fm"} 0.0
db_ai_cpu_residual{instanceid="cdb-6gkk27fm"} 0.03

# 实例2
db_ai_cpu_actual{instanceid="cdb-xxxxxxxx"} 0.78
db_ai_cpu_pred{instanceid="cdb-xxxxxxxx"} 0.35
db_ai_cpu_score{instanceid="cdb-xxxxxxxx"} 5.6
db_ai_cpu_alert{instanceid="cdb-xxxxxxxx"} 1.0
db_ai_cpu_residual{instanceid="cdb-xxxxxxxx"} 0.43
```

---

## 🔍 Grafana 配置示例

### 面板1：多实例 CPU 对比

```promql
# 实际CPU
db_ai_cpu_actual

# 预测CPU
db_ai_cpu_pred
```

**图表类型**：Time series
**Legend**：`{{instanceid}} - {{__name__}}`

---

### 面板2：异常评分

```promql
db_ai_cpu_score
```

**阈值线**：3.0（score_threshold）

---

### 面板3：告警状态

```promql
db_ai_cpu_alert
```

**图表类型**：State timeline

---

## ⚙️ Alertmanager 告警规则

```yaml
groups:
  - name: ai_anomaly_alerts
    interval: 30s
    rules:
      - alert: AICPUAnomalyDetected
        expr: db_ai_cpu_alert > 0
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "实例 {{ $labels.instanceid }} CPU异常"
          description: "AI检测到CPU异常，当前score={{ $value }}"
```

---

## 🧪 验证与调试

### 1. 检查模型和基线

```bash
ls -lh model/phase3_lstm_cpu.pt
ls -lh baseline/phase3_bucket_mu_sigma.json
```

### 2. 查看基线内容

```bash
head -30 baseline/phase3_bucket_mu_sigma.json
```

**per_instance 策略示例**：
```json
{
  "cdb-6gkk27fm|10-1": {"mu": 0.03, "sigma": 0.02, "count": 120},
  "cdb-xxxxxxxx|10-1": {"mu": 0.05, "sigma": 0.03, "count": 115},
  "cdb-6gkk27fm|hour-10": {"mu": 0.04, "sigma": 0.025, "count": 850},
  "cdb-6gkk27fm|global": {"mu": 0.02, "sigma": 0.03, "count": 15000}
}
```

### 3. 测试单个实例指标

```bash
curl -s http://localhost:8080/metrics | grep 'instanceid="cdb-6gkk27fm"'
```

---

## 🆚 Phase 1 vs Phase 3

| 对比项 | Phase 1 | Phase 3 |
|-------|---------|---------|
| 实例数量 | 1个 | 多个 |
| 模型 | 单实例专用 | 多实例共享 |
| 基线 | 单实例 (hour,dow) | 支持 per_instance 或 global |
| Bucket Key | `{hour}-{dow}` | `{instanceid}\|{hour}-{dow}` |
| 指标 Label | 无 instanceid | 有 instanceid |
| 适用场景 | 单库试点 | 生产环境多库监控 |

---

## 🔄 扩展到更多实例

### 添加新实例

1. 编辑 `config/scenarios/phase3.yaml`，添加实例ID
2. 重新运行离线流程：
   ```bash
   bash scripts/run_phase3_offline.sh
   ```
3. 重启在线服务：
   ```bash
   # 停止旧服务 (Ctrl+C)
   bash scripts/run_phase3_online.sh
   ```

### 移除实例

1. 从配置中删除实例
2. 重新训练（可选，旧数据不影响）
3. 重启在线服务

---

## 🐛 常见问题

### Q1: 某个实例数据不足，训练失败？

**原因**：实例数据量 < 100 条或清洗后不足

**解决**：
- 检查 Prometheus 是否有该实例数据
- 增加 `train.days` 天数
- 临时移除该实例，待数据充足后再加入

---

### Q2: per_instance 策略下某些实例告警不准？

**原因**：该实例数据不足，fallback 到全局桶

**解决**：
- 检查基线文件中是否有该实例的桶
- 增加 `baseline.days` 天数
- 或切换到 `global` 策略

---

### Q3: 如何查看哪个实例触发告警？

**Prometheus 查询**：
```promql
db_ai_cpu_alert{instanceid="cdb-6gkk27fm"}
```

**或查看所有告警实例**：
```promql
db_ai_cpu_alert > 0
```

---

## 📚 下一步

完成 Phase 3 后，可以扩展到：

- **Phase 2**：单实例多指标（CPU + QPS + 连接数）
- **Phase 4**：多数据库类型（MySQL + Redis + MongoDB）

---

## 📞 技术支持

- 查看日志：在线服务终端输出
- 检查配置：`config/scenarios/phase3.yaml`
- 模型路径：`config/settings.yaml`
