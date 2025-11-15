# 小时级周期性负载 - 快速入门

## 🚀 3 步快速配置

如果你的实例 CPU 负载是**小时级周期性变化**（如定时任务、批处理），按照以下步骤操作：

---

### 步骤 1：分析数据周期性

运行周期性分析工具：

```bash
python3 scripts/analyze_periodicity.py
```

工具会输出：
- ✅ 检测到的周期（小时/天/周级）
- ✅ 是否存在分钟级模式
- ✅ 推荐的配置参数

**查看可视化图表**：
```bash
# 图表保存在
logs/periodicity_analysis.png
```

---

### 步骤 2：调整配置

根据分析结果，编辑 `config/scenarios/phase1.yaml`：

#### 场景 A：每小时固定分钟的定时任务
例如：每小时第 15 分钟执行任务

```yaml
sequence:
  window_length: 60  # 保持 60 分钟

features:
  time_features: ['hour', 'dow', 'minute']  # 添加 minute

train:
  days: 14
  epochs: 25
```

#### 场景 B：每 2-3 小时的批处理
例如：每 2 小时运行一次数据同步

```yaml
sequence:
  window_length: 120  # 增加到 120 分钟

features:
  time_features: ['hour', 'dow']  # 默认即可

train:
  days: 14
  epochs: 30
```

#### 场景 C：每 4-6 小时的长周期
例如：每 6 小时一次大批量处理

```yaml
sequence:
  window_length: 240  # 增加到 240 分钟（4 小时）

features:
  time_features: ['hour', 'dow']

train:
  days: 21
  epochs: 30
```

#### 场景 D：混合周期
既有小时内定时任务，又有 N 小时批处理

```yaml
sequence:
  window_length: 180  # 根据主周期调整

features:
  time_features: ['hour', 'dow', 'minute']  # 全部特征

train:
  days: 21
  epochs: 40
```

---

### 步骤 3：重新训练模型

使用新配置重新训练：

```bash
bash scripts/retrain_with_normalization.sh
```

训练完成后，检查：
```bash
# 查看预测效果
python3 -m offline.phase1_single_metric.debug_plot_cpu_pred

# 查看生成的图表
logs/debug_plot.png
```

---

## ⚙️ 配置参数说明

### window_length（窗口长度）

**原则**：窗口长度 ≥ 主要周期长度

| 你的周期 | 推荐窗口长度 |
|---------|------------|
| 小时内（定时任务） | 60 分钟 |
| 1-2 小时 | 60-120 分钟 |
| 2-3 小时 | 120-180 分钟 |
| 4-6 小时 | 240-360 分钟 |

### time_features（时间特征）

可选特征：
- `hour`: 小时 (0-23) - 捕捉 "几点钟" 的模式
- `dow`: 星期几 (0-6) - 捕捉 "周几" 的模式
- `minute`: 分钟 (0-59) - 捕捉 "每小时第几分钟" 的模式
- `dom`: 日期 (1-31) - 捕捉 "每月第几天" 的模式

**选择建议**：
- 基础配置：`['hour', 'dow']`
- 有小时内模式：`['hour', 'dow', 'minute']`
- 有月度模式：`['hour', 'dow', 'dom']`

### days（训练天数）

| 周期复杂度 | 最少天数 | 推荐天数 |
|-----------|---------|---------|
| 简单（单一周期） | 7 天 | 14 天 |
| 中等（2-3个周期） | 14 天 | 21 天 |
| 复杂（多周期叠加） | 21 天 | 28 天 |

### epochs（训练轮数）

| 数据复杂度 | 推荐 epochs |
|-----------|------------|
| 简单周期 | 20-25 |
| 中等周期 | 25-30 |
| 复杂周期 | 30-50 |

---

## ✅ 验证效果

### 1. 查看训练日志
```
[Epoch 20/30] Train Loss: 0.0015, Val Loss: 0.0018
```
- Val Loss 应该持续下降
- 最终 Val Loss < 0.01 为佳

### 2. 查看基线文件
```bash
cat baseline/phase1_bucket_mu_sigma.json
```

正常情况：
```json
{
  "10-1": {
    "mu": 0.02,
    "sigma": 0.15    ← 应该 < 1（归一化后）或 < 5（原始值）
  }
}
```

### 3. 查看预测图
```bash
python3 -m offline.phase1_single_metric.debug_plot_cpu_pred
```

预测曲线应该：
- ✅ 紧密跟随实际曲线
- ✅ 周期性高峰被准确预测
- ✅ 残差围绕 0 波动

---

## 🔧 常见问题

### Q1: 周期性高峰仍然误报怎么办？

**原因**：窗口长度不够或缺少时间特征

**解决**：
1. 重新运行 `python3 scripts/analyze_periodicity.py`
2. 增加 `window_length`
3. 添加 `minute` 特征
4. 重新训练

### Q2: 训练 Loss 不收敛？

**解决**：
1. 增加 `epochs` 到 40-50
2. 增加训练天数 `days`
3. 检查数据质量（是否有太多异常值）

### Q3: 预测值和实际值相差很大？

**检查**：
1. 确认运行了归一化修复：`bash scripts/retrain_with_normalization.sh`
2. 确认 `model/phase1_cpu_scaler.json` 存在
3. 确认窗口长度配置正确

---

## 📚 更多信息

- **详细指南**：`HOURLY_PERIODICITY_GUIDE.md`
- **数据归一化修复**：`DATA_NORMALIZATION_FIX.md`
- **总体使用说明**：`USAGE.md`

---

**快速联系**：
- 周期性分析异常 → 查看 `HOURLY_PERIODICITY_GUIDE.md` 案例分析
- 训练相关问题 → 查看 `DATA_NORMALIZATION_FIX.md`
- 告警策略调优 → 查看 `USAGE.md`
