# 模型热加载使用指南

## 🎯 概述

**问题**：重新训练模型后，如何让在线服务使用最新的模型？

**传统方式**：重启服务（会中断监控）
**新方式**：热加载（无需重启，0 停机时间）✅

---

## 🔧 实现原理

### 架构变化

**之前（启动时加载一次）**：
```python
class Phase1Predictor:
    def __init__(self):
        self.model = load_model()  # 只在启动时加载
        # 重新训练后必须重启服务
```

**现在（支持热加载）**：
```python
class Phase1Predictor:
    def __init__(self):
        self._load_model_and_baseline()  # 启动时加载

    def reload_model(self):
        self._load_model_and_baseline()  # 可重复调用
        # 无需重启，运行中加载新模型
```

### 新增的 HTTP 端点

| 端点 | 方法 | 功能 |
|------|------|------|
| `/metrics` | GET | Prometheus 指标（原有）|
| `/health` | GET | 健康检查（原有）|
| `/reload` | **POST** | **热加载模型（新增）** |
| `/info` | **GET** | **查看当前配置（新增）** |

---

## 📋 使用方法

### 方式 1：自动化脚本（推荐）

**一键训练并热加载**：
```bash
bash scripts/train_and_reload.sh
```

这个脚本会：
1. ✅ 检查服务是否运行
2. ✅ 重新训练模型
3. ✅ 构建新基线
4. ✅ 自动触发热加载
5. ✅ 验证配置更新

### 方式 2：手动操作

#### 步骤 1：启动在线服务（如果未运行）
```bash
python3 -m online.phase1_single_metric.exporter &
```

服务日志：
```
Starting Flask server on 0.0.0.0:8080
Available endpoints:
  GET  /metrics  - Prometheus metrics
  GET  /health   - Health check
  POST /reload   - Reload model (hot reload)
  GET  /info     - Model configuration info
```

#### 步骤 2：重新训练模型
```bash
bash scripts/safe_retrain.sh
```

或分步执行：
```bash
# 训练
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 构建基线
python3 -m offline.phase1_single_metric.build_baseline_bucket
```

#### 步骤 3：触发热加载
```bash
curl -X POST http://localhost:8080/reload
```

**成功响应（HTTP 200）**：
```json
{
  "status": "success",
  "message": "Model, scaler, and baseline reloaded successfully",
  "timestamp": "2025-11-15T15:30:00.123456"
}
```

**失败响应（HTTP 500）**：
```json
{
  "status": "error",
  "message": "File not found: model/phase1_lstm_cpu.pt",
  "timestamp": "2025-11-15T15:30:00.123456"
}
```

#### 步骤 4：验证配置（可选）
```bash
curl http://localhost:8080/info
```

**响应**：
```json
{
  "status": "success",
  "config": {
    "instance_id": "cdb-6gkk27fm",
    "metric": "cdb_cpu_use_rate",
    "window_length": 120,
    "time_features": ["hour", "dow", "minute"],
    "input_dim": 7,
    "model_path": "model/phase1_lstm_cpu.pt",
    "baseline_path": "baseline/phase1_bucket_mu_sigma.json"
  }
}
```

---

## 🔍 验证热加载是否成功

### 1. 查看服务日志
```bash
tail -f logs/exporter_*.log
```

**热加载成功的日志**：
```
2025-11-15 15:30:00,123 - online.phase1_single_metric.exporter - INFO - Received reload request
2025-11-15 15:30:00,125 - online.core.predictor - INFO - ============================================================
2025-11-15 15:30:00,126 - online.core.predictor - INFO - 🔄 Reloading model, scaler, and baseline...
2025-11-15 15:30:00,127 - online.core.predictor - INFO - Loading model, scaler, and baseline...
2025-11-15 15:30:00,128 - online.core.predictor - INFO - Model input_dim: 7 (1 value + 3 time features)
2025-11-15 15:30:00,250 - online.core.predictor - INFO - ✓ Model loaded from model/phase1_lstm_cpu.pt
2025-11-15 15:30:00,251 - online.core.predictor - INFO - ✓ Scaler loaded from model/phase1_cpu_scaler.json
2025-11-15 15:30:00,252 - online.core.predictor - INFO - ✓ Baseline loaded from baseline/phase1_bucket_mu_sigma.json
2025-11-15 15:30:00,253 - online.core.predictor - INFO - All components loaded successfully
2025-11-15 15:30:00,254 - online.core.predictor - INFO - ✅ Reload completed successfully
2025-11-15 15:30:00,255 - online.core.predictor - INFO - ============================================================
2025-11-15 15:30:00,256 - online.phase1_single_metric.exporter - INFO - ✅ Model reloaded successfully
```

### 2. 检查特征维度变化
```bash
# 查看训练前的配置
curl http://localhost:8080/info | grep input_dim
# 输出：input_dim: 5

# 修改配置，添加 minute 特征
# 重新训练

# 触发热加载
curl -X POST http://localhost:8080/reload

# 再次查看配置
curl http://localhost:8080/info | grep input_dim
# 输出：input_dim: 7  ← 已更新
```

### 3. 观察预测效果
```bash
# 查看预测日志
tail -f logs/exporter_*.log | grep "Prediction:"
```

热加载前：
```
Prediction: CPU=83.920, Pred=4.313, Score=4.5, Alert=False
```

热加载后（新模型包含 minute 特征）：
```
Prediction: CPU=83.920, Pred=80.123, Score=0.8, Alert=False  ✅
```

---

## ⚠️ 注意事项

### 1. 热加载失败时会保留旧模型
如果新模型加载失败（文件损坏、维度不匹配等），**服务会继续使用旧模型**，不会崩溃。

### 2. 热加载期间的预测请求
热加载通常在 **1-2 秒**内完成。在此期间：
- ✅ `/metrics` 端点仍然可用（返回旧模型的预测）
- ⚠️ 可能有 1-2 次预测使用旧模型

### 3. 必须同时更新模型和基线
训练新模型后，**必须同时更新基线**，否则：
- 新模型 + 旧基线 = 不匹配的 μ/σ
- 告警阈值会不准确

**推荐**：使用 `scripts/train_and_reload.sh` 自动处理。

### 4. 配置文件修改也需要热加载
如果修改了 `config/scenarios/phase1.yaml`（如增加 time_features），需要：
1. 重新训练模型
2. 热加载

---

## 🆚 热加载 vs 重启服务

| 对比项 | 热加载 | 重启服务 |
|--------|--------|---------|
| **停机时间** | 0 秒（无中断）✅ | 5-10 秒（有中断）❌ |
| **Prometheus 数据** | 无缺失 ✅ | 可能缺失几个点 ⚠️ |
| **操作复杂度** | 一条命令 ✅ | 需要找到进程 kill 再启动 ⚠️ |
| **日志连续性** | 连续 ✅ | 新文件，需要查找 ⚠️ |
| **失败影响** | 保留旧模型 ✅ | 服务停止 ❌ |

**结论**：热加载在所有方面都优于重启服务。

---

## 📊 使用场景

### 场景 1：每天定时重新训练
```bash
# 添加到 crontab
0 2 * * * cd /path/to/ai_db_anomaly && bash scripts/train_and_reload.sh >> logs/auto_retrain.log 2>&1
```

### 场景 2：检测到数据漂移后重新训练
```python
# 监控脚本
if detect_data_drift():
    subprocess.run(["bash", "scripts/train_and_reload.sh"])
```

### 场景 3：配置调优实验
```bash
# 实验不同配置
vim config/scenarios/phase1.yaml  # 修改 window_length 或 time_features
bash scripts/safe_retrain.sh
curl -X POST http://localhost:8080/reload
# 观察预测效果
```

---

## 🔧 故障排查

### 问题 1：热加载失败
```bash
curl -X POST http://localhost:8080/reload
# {"status": "error", "message": "..."}
```

**检查**：
1. 确认模型文件存在：`ls -lh model/phase1_lstm_cpu.pt`
2. 查看服务日志：`tail -f logs/exporter_*.log`
3. 确认训练成功完成

### 问题 2：服务未运行
```bash
curl http://localhost:8080/health
# curl: (7) Failed to connect
```

**解决**：
```bash
# 启动服务
python3 -m online.phase1_single_metric.exporter &

# 检查端口
netstat -tlnp | grep 8080
```

### 问题 3：维度不匹配
```
RuntimeError: size mismatch for fc.weight: copying a param with shape torch.Size([1, 64]) from checkpoint, the shape in current model is torch.Size([1, 128])
```

**原因**：配置修改了特征维度，但模型结构没变。

**解决**：
1. 确认配置正确
2. 删除旧模型：`rm model/phase1_lstm_cpu.pt`
3. 重新训练：`bash scripts/safe_retrain.sh`
4. 热加载：`curl -X POST http://localhost:8080/reload`

---

## 📚 API 参考

### POST /reload
**功能**：热加载模型、scaler 和基线

**请求**：
```bash
curl -X POST http://localhost:8080/reload
```

**响应**：
```json
{
  "status": "success|error",
  "message": "描述信息",
  "timestamp": "ISO 格式时间戳"
}
```

### GET /info
**功能**：查看当前模型配置

**请求**：
```bash
curl http://localhost:8080/info
```

**响应**：
```json
{
  "status": "success",
  "config": {
    "instance_id": "实例ID",
    "metric": "指标名称",
    "window_length": 120,
    "time_features": ["hour", "dow", "minute"],
    "input_dim": 7,
    "model_path": "模型文件路径",
    "baseline_path": "基线文件路径"
  }
}
```

---

## ✅ 总结

**热加载功能让您可以**：
1. ✅ 无需重启服务即可更新模型
2. ✅ 0 停机时间，不中断监控
3. ✅ 安全失败（失败时保留旧模型）
4. ✅ 一键完成训练+加载

**推荐工作流**：
```bash
# 1. 修改配置（如果需要）
vim config/scenarios/phase1.yaml

# 2. 一键训练并热加载
bash scripts/train_and_reload.sh

# 3. 验证效果
curl http://localhost:8080/info
tail -f logs/exporter_*.log | grep "Prediction:"
```

完成！🎉
