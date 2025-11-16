# 预测值为负数问题修复方案

## 🔍 问题现象

```
Prediction: CPU=0.190, Pred=-0.445, Score=10.17, Alert=False
```

预测值出现负数 `-0.445`，这在 CPU 百分比数据中是不合理的。

---

## 🎯 问题根源

### 问题 1：CPUScaler 使用数据实际范围而不是固定范围

**当前 scaler.json:**
```json
{
  "min_val": 0.05,    ← 训练数据的最小值
  "max_val": 96.46,   ← 训练数据的最大值
  "fitted": true
}
```

**问题：**
- Scaler 的 `fit()` 方法使用了 `np.min(data)` 和 `np.max(data)`
- 训练数据中最小值是 0.05（不是 0）
- 当 LSTM 预测的归一化值 < 0 时，反归一化会产生 < 0.05 的值

**反归一化计算：**
```python
# LSTM 输出（归一化值）: -0.005
pred_cpu = -0.005 * (96.46 - 0.05) + 0.05
         = -0.005 * 96.41 + 0.05
         = -0.482 + 0.05
         = -0.432  ← 负数！
```

### 问题 2：LSTM 没有输出范围限制

LSTM 的输出层是线性层：
```python
self.fc = nn.Linear(hidden_size, 1)
```

没有激活函数限制输出范围，所以可能输出任意值（包括负值和 > 1 的值）。

---

## ✅ 解决方案

### 方案 1：使用固定范围 0-100（推荐）

#### 修改 CPUScaler 的 fit() 方法

**目标：** 无论训练数据的实际范围如何，都使用固定的 0-100 范围。

```python
def fit(self, data: np.ndarray) -> 'CPUScaler':
    """
    固定使用 0-100 范围，不使用数据的实际范围
    """
    # 不使用 np.min/max，固定范围
    self.min_val = 0.0
    self.max_val = 100.0
    self.fitted = True

    # 记录数据实际范围（仅用于日志）
    actual_min = float(np.min(data))
    actual_max = float(np.max(data))
    logger.info(f"Scaler fitted with fixed range [0, 100]")
    logger.info(f"  Data actual range: [{actual_min:.2f}, {actual_max:.2f}]")

    return self
```

**优点：**
- ✅ 反归一化结果在 [0, 100] 范围内（即使 LSTM 输出稍微超出 [0, 1]）
- ✅ 不同训练批次的 scaler 一致
- ✅ 符合 CPU 百分比的语义

**注意：** 训练数据中的负值必须提前过滤掉（已在最新代码中实现）

#### 修改在线推理，添加范围限制

即使使用固定范围，LSTM 仍可能输出极端值。在推理时添加 clip：

```python
# 反归一化预测值
pred_cpu = self.scaler.inverse_transform(np.array([pred_cpu_normalized]))[0]

# 限制到合理范围
pred_cpu = np.clip(pred_cpu, 0, 100)
```

---

### 方案 2：使用 Sigmoid 激活函数（备选）

修改 LSTM 模型的输出层：

```python
class LSTMPredictor(nn.Module):
    def __init__(self, input_dim, hidden_size=64, num_layers=2):
        super().__init__()
        self.lstm = nn.LSTM(input_dim, hidden_size, num_layers,
                           batch_first=True, dropout=0.2)
        self.fc = nn.Linear(hidden_size, 1)
        self.sigmoid = nn.Sigmoid()  # 新增

    def forward(self, x):
        out, _ = self.lstm(x)
        out = self.fc(out[:, -1, :])
        out = self.sigmoid(out)  # 强制输出在 [0, 1]
        return out
```

**优点：**
- ✅ 模型输出强制在 [0, 1] 范围
- ✅ 不会出现负值或 > 1 的值

**缺点：**
- ⚠️ 需要重新训练模型
- ⚠️ Sigmoid 在接近 0 和 1 时梯度很小，可能影响训练

---

### 方案 3：仅在推理时 clip（快速修复）

**不修改训练代码，只修改在线推理：**

```python
# 7. 反归一化预测值，还原到原始范围
pred_cpu = self.scaler.inverse_transform(np.array([pred_cpu_normalized]))[0]

# 8. 限制到合理范围 [0, 100]
pred_cpu = np.clip(pred_cpu, 0, 100)
```

**优点：**
- ✅ 快速修复，不需要重新训练
- ✅ 避免负值和超出 100 的值

**缺点：**
- ⚠️ 治标不治本，没有解决 scaler 范围问题

---

## 🔧 推荐实施方案

**组合方案：方案 1 + 方案 3**

1. 修改 CPUScaler.fit() 使用固定范围 0-100
2. 在在线推理时添加 clip 保护
3. 重新训练模型

### 实施步骤

#### Step 1: 修改 CPUScaler

```python
# offline/core/scaler.py

def fit(self, data: np.ndarray) -> 'CPUScaler':
    """
    使用固定范围 [0, 100]，适用于 CPU 百分比数据

    Args:
        data: CPU 数据数组（仅用于验证）

    Returns:
        self
    """
    # 固定使用 0-100 范围
    self.min_val = 0.0
    self.max_val = 100.0
    self.fitted = True

    # 记录数据实际范围（仅用于日志和验证）
    actual_min = float(np.min(data))
    actual_max = float(np.max(data))
    logger.info(f"Scaler fitted with fixed range: [0.0, 100.0]")
    logger.info(f"Training data actual range: [{actual_min:.2f}, {actual_max:.2f}]")

    # 验证数据是否在合理范围内
    if actual_min < -1.0 or actual_max > 105.0:
        logger.warning(f"Training data range [{actual_min:.2f}, {actual_max:.2f}] seems abnormal for CPU percentage!")

    return self
```

#### Step 2: 修改在线推理，添加范围保护

```python
# online/core/predictor.py

# 7. 反归一化预测值，还原到原始范围（0-100）
pred_cpu = self.scaler.inverse_transform(np.array([pred_cpu_normalized]))[0]

# 8. 限制到合理范围 [0, 100]（防止 LSTM 输出异常值）
pred_cpu = float(np.clip(pred_cpu, 0, 100))

logger.debug(f"Prediction after denormalization and clipping: {pred_cpu:.3f}")
```

#### Step 3: 重新训练模型

```bash
# 删除旧的 scaler 和模型
rm model/phase1_cpu_scaler.json model/phase1_lstm_cpu.pt

# 重新训练（会使用新的 scaler 逻辑）
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 重新构建基线
python3 -m offline.phase1_single_metric.build_baseline_bucket

# 热加载
curl -X POST http://localhost:8080/reload
```

---

## 📊 修复后的预期效果

### 修复前：
```
Prediction: CPU=0.190, Pred=-0.445, Score=10.17, Alert=False
                             ^^^^^^ 负数！
```

### 修复后：
```
Prediction: CPU=0.190, Pred=0.000, Score=3.80, Alert=False
                             ^^^^^ 被 clip 到 0
```

或者如果 LSTM 学习得更好：
```
Prediction: CPU=0.190, Pred=0.250, Score=1.20, Alert=False
                             ^^^^^ 合理的预测值
```

---

## 🎯 总结

**问题原因：**
1. CPUScaler 使用数据实际范围（0.05-96.46）而不是固定范围（0-100）
2. LSTM 输出可能超出 [0, 1] 范围
3. 反归一化时产生负值

**解决方案：**
1. ✅ 修改 CPUScaler.fit() 使用固定范围 [0, 100]
2. ✅ 在推理时添加 np.clip(pred_cpu, 0, 100)
3. ✅ 重新训练模型

**预期改进：**
- ✅ 预测值永远在 [0, 100] 范围内
- ✅ 不会出现负数或超过 100 的异常值
- ✅ 更符合 CPU 百分比的语义
