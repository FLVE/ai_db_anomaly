# AI 异常检测告警逻辑说明

## 🎯 告警触发条件

系统使用 **双重条件判定**，必须同时满足两个条件才会触发告警：

```python
alert = (score > score_threshold) AND (actual_cpu > cpu_threshold)
```

### 条件 1：异常评分 (score) 超过阈值

**默认阈值：** `score_threshold = 3.0` （可在 `config/settings.yaml` 配置）

**Score 计算公式：**
```
score = |residual - μ| / σ

其中：
- residual = actual_cpu - pred_cpu  （实际值 - 预测值）
- μ = 该时间桶的历史残差均值
- σ = 该时间桶的历史残差标准差
```

**含义：**
- score > 3 表示当前残差偏离历史正常模式超过 **3 倍标准差**
- 这是统计学中的 **3σ 原则**（99.7% 置信度）

### 条件 2：实际 CPU 超过硬阈值

**默认阈值：** `cpu_threshold = 0.7` （即 70%）

**注意：** 这个值是 **小数形式（0-1）**，因为在线推理时已经归一化了。

**含义：**
- 只有当实际 CPU > 70% 时才可能告警
- 避免低 CPU 时的误报（例如 CPU=5% 的小波动不重要）

---

## 📊 Score 计算详解

### 1. 时间桶策略

系统根据当前时间查找对应的 **残差基线（μ 和 σ）**，使用三级 fallback：

```
优先级 1: (hour, dow) 桶  →  例如 "10-1" (周二 10:00-10:59)
优先级 2: hour-only 桶   →  例如 "hour-10" (所有星期的 10:00-10:59)
优先级 3: global 桶      →  全局统计（所有时间）
```

**为什么按桶统计？**
- 不同时间段的业务模式不同
- 例如：每小时初 (10:00-10:02) 高峰时 residual 波动大 → σ 大 → 不容易告警
- 平时 (10:30) 低峰时 residual 波动小 → σ 小 → 异常更容易被检测

### 2. 举例说明

#### 场景 1：每小时初的正常高峰（不告警）

```
时间: 周二 10:01
实际 CPU: 85%
预测 CPU: 80%
residual: 85 - 80 = 5

查找桶 "10-1" (周二10点):
  μ = 2.5    （历史上这个时间段残差均值）
  σ = 8.0    （历史上这个时间段残差标准差，因为高峰波动大）

score = |5 - 2.5| / 8.0 = 0.31  ✅ 远小于 3，不告警
```

**解释：**
- 虽然 CPU 85% 很高，但预测值也是 80%（模型学会了这个高峰）
- 残差只有 5%，在这个时段的正常波动范围内（σ=8）
- **结果：正常业务高峰，不告警**

#### 场景 2：平时的异常突增（告警）

```
时间: 周二 10:30
实际 CPU: 85%
预测 CPU: 5%   （这个时间段平时 CPU 很低）
residual: 85 - 5 = 80

查找桶 "10-1":
  μ = 1.2    （这个时段平时残差很小）
  σ = 3.5    （这个时段平时波动小）

score = |80 - 1.2| / 3.5 = 22.5  ❌ 远大于 3，触发告警

同时：actual_cpu = 85% > cpu_threshold (70%) ✅

最终：alert = True ❌ 告警！
```

**解释：**
- 预测值只有 5%（因为这个时间段平时很低）
- 实际值却突增到 85%，残差 80% 远超正常范围
- **结果：异常突增，告警**

#### 场景 3：低 CPU 的小波动（不告警）

```
时间: 周二 03:00
实际 CPU: 5%
预测 CPU: 2%
residual: 3

score = |3 - 0.5| / 1.0 = 2.5  ✅ 小于 3

但是：actual_cpu = 5% < cpu_threshold (70%) ❌

最终：alert = False ✅ 不告警
```

**解释：**
- 虽然 score 有点高，但 CPU 绝对值很低（5%）
- 这种小波动对业务影响不大，不需要告警
- **结果：低 CPU 小波动，不告警**

---

## 🔧 配置参数

### 在 `config/settings.yaml` 中调整：

```yaml
alert:
  score_threshold: 3.0      # 异常评分阈值（3σ 原则）
  cpu_threshold: 0.7        # CPU 硬阈值（70%）
```

### 参数调优建议：

| 参数 | 建议值 | 说明 |
|------|--------|------|
| **score_threshold** | 2.5 - 4.0 | 越小越敏感（告警多），越大越保守 |
| **cpu_threshold** | 0.6 - 0.8 | 只关心高 CPU 时的异常 |

**敏感度调整：**
- 告警太多（误报多）：增大 `score_threshold` 到 3.5 或 4.0
- 告警太少（漏报多）：减小 `score_threshold` 到 2.5 或 2.0
- 低 CPU 也想检测：降低 `cpu_threshold` 到 0.5 或 0.4

---

## 📈 告警指标暴露

### Prometheus 指标

系统会暴露以下指标到 `/metrics` 端点：

```prometheus
# 实际 CPU 值
db_ai_cpu_actual{instanceid="cdb-6gkk27fm"} 85.0

# 预测的正常 CPU 值
db_ai_cpu_pred{instanceid="cdb-6gkk27fm"} 80.0

# 残差（actual - pred）
db_ai_cpu_residual{instanceid="cdb-6gkk27fm"} 5.0

# 异常评分
db_ai_cpu_score{instanceid="cdb-6gkk27fm"} 0.31

# 告警状态（1=告警，0=正常）
db_ai_cpu_alert{instanceid="cdb-6gkk27fm"} 0
```

### 在 Alertmanager 中配置告警规则

```yaml
groups:
  - name: ai_db_anomaly
    interval: 1m
    rules:
      # 方式 1: 直接使用 AI 的告警判定
      - alert: DB_AI_CPU_Anomaly
        expr: db_ai_cpu_alert == 1
        for: 3m  # 持续 3 分钟才告警，避免抖动
        labels:
          severity: warning
        annotations:
          summary: "数据库 {{ $labels.instanceid }} CPU 异常"
          description: "AI 检测到异常：CPU={{ $value }}"

      # 方式 2: 自定义规则（同时参考 score 和 CPU）
      - alert: DB_AI_CPU_High_Score
        expr: db_ai_cpu_score > 3 and db_ai_cpu_actual > 70
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "数据库 {{ $labels.instanceid }} CPU 异常评分高"
          description: |
            实际 CPU: {{ printf "%.1f" (query "db_ai_cpu_actual{instanceid='$labels.instanceid'}") }}%
            预测 CPU: {{ printf "%.1f" (query "db_ai_cpu_pred{instanceid='$labels.instanceid'}") }}%
            异常评分: {{ printf "%.2f" $value }}
```

---

## 🧪 如何验证告警逻辑

### 方式 1：查看日志

```bash
tail -f logs/exporter_*.log | grep "Prediction:"
```

日志输出示例：
```
Prediction: CPU=85.500, Pred=80.300, Score=0.8, Alert=False   # 正常高峰
Prediction: CPU=5.220, Pred=5.180, Score=0.5, Alert=False     # 平时低峰
Prediction: CPU=88.900, Pred=10.335, Score=22.5, Alert=True   # 异常！
```

### 方式 2：直接查询指标

```bash
curl http://localhost:8080/metrics | grep db_ai_cpu
```

### 方式 3：在 Grafana 中可视化

创建仪表板，显示：
- 实际 CPU vs 预测 CPU 曲线
- Score 曲线（设置阈值线在 3.0）
- Alert 状态（红色=告警，绿色=正常）

---

## ⚠️ 注意事项

### 1. cpu_threshold 的单位问题

**重要：** 当前配置文件中 `cpu_threshold: 0.7` 是 **百分比的小数形式**。

**检查在线推理代码：**
```python
# 在 predictor.py 中，actual_cpu 是原始百分比（0-100）
actual_cpu = df_seq.iloc[-1]["cpu"]  # 例如 85.0

# 告警判定时比较的是百分比形式
alert = (score > 3.0) and (actual_cpu > 0.7)  # ← 这里有问题！
```

**修正建议：** 将配置改为百分比形式，代码中也使用百分比比较：

```yaml
# config/settings.yaml
alert:
  score_threshold: 3.0
  cpu_threshold: 70  # 改为 70 而不是 0.7
```

然后在代码中：
```python
alert = (score > score_threshold) and (actual_cpu > cpu_threshold)
```

### 2. 模型未学习高峰时的误报

**问题：** 如果训练时删除了高峰数据，会导致：
- 预测值总是很低（例如 5%）
- 每次高峰时 residual 巨大（80-90%）
- score 爆表 → 误报

**解决：** 必须保留业务高峰数据训练模型（已在最新代码中修正）

### 3. 基线过时导致的误判

**问题：** 如果业务模式变化（例如流量增长），旧的基线（μ/σ）不准确

**解决：** 定期重新训练和更新基线：
```bash
# 每周自动更新
0 2 * * 0 cd /path/to/ai_db_anomaly && bash scripts/train_and_reload.sh
```

---

## 📚 总结

**告警触发逻辑：**
```
IF (异常评分 > 3σ) AND (CPU > 70%):
    触发告警
ELSE:
    不告警
```

**关键点：**
1. ✅ **双重保护**：既看统计异常（score），又看绝对值（CPU%）
2. ✅ **时间桶分段**：不同时间段有不同的正常模式
3. ✅ **自适应阈值**：通过 σ 自动适应不同时段的波动性
4. ✅ **避免误报**：低 CPU 的小波动不告警

**适用场景：**
- ✅ 检测业务高峰时段内的异常突增
- ✅ 检测平时低峰时段的异常突增
- ✅ 忽略正常的业务周期性高峰
- ✅ 忽略低 CPU 时的小波动

修改后的训练代码（保留业务高峰）配合这套告警逻辑，将能准确识别真正的异常！
