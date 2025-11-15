# 日志文件说明

## 📁 日志目录

所有日志文件保存在 `logs/` 目录下。

## 📝 日志文件命名规则

### 训练日志
```
logs/train_YYYYMMDD_HHMMSS.log
```
示例：`logs/train_20251115_143020.log`

**包含内容**：
- 数据加载信息
- 特征工程日志
- 归一化前后的数据统计
- 训练进度（每个 epoch 的 loss）
- 模型保存信息

### 基线构建日志
```
logs/baseline_YYYYMMDD_HHMMSS.log
```
示例：`logs/baseline_20251115_143525.log`

**包含内容**：
- 加载模型和 scaler 信息
- 数据加载和特征工程
- 分批预测进度
- 残差计算和桶统计
- 基线文件保存信息

### 在线服务日志
```
logs/exporter_YYYYMMDD_HHMMSS.log
```
示例：`logs/exporter_20251115_150000.log`

**包含内容**：
- 服务启动信息
- 每次预测的结果（CPU, Pred, Score, Alert）
- 错误和警告信息
- HTTP 请求日志

### 调试绘图日志
```
logs/debug_plot.png  # 可视化图表
```

## 🔍 日志查看方法

### 查看最新的训练日志
```bash
ls -lt logs/train_*.log | head -1 | awk '{print $9}' | xargs tail -f
```

### 查看最新的基线日志
```bash
ls -lt logs/baseline_*.log | head -1 | awk '{print $9}' | xargs tail -f
```

### 查看最新的在线服务日志
```bash
ls -lt logs/exporter_*.log | head -1 | awk '{print $9}' | xargs tail -f
```

### 查看所有日志文件
```bash
ls -lht logs/*.log
```

## 📊 日志格式

所有日志使用统一格式：
```
YYYY-MM-DD HH:MM:SS,mmm - module_name - LEVEL - message
```

示例：
```
2025-11-15 14:30:20,123 - offline.phase1_single_metric.train_lstm_cpu - INFO - Training started
2025-11-15 14:30:21,456 - offline.phase1_single_metric.train_lstm_cpu - INFO - Loaded 20160 data points
2025-11-15 14:30:25,789 - offline.phase1_single_metric.train_lstm_cpu - INFO - [Epoch 1/20] Train Loss: 0.0150, Val Loss: 0.0180
```

## 🧹 日志清理

### 手动清理旧日志（保留最近7天）
```bash
find logs/ -name "*.log" -mtime +7 -delete
```

### 查看日志目录大小
```bash
du -sh logs/
```

### 只保留最新的 N 个日志文件
```bash
# 训练日志：只保留最新5个
ls -t logs/train_*.log | tail -n +6 | xargs rm -f

# 基线日志：只保留最新5个
ls -t logs/baseline_*.log | tail -n +6 | xargs rm -f

# 在线服务日志：只保留最新3个
ls -t logs/exporter_*.log | tail -n +4 | xargs rm -f
```

## 🔍 常见问题排查

### 查找训练错误
```bash
grep -i "error\|exception" logs/train_*.log
```

### 查找内存相关问题
```bash
grep -i "memory\|killed\|oom" logs/*.log
```

### 查找预测异常
```bash
grep "Alert=True" logs/exporter_*.log
```

### 统计训练时长
```bash
# 查看最新训练日志的第一行和最后一行
head -1 logs/train_*.log | tail -1
tail -1 logs/train_*.log | tail -1
```

## 📈 日志级别说明

| 级别 | 用途 | 示例 |
|------|------|------|
| INFO | 正常运行信息 | 数据加载、训练进度、预测结果 |
| WARNING | 警告（不影响运行） | 数据点不足、预测值异常 |
| ERROR | 错误（可能影响功能） | 文件不存在、网络错误 |
| DEBUG | 调试信息（默认不输出） | 中间变量值、详细流程 |

## 💡 最佳实践

1. **定期检查日志**
   - 训练后查看 loss 曲线是否收敛
   - 基线构建后确认 σ 值合理
   - 在线运行时监控 score 分布

2. **保留关键日志**
   - 模型训练成功后，备份对应的日志
   - 发现异常时，保存相关日志用于分析

3. **日志轮转**
   - 建议每周清理一次旧日志
   - 或使用 logrotate 自动管理

4. **监控日志大小**
   - 在线服务日志可能增长较快
   - 建议设置日志文件大小限制

## 🚀 示例：完整训练流程的日志查看

```bash
# 1. 启动训练
bash scripts/retrain_with_normalization.sh

# 2. 在另一个终端实时查看训练日志
ls -lt logs/train_*.log | head -1 | awk '{print $9}' | xargs tail -f

# 3. 训练完成后查看基线构建日志
ls -lt logs/baseline_*.log | head -1 | awk '{print $9}' | xargs tail -f

# 4. 启动在线服务并查看日志
python3 -m online.phase1_single_metric.exporter &
tail -f logs/exporter_*.log
```

---

**注意**：所有日志文件都已配置为 UTF-8 编码，支持中文字符。
