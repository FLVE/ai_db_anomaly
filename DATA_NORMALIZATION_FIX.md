# 数据归一化修复说明

## 🔍 问题诊断

### 症状
在线预测时出现：
```
Prediction: CPU=21.690, Pred=2.664, Score=0.75, Alert=False
```
- **实际 CPU**: 21.69%
- **预测 CPU**: 2.66%
- **误差**: 19.03%（相对误差 87.7%）

### 根本原因

1. **特征尺度不一致**
   - CPU 数据范围：0-100（百分比）
   - 时间特征范围：-1 到 +1（sin/cos 编码）
   - **尺度差异 100 倍**

2. **训练效果差**
   - 从基线文件 `baseline/phase1_bucket_mu_sigma.json` 可以看出：
     - 残差 μ (mu): 4-6
     - 残差 σ (sigma): 16-21
   - σ 值巨大，说明模型预测波动很大，训练质量差

3. **LSTM 难以学习**
   - 神经网络对输入特征尺度敏感
   - 大尺度特征会主导梯度更新
   - 小尺度特征（时间特征）几乎被忽略

## 🛠️ 解决方案

### 核心改进：添加数据归一化

使用 **Min-Max Scaler** 将 CPU 从 0-100 归一化到 0-1，与时间特征保持同一尺度。

### 修改的文件

#### 1. **新增模块**：`offline/core/scaler.py`
- 实现 `CPUScaler` 类
- 支持归一化、反归一化
- 支持保存和加载参数（`model/phase1_cpu_scaler.json`）

#### 2. **训练脚本**：`offline/phase1_single_metric/train_lstm_cpu.py`
- 训练前归一化 CPU 数据（0-100 → 0-1）
- 保存 scaler 参数供在线推理使用
- 使用归一化后的数据训练 LSTM

#### 3. **基线构建**：`offline/phase1_single_metric/build_baseline_bucket.py`
- 加载 scaler 参数
- 使用归一化后的数据计算预测和残差
- 确保残差基线与训练保持一致

#### 4. **在线预测**：`online/core/predictor.py`
- 初始化时加载 scaler
- 输入数据归一化（0-100 → 0-1）
- LSTM 预测后反归一化（0-1 → 0-100）
- 在原始范围计算残差和 score

## 📊 预期效果

### 修复前（当前状态）
- 残差 σ: 16-21（巨大）
- 预测误差：87%+
- 模型基本无效

### 修复后（预期）
- 残差 σ: 预计降低到 2-5
- 预测误差：< 20%
- 模型能准确跟随业务波动

## 🚀 执行步骤

### 方式 1：自动重新训练（推荐）

```bash
chmod +x scripts/retrain_with_normalization.sh
bash scripts/retrain_with_normalization.sh
```

### 方式 2：手动执行

```bash
# 1. 训练模型（含归一化）
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 2. 构建残差基线
python3 -m offline.phase1_single_metric.build_baseline_bucket

# 3. 重启在线服务
bash scripts/run_phase1_online.sh
```

## ✅ 验证方法

### 1. 检查训练日志
应该看到：
```
CPU data before normalization: min=0.00, max=100.00, mean=XX.XX
CPU data after normalization: min=0.0000, max=1.0000
Scaler saved to model/phase1_cpu_scaler.json
```

### 2. 检查基线文件
新的 `baseline/phase1_bucket_mu_sigma.json` 中 σ 应该明显降低：
```json
{
  "10-1": {
    "mu": 0.02,
    "sigma": 0.15
  }
}
```
（σ 从 16-21 降低到 0.1-0.3 范围）

### 3. 测试在线预测
```bash
python3 -m online.phase1_single_metric.app
```
日志应显示：
```
Prediction: CPU=21.690, Pred=20.123, Score=0.45, Alert=False
```
预测值与实际值接近。

### 4. 运行调试脚本
```bash
python3 -m offline.phase1_single_metric.debug_plot_cpu_pred
```
查看 `logs/debug_plot.png`，预测曲线应该跟随实际曲线。

## 📝 技术细节

### 归一化公式
```python
# 正向：CPU (0-100) → normalized (0-1)
cpu_normalized = (cpu - min_val) / (max_val - min_val)

# 反向：normalized (0-1) → CPU (0-100)
cpu = cpu_normalized * (max_val - min_val) + min_val
```

### 为什么选择 Min-Max 而不是 Standard Scaler？
1. CPU 有明确的物理范围（0-100%）
2. Min-Max 保留了原始分布形状
3. 更容易理解和调试
4. 与时间特征（-1 到 +1）尺度匹配

### 重要约束
- **训练和推理必须使用相同的 scaler 参数**
- scaler 参数保存在 `model/phase1_cpu_scaler.json`
- 重新训练会生成新的 scaler，必须同步更新基线

## 🔧 故障排查

### 问题：找不到 scaler 文件
```
FileNotFoundError: model/phase1_cpu_scaler.json
```
**解决**：先运行训练脚本生成 scaler

### 问题：预测值仍然不准
**检查**：
1. 确认 scaler 加载成功（查看日志）
2. 确认基线是用归一化数据构建的
3. 确认模型是用归一化数据训练的

### 问题：残差 σ 仍然很大
**可能原因**：
1. 数据质量差（异常值太多）
2. 训练数据不足
3. 模型 epoch 不够（增加到 30-50）

## 📚 后续优化建议

1. **实验不同的归一化方法**
   - StandardScaler（Z-score 归一化）
   - RobustScaler（对异常值鲁棒）

2. **监控训练质量**
   - 记录每个 epoch 的 val_loss
   - 绘制学习曲线

3. **A/B 测试**
   - 对比归一化前后的告警准确率
   - 统计误报率和漏报率

---

**修复日期**: 2025-11-15
**影响范围**: Phase 1 单实例单指标训练和推理
**向后兼容**: 需要重新训练模型和基线
