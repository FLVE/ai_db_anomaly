# 数据清洗指南 - 处理Prometheus污染数据

## 📋 概述

训练AI模型时，使用被污染的数据会导致模型学习到错误的"正常模式"，从而降低异常检测的准确性。本系统提供了两种数据清洗机制来解决这个问题。

---

## 🎯 两种清洗方式

### 方式一：手动指定故障时段（精确控制）⭐ 推荐

**适用场景**：
- 您知道具体哪些时间段数据被污染
- 已经有明确的故障事件记录
- 需要精确控制清洗范围

**优点**：
- ✅ 精确控制，不误删正常数据
- ✅ 可追溯，明确记录了哪些时段被排除
- ✅ 可重复，配置文件可版本控制

---

### 方式二：自动检测异常（自动化）

**适用场景**：
- 不确定具体哪些时段有问题
- 希望系统自动识别明显异常
- 污染数据特征明显（如CPU长期>90%）

**优点**：
- ✅ 自动化，无需人工标注
- ✅ 快速，立即可用
- ✅ 覆盖全面，不遗漏明显异常

**限制**：
- ⚠️ 只能识别明显异常（CPU>90%持续15分钟）
- ⚠️ 可能误删真实高负载场景

---

## 🔧 方式一：手动指定故障时段

### Step 1: 识别污染时段

首先，您需要确定哪些时段的数据被污染了。常见方式：

**1. 查看监控系统**
```bash
# 在Grafana中查看CPU曲线，找出异常时段
# 或直接查询Prometheus
curl "http://prometheus-base.xiaoe-tools.com/api/v1/query_range?query=cdb_cpu_use_rate{instanceid=\"cdb-6gkk27fm\"}&start=1730419200&end=1730505600&step=300s"
```

**2. 查看事故记录**
- 数据库宕机时间
- 主机故障时间
- 慢查询引发的CPU飙升
- 死锁事件
- 批量任务引发的异常负载

**3. 识别特征**
污染数据通常有这些特征：
- CPU持续>90%
- 突然的CPU尖刺（不符合业务规律）
- 零值或缺失值
- 明显的数据跳变

### Step 2: 编辑配置文件

编辑 `config/scenarios/phase1.yaml`：

```yaml
train:
  days: 14
  exclude_fault_periods:
    # 案例1: 2025-11-01 上午10点到12点，数据库宕机
    - start: "2025-11-01T10:00:00"
      end: "2025-11-01T12:00:00"

    # 案例2: 2025-11-03 下午2:30到3:45，慢SQL导致CPU飙升
    - start: "2025-11-03T14:30:00"
      end: "2025-11-03T15:45:00"

    # 案例3: 2025-11-05 凌晨，批量任务异常
    - start: "2025-11-05T01:00:00"
      end: "2025-11-05T03:30:00"
```

**时间格式说明**：
- 格式：ISO 8601 标准格式 `YYYY-MM-DDTHH:MM:SS`
- 时区：使用系统本地时区（与Prometheus一致）
- 示例：`2025-11-10T14:30:00` 表示 2025年11月10日下午2点30分

### Step 3: 运行训练

```bash
# 系统会自动排除配置的故障时段
bash scripts/run_phase1_offline.sh
```

**训练日志会显示清洗信息**：
```
=== Phase1 LSTM Training Started ===
Loading data for instance: cdb-6gkk27fm
Loaded 20160 data points
Cleaning 3 fault periods...
Removed 120 points in fault period [2025-11-01 10:00:00 to 2025-11-01 12:00:00]
Removed 75 points in fault period [2025-11-03 14:30:00 to 2025-11-03 15:45:00]
Removed 150 points in fault period [2025-11-05 01:00:00 to 2025-11-05 03:30:00]
After cleaning: 19815 data points remain
```

---

## 🤖 方式二：自动检测异常

### 自动检测规则

系统会自动检测并移除满足以下条件的数据：
```
CPU > 0.9 (90%) 且 持续时长 >= 15 分钟
```

**检测逻辑**：
1. 标记所有 CPU > 90% 的数据点
2. 查找连续的高CPU时段
3. 移除持续时间 ≥ 15分钟的时段

### 无需额外配置

自动检测功能**默认开启**，无需任何配置。

```bash
# 直接运行训练即可
bash scripts/run_phase1_offline.sh
```

**训练日志会显示自动检测结果**：
```
Auto-detecting and removing anomalies (CPU>0.9 for 15+ min)...
Detected anomaly: CPU>0.9 for 23 minutes at index 4521-4543
Detected anomaly: CPU>0.9 for 18 minutes at index 8901-8918
Removed 41 anomalous data points
```

### 调整自动检测参数（可选）

如果默认参数不适合您的场景，可以修改训练脚本：

编辑 `offline/phase1_single_metric/train_lstm_cpu.py`，找到第161行：

```python
# 当前默认值
df = detect_and_remove_anomalies(df, cpu_threshold=0.9, duration_minutes=15)

# 调整为更严格（只清洗极端异常）
df = detect_and_remove_anomalies(df, cpu_threshold=0.95, duration_minutes=30)

# 调整为更宽松（清洗更多可疑数据）
df = detect_and_remove_anomalies(df, cpu_threshold=0.85, duration_minutes=10)
```

---

## 🎯 组合使用两种方式（最佳实践）⭐

推荐同时使用两种方式，互为补充：

```yaml
# config/scenarios/phase1.yaml

train:
  days: 14
  exclude_fault_periods:
    # 手动指定已知的故障时段
    - start: "2025-11-01T10:00:00"
      end: "2025-11-01T12:00:00"
```

**执行顺序**：
1. 首先执行**手动指定的故障时段清洗**
2. 然后执行**自动检测清洗**

这样可以：
- ✅ 精确清除已知污染数据
- ✅ 自动发现未知异常数据
- ✅ 最大程度保证训练数据质量

---

## 📊 验证清洗效果

### 方法1: 查看训练日志

```bash
python offline/phase1_single_metric/train_lstm_cpu.py 2>&1 | tee logs/training.log

# 查看清洗统计
grep "Removed" logs/training.log
grep "After cleaning" logs/training.log
```

### 方法2: 使用调试可视化

训练完成后，运行可视化脚本查看预测效果：

```bash
python offline/phase1_single_metric/debug_plot_cpu_pred.py --days 7 --output logs/debug_plot.png
```

查看生成的图表：
- 如果预测曲线贴合实际曲线，说明清洗效果好
- 如果预测曲线偏离实际曲线，可能需要调整清洗策略

### 方法3: 检查基线统计

查看生成的基线文件：

```bash
cat baseline/phase1_bucket_mu_sigma.json | jq '.global'
```

输出示例：
```json
{
  "mu": 0.45,      # 全局均值应在合理范围（如0.3-0.7）
  "sigma": 0.15,   # 标准差应较小（如0.1-0.2）
  "count": 19800   # 样本数量
}
```

---

## 🔍 常见污染场景与处理方案

### 场景1: 数据库宕机/重启

**特征**：
- CPU突然掉到0或者100%
- 持续数分钟到数小时

**处理**：
```yaml
exclude_fault_periods:
  - start: "2025-11-05T02:30:00"
    end: "2025-11-05T02:45:00"  # 宕机+恢复时间
```

### 场景2: 慢SQL或死锁

**特征**：
- CPU突然飙升到90%+
- 持续时间不定（几分钟到几小时）

**处理**：
```yaml
exclude_fault_periods:
  - start: "2025-11-03T14:20:00"
    end: "2025-11-03T15:30:00"  # 根据日志确定时间范围
```

### 场景3: 批量任务异常

**特征**：
- 通常在固定时间（如凌晨）
- CPU持续高负载
- 非正常业务行为

**处理**：
```yaml
exclude_fault_periods:
  - start: "2025-11-02T01:00:00"
    end: "2025-11-02T03:00:00"
  - start: "2025-11-03T01:00:00"
    end: "2025-11-03T03:00:00"
```

### 场景4: 监控系统故障

**特征**：
- 数据缺失（空值）
- 数据异常跳变
- 不符合物理规律

**处理**：
```yaml
exclude_fault_periods:
  - start: "2025-11-01T00:00:00"
    end: "2025-11-01T23:59:59"  # 整天的数据都有问题
```

### 场景5: 主机级故障

**特征**：
- 所有指标异常
- CPU、内存、磁盘IO同时异常

**处理**：
```yaml
exclude_fault_periods:
  - start: "2025-10-28T10:00:00"
    end: "2025-10-28T18:00:00"  # 故障修复完成时间
```

---

## ⚠️ 注意事项

### 1. 不要过度清洗

**错误做法**：
```yaml
# ❌ 错误：把所有高负载时段都排除
exclude_fault_periods:
  - start: "2025-11-01T09:00:00"
    end: "2025-11-01T18:00:00"  # 整个工作时间
  - start: "2025-11-02T09:00:00"
    end: "2025-11-02T18:00:00"
```

**后果**：
- 模型无法学习到正常的业务高峰
- 导致正常高峰时段频繁误报

**正确做法**：
- ✅ 只排除**确实有故障**的时段
- ✅ 保留正常的业务高峰数据

### 2. 区分"正常高负载"和"异常负载"

| 类型 | 特征 | 处理方式 |
|------|------|----------|
| **正常高负载** | 每天固定时间出现、有业务规律、可预测 | ✅ 保留（训练数据） |
| **异常负载** | 不规律、由故障引起、不符合业务模式 | ❌ 排除（污染数据） |

**示例**：
```
✅ 保留: 每天早上9点业务高峰，CPU到80%
❌ 排除: 某天凌晨3点突然CPU 100%（慢SQL）
```

### 3. 时间范围要准确

```yaml
# ✅ 好的做法：精确到故障开始和结束
- start: "2025-11-03T14:23:00"
  end: "2025-11-03T15:47:00"

# ⚠️ 可以接受：稍微扩大范围（前后5-10分钟）
- start: "2025-11-03T14:20:00"
  end: "2025-11-03T15:50:00"

# ❌ 不好的做法：范围过大
- start: "2025-11-03T12:00:00"
  end: "2025-11-03T18:00:00"
```

### 4. 保留足够的训练数据

清洗后至少保留：
- **最少**: 7天的连续数据
- **推荐**: 10-14天的数据
- **最佳**: 14-30天的数据

如果清洗后数据不足：
```
After cleaning: 5000 data points remain  # ⚠️ 太少了！

建议：
- 增加训练天数（days: 21 或 30）
- 或减少排除时段
```

---

## 📝 配置模板

### 模板1: 最小配置（只用自动检测）

```yaml
train:
  days: 14
  exclude_fault_periods: []  # 空列表，只依赖自动检测
```

### 模板2: 标准配置（手动+自动）

```yaml
train:
  days: 14
  exclude_fault_periods:
    - start: "2025-11-01T10:00:00"
      end: "2025-11-01T12:00:00"
```

### 模板3: 严格配置（多个故障时段）

```yaml
train:
  days: 21  # 增加训练天数以补偿清洗掉的数据
  exclude_fault_periods:
    - start: "2025-10-25T14:00:00"
      end: "2025-10-25T16:00:00"
    - start: "2025-10-28T01:00:00"
      end: "2025-10-28T03:00:00"
    - start: "2025-11-01T10:00:00"
      end: "2025-11-01T12:00:00"
    - start: "2025-11-03T14:30:00"
      end: "2025-11-03T15:45:00"
```

---

## 🔄 更新清洗策略后的流程

如果您修改了 `exclude_fault_periods` 配置：

```bash
# 1. 重新训练模型（使用新的清洗策略）
python offline/phase1_single_metric/train_lstm_cpu.py

# 2. 重新构建基线
python offline/phase1_single_metric/build_baseline_bucket.py

# 3. 验证效果
python offline/phase1_single_metric/debug_plot_cpu_pred.py --days 7

# 4. 重启在线服务（加载新模型和基线）
# 先停止旧服务（Ctrl+C）
bash scripts/run_phase1_online.sh
```

---

## 🎓 最佳实践总结

1. **优先使用手动指定** - 对已知故障时段进行精确清洗
2. **保留自动检测** - 作为补充，发现未知异常
3. **适度清洗** - 不要过度清洗正常的业务高峰
4. **验证效果** - 使用调试工具检查清洗后的训练效果
5. **记录清洗原因** - 在配置中添加注释说明为什么排除该时段
6. **定期更新** - 每次重训练时检查是否有新的故障时段需要排除

---

## 📞 问题排查

### Q: 清洗后模型效果反而变差了？

**可能原因**：
- 过度清洗，删除了正常的业务高峰数据
- 训练数据不足（清洗后<7天）

**解决方案**：
- 检查 `exclude_fault_periods`，只保留真正的故障时段
- 增加 `train.days` 的值

### Q: 自动检测没有清洗数据？

**可能原因**：
- 数据中没有满足条件的异常（CPU>90%持续15分钟）
- 阈值设置过高

**解决方案**：
- 调整 `cpu_threshold` 和 `duration_minutes` 参数
- 或改用手动指定方式

### Q: 训练日志中没有看到清洗信息？

**检查**：
```bash
# 查看完整日志
python offline/phase1_single_metric/train_lstm_cpu.py 2>&1 | grep -i "clean\|removed"
```

---

**最后更新**: 2025-11-10
**相关文档**: [USAGE.md](USAGE.md), [IMPLEMENTATION_SUMMARY.md](IMPLEMENTATION_SUMMARY.md)
