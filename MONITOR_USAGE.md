# 实时监控工具使用指南

## 🎯 工具概览

提供两种实时监控方式查看 AI 异常检测结果：

### 1. 简单版本（Bash）
- 文件：`scripts/watch_metrics.sh`
- 特点：轻量、快速、基于 curl
- 刷新：每 2 秒
- 显示：当前指标 + 简单进度条

### 2. 高级版本（Python）
- 文件：`scripts/watch_metrics_live.py`
- 特点：趋势图、统计分析、历史追踪
- 刷新：每 2 秒
- 显示：实时值 + ASCII 趋势图 + 统计

---

## 📊 使用方法

### 方法一：交互式选择
```bash
bash scripts/demo_monitor.sh
```

### 方法二：直接运行简单版
```bash
bash scripts/watch_metrics.sh
```

### 方法三：直接运行高级版
```bash
python3 scripts/watch_metrics_live.py
```

---

## 🔍 显示内容

监控工具会实时显示以下指标：

| 指标 | 说明 | Prometheus 指标名 |
|------|------|------------------|
| 实际 CPU | 当前真实 CPU 使用率 | `db_ai_cpu_actual` |
| 预测 CPU | LSTM 预测的正常值 | `db_ai_cpu_pred` |
| 残差 | 实际值 - 预测值 | `db_ai_cpu_residual` |
| 异常评分 | 基于时间桶基线的 score | `db_ai_cpu_score` |
| 告警状态 | 0=正常, 1=告警 | `db_ai_cpu_alert` |

---

## 🚨 告警判定规则

系统同时满足两个条件时触发告警：

1. **异常评分** > 3.0（3σ 原则）
2. **实际 CPU** > 0.7（70% 阈值）

### 示例场景

#### ✅ 正常情况
```
实际CPU:  0.19
预测CPU:  0.18
残差:     +0.01
评分:     0.25
告警:     NORMAL
```

#### 🚨 异常告警
```
实际CPU:  86.38
预测CPU:  2.70
残差:     +83.68
评分:     4.62  ← 超过阈值 3.0
告警:     ALERTING
```

---

## ⌨️ 快捷操作

- **退出监控**：按 `Ctrl + C`
- **暂停刷新**：按 `Ctrl + Z`（后台），`fg` 恢复
- **查看历史**：监控工具不保存历史，需配置 Prometheus + Grafana

---

## 🔧 故障排查

### 问题：无法连接到 metrics 服务
```
❌ 无法获取指标数据
```

**解决方法**：
1. 检查在线服务是否运行：
   ```bash
   ps aux | grep exporter
   ```

2. 如未运行，启动服务：
   ```bash
   bash scripts/run_phase1_online.sh
   ```

3. 测试端点可访问性：
   ```bash
   curl http://localhost:8080/metrics
   ```

### 问题：数据显示异常或为空
- 检查 Prometheus 数据源是否正常
- 查看在线服务日志（终端输出）
- 确认模型和基线文件存在

---

## 📈 下一步：接入 Grafana

监控工具用于快速验证，生产环境建议：

1. 配置 Prometheus 抓取：
   ```yaml
   scrape_configs:
     - job_name: 'ai_anomaly'
       static_configs:
         - targets: ['localhost:8080']
   ```

2. 在 Grafana 创建仪表板：
   - 面板 1：实际 vs 预测 CPU（折线图）
   - 面板 2：异常评分（区域图）
   - 面板 3：告警状态（状态历史图）

3. 配置 Alertmanager 规则：
   ```yaml
   - alert: AICPUAnomaly
     expr: db_ai_cpu_alert{instanceid="cdb-6gkk27fm"} == 1
     for: 5m
     annotations:
       summary: "AI检测到CPU异常"
   ```
