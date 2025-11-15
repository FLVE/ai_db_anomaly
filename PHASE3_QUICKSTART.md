# Phase 3 快速开始

## ⚡ 5分钟快速上手多实例训练

### 步骤1：添加实例（30秒）

编辑 `config/scenarios/phase3.yaml`：

```yaml
instances:
  - id: "cdb-6gkk27fm"        # 替换为你的实例ID
    description: "主库"
  # - id: "cdb-xxxxxxxx"       # 取消注释并添加更多实例
  #   description: "从库1"
```

**提示**：开始只配置1个实例测试，确认可用后再添加更多。

---

### 步骤2：运行离线训练（约3-5分钟）

```bash
cd /root/studio/ai_db_anomaly
bash scripts/run_phase3_offline.sh
```

**期望输出**：
```
[1/2] 训练多实例共享LSTM模型...
  正在加载实例 cdb-6gkk27fm 的数据...
  实例 cdb-6gkk27fm: 加载 20160 条原始数据
  合并后总数据量: 20160 条
  Epoch 20/20: Train Loss = 0.001234, Val Loss = 0.001456
  ✅ 模型训练完成

[2/2] 构建多实例残差基线...
  创建 168 个 (instance|hour-dow) 桶
  ✅ 基线构建完成
```

**生成文件**：
- `model/phase3_lstm_cpu.pt`
- `baseline/phase3_bucket_mu_sigma.json`

---

### 步骤3：启动在线服务（立即）

```bash
bash scripts/run_phase3_online.sh
```

**期望输出**：
```
✅ 模型文件: model/phase3_lstm_cpu.pt
✅ 基线文件: baseline/phase3_bucket_mu_sigma.json

监控实例:
  - cdb-6gkk27fm

Exporter 监听端口: 8080
访问 http://localhost:8080/metrics 查看指标
```

---

### 步骤4：验证指标（10秒）

```bash
curl -s http://localhost:8080/metrics | grep db_ai_cpu
```

**期望输出**：
```
db_ai_cpu_actual{instanceid="cdb-6gkk27fm"} 0.19
db_ai_cpu_pred{instanceid="cdb-6gkk27fm"} 0.18
db_ai_cpu_score{instanceid="cdb-6gkk27fm"} 0.45
db_ai_cpu_alert{instanceid="cdb-6gkk27fm"} 0.0
db_ai_cpu_residual{instanceid="cdb-6gkk27fm"} 0.01
```

---

## ✅ 成功标志

- ✅ 训练完成且验证损失 < 0.01
- ✅ 基线桶数 > 100（per_instance 策略）
- ✅ /metrics 返回所有实例的指标
- ✅ alert = 0（正常情况下）

---

## 🚀 添加第2个实例

### 1. 编辑配置

```yaml
instances:
  - id: "cdb-6gkk27fm"
    description: "主库"
  - id: "cdb-xxxxxxxx"        # ← 添加第2个实例
    description: "从库1"
```

### 2. 重新训练

```bash
bash scripts/run_phase3_offline.sh
```

### 3. 重启服务

```bash
# 停止旧服务（Ctrl+C），然后：
bash scripts/run_phase3_online.sh
```

### 4. 验证两个实例

```bash
curl -s http://localhost:8080/metrics | grep instanceid
```

应看到两个实例的指标：
```
db_ai_cpu_actual{instanceid="cdb-6gkk27fm"} ...
db_ai_cpu_actual{instanceid="cdb-xxxxxxxx"} ...
```

---

## 🔧 基线策略选择

### 默认：per_instance（推荐）

```yaml
baseline:
  strategy: "per_instance"
```

**适用**：实例负载模式不同（如主从、不同业务）

---

### 可选：global（数据不足时）

```yaml
baseline:
  strategy: "global"
```

**适用**：
- 实例数据量不足（< 7天）
- 实例负载模式高度相似（如只读副本集群）

---

## 📊 Grafana 快速配置

### 1. 添加数据源

- Type: Prometheus
- URL: http://localhost:9090

### 2. 创建面板

**查询1（实际CPU）**：
```
db_ai_cpu_actual
```

**查询2（预测CPU）**：
```
db_ai_cpu_pred
```

**Legend**: `{{instanceid}} - {{__name__}}`

---

## ⚠️ 常见问题快速修复

### 问题1：训练时报 "未获取到数据"

**检查**：
```bash
# 测试 Prometheus 连接
python3 test_prometheus.py
```

**修复**：确认实例ID与Prometheus中的 `instanceid` 标签一致

---

### 问题2：基线桶数太少（< 50）

**原因**：训练数据天数不足

**修复**：增加天数
```yaml
train:
  days: 21  # 从14天增加到21天
baseline:
  days: 21
```

---

### 问题3：在线服务启动失败

**检查模型和基线**：
```bash
ls -lh model/phase3_lstm_cpu.pt
ls -lh baseline/phase3_bucket_mu_sigma.json
```

**修复**：确保离线流程已成功运行

---

## 🎓 下一步

1. ✅ **单实例验证**：确保1个实例工作正常
2. ✅ **添加更多实例**：逐步扩展到3-5个实例
3. ✅ **配置 Grafana**：创建可视化仪表板
4. ✅ **配置告警**：接入 Alertmanager

---

## 📞 获取帮助

- 查看完整文档：`PHASE3_GUIDE.md`
- 查看配置说明：`config/scenarios/phase3.yaml`
- 查看日志：在线服务终端输出
