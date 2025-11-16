# 代码修复总结

## 📋 已修复的问题

### 问题 1: 预测值为负数 ❌ → ✅ 已修复

**现象:**
```
Prediction: CPU=0.190, Pred=-0.445, Score=10.17, Alert=False
                             ^^^^^^ 负数！
```

**根本原因:**
1. CPUScaler 使用训练数据的实际范围 (0.05-96.46) 而不是固定范围 (0-100)
2. LSTM 输出可能小于 0（归一化值）
3. 反归一化时产生负值：`-0.005 * 96.41 + 0.05 = -0.432`

**修复方案:**
1. ✅ **修改 `offline/core/scaler.py`** - CPUScaler.fit() 使用固定范围 [0, 100]
2. ✅ **修改 `online/core/predictor.py`** - 添加 `np.clip(pred_cpu, 0, 100)` 保护

**修复后效果:**
- 预测值永远在 [0, 100] 范围内
- 不会出现负数或超过 100 的值

---

### 问题 2: 训练数据包含异常（高峰被误删） ❌ → ✅ 已修复

**根本原因:**
- 原代码使用 `cpu_threshold=0.9`（只删除 CPU > 0.9% 的数据）
- 但数据是百分比格式 (0-100)，应该用 `cpu_threshold=90`
- 导致每小时的 80-90% 高峰被当作正常数据训练

**修复方案:**
✅ **修改 `offline/phase1_single_metric/train_lstm_cpu.py`**
1. 过滤负值：`df = df[df['cpu'] >= 0]`
2. 删除自动剔除高峰的逻辑（保留业务高峰数据）
3. 只剔除配置文件中明确指定的故障时段

**修复后效果:**
- 模型会学习"每小时初 80-90% 高峰"的正常模式
- 配合 `time_features: ['hour', 'dow', 'minute']` 可以准确预测高峰

---

## 📝 修改的文件清单

### 1. offline/core/scaler.py

**修改内容:**
```python
def fit(self, data: np.ndarray) -> 'CPUScaler':
    # 修改前：使用数据实际范围
    # self.min_val = float(np.min(data))
    # self.max_val = float(np.max(data))

    # 修改后：使用固定范围 0-100
    self.min_val = 0.0
    self.max_val = 100.0
    self.fitted = True

    # 记录数据实际范围（仅用于日志）
    actual_min = float(np.min(data))
    actual_max = float(np.max(data))
    logger.info(f"Scaler fitted with fixed range: [0.0, 100.0]")
    logger.info(f"Training data actual range: [{actual_min:.2f}, {actual_max:.2f}]")

    # 验证数据是否在合理范围内
    if actual_min < -1.0 or actual_max > 105.0:
        logger.warning(f"⚠️  Training data range seems abnormal!")

    return self
```

### 2. online/core/predictor.py

**修改内容:**
```python
# 7. 反归一化预测值，还原到原始范围（0-100）
pred_cpu = self.scaler.inverse_transform(np.array([pred_cpu_normalized]))[0]

# 7.5 限制预测值到合理范围 [0, 100]（防止 LSTM 输出异常值）
pred_cpu = float(np.clip(pred_cpu, 0, 100))  # ← 新增
logger.debug(f"Prediction after clipping: {pred_cpu:.3f}")

# 8. 获取当前实际CPU值（最后一个点，原始值）
actual_cpu = df_seq.iloc[-1]["cpu"]
```

### 3. offline/phase1_single_metric/train_lstm_cpu.py

**修改内容:**
```python
# 3. 数据清洗
# 3.1 过滤负值（Prometheus 数据中可能存在异常负值）
logger.info("Filtering negative CPU values...")
before_len = len(df)
df = df[df['cpu'] >= 0].reset_index(drop=True)
removed_negative = before_len - len(df)
if removed_negative > 0:
    logger.info(f"Removed {removed_negative} negative CPU values")

# 3.2 剔除明确的故障时段（通过配置文件指定）
fault_periods = scenario["train"].get("exclude_fault_periods", [])
if fault_periods:
    logger.info(f"Cleaning {len(fault_periods)} fault periods...")
    df = clean_fault_periods(df, fault_periods)

# 3.3 不自动剔除高峰数据
# 重要：如果您的业务有每小时、每天的固定高峰（如每小时初 CPU 80-90%），
# 这些高峰应该保留在训练数据中，让模型学习周期性模式。
# 只有明确的故障时段才应该通过 exclude_fault_periods 配置删除。

logger.info(f"After cleaning: {len(df)} data points remain")
```

---

## 🔧 下一步操作

### 重新训练模型

由于修改了核心代码，需要重新训练：

```bash
# 1. 删除旧的模型和 scaler
rm model/phase1_cpu_scaler.json model/phase1_lstm_cpu.pt

# 2. 重新训练（会使用新的 scaler 逻辑和数据清洗逻辑）
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 3. 重新构建基线
python3 -m offline.phase1_single_metric.build_baseline_bucket

# 4. 热加载新模型到在线服务
curl -X POST http://localhost:8080/reload

# 5. 验证效果
tail -f logs/exporter_*.log | grep "Prediction:"
```

### 预期的训练日志

**正确的日志应该显示:**
```
Filtering negative CPU values...
Removed 30 negative CPU values (0.30%)
After cleaning: 10051 data points remain

Scaler fitted with fixed range: [0.0, 100.0]
Training data actual range: [0.17, 96.46]

CPU data before normalization: min=0.17, max=96.46, mean=6.38
CPU data after normalization: min=0.0017, max=0.9646
```

### 预期的预测效果

**修复前:**
```
Prediction: CPU=0.190, Pred=-0.445, Score=10.17, Alert=False  ❌
Prediction: CPU=94.290, Pred=3.335, Score=1378.01, Alert=False  ❌
```

**修复后:**
```
每小时初（09:59-10:02）:
Prediction: CPU=0.240, Pred=0.250, Score=0.02, Alert=False  ✅ (预测准确)
Prediction: CPU=85.500, Pred=83.300, Score=0.8, Alert=False  ✅ (正常高峰)
Prediction: CPU=88.200, Pred=87.100, Score=0.5, Alert=False  ✅ (正常高峰)

平时 (10:30):
Prediction: CPU=0.220, Pred=0.180, Score=0.5, Alert=False  ✅ (正常低峰)

异常情况 (10:30 异常突增):
Prediction: CPU=85.000, Pred=5.200, Score=22.5, Alert=True  ✅ (正确告警)
```

---

## 📚 相关文档

已创建以下详细说明文档：

1. **PROBLEM_DIAGNOSIS.md** - 预测偏差问题的完整诊断
2. **NEGATIVE_PREDICTION_FIX.md** - 负值预测问题的详细修复方案
3. **ALERT_LOGIC.md** - 告警逻辑的详细说明
4. **DATA_NORMALIZATION_FIX.md** - 数据归一化的说明
5. **HOURLY_PERIODICITY_GUIDE.md** - 小时级周期性处理指南

---

## ✅ 修复验证清单

训练完成后，请验证：

- [ ] 训练日志中 scaler 使用 [0.0, 100.0] 范围
- [ ] 训练日志中显示过滤了负值
- [ ] 训练日志中保留了高峰数据（没有大量删除 CPU>80 的点）
- [ ] 在线预测值在 [0, 100] 范围内（无负值）
- [ ] 每小时初的高峰预测值接近实际值（80-90%）
- [ ] 平时低峰的预测值接近实际值（0-1%）
- [ ] 异常突增时能正确告警

---

## 🎯 总结

**已修复的核心问题:**
1. ✅ CPUScaler 使用固定范围 [0, 100]
2. ✅ 预测值添加 clip 保护，永远在 [0, 100]
3. ✅ 训练时过滤负值
4. ✅ 训练时保留业务高峰（不自动删除）

**修复后的优势:**
- ✅ 预测值永远合理（0-100）
- ✅ 模型学会业务周期性（每小时高峰）
- ✅ 准确识别真正的异常
- ✅ 避免正常业务高峰的误报

所有修改已完成，可以重新训练模型了！
