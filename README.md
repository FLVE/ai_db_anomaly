
# ai-db-anomaly
**AI Database Anomaly Detection（LSTM + Bucket Baseline）**  
支持 MySQL / Redis / MongoDB / Doris 等数据库指标的预测与异常检测。

本项目采用分阶段演进方式，从单实例单指标开始，逐步扩展到多指标、多实例、跨数据库类型。

---

# 📌 1. 项目简介

本项目构建一个 **数据库监控指标的 AI 异常检测系统**，核心能力包括：

- 使用 **LSTM** 对指标进行下一分钟预测
- 使用 **按 (hour,dow) 分桶的残差基线** 判断异常
- 使用 **score = |residual - μ| / σ** 实现自适应告警
- 输出 **Prometheus /metrics**，供 Grafana 与 Alertmanager 使用
- 支持多实例、多指标、多数据库类型扩展

训练（offline）与在线推理（online）彻底分离，保证线上稳定性。

> 📖 **详细使用指南**: 请查看 [USAGE.md](./USAGE.md) 获取完整的安装、配置和使用说明。

---

# 📌 2. 分阶段能力

| 阶段 | 描述 | 示例 |
|------|------|-------|
| **Phase 1** | 单实例 + 单指标 | MySQL 某实例 CPU |
| **Phase 2** | 单实例 + 多指标 | CPU + QPS + 连接数 |
| **Phase 3** | 多实例 + 多指标（同 DB 类型） | 多台 MySQL |
| **Phase 4** | 多数据库类型 + 多实例 + 多指标 | MySQL + Redis + … |

> Phase 1 会完整实现；Phase 2/3/4 预留结构并可渐进扩展。

---

# 📌 3. 项目结构

```
ai-db-anomaly/
├── CLAUDE.md                     # 完整规范（精简版）
├── README.md                     # 当前文档
├── config/
│   ├── settings.yaml             # 全局配置（Paths、Prometheus、阈值）
│   └── scenarios/
│       ├── phase1.yaml
│       ├── phase2.yaml
│       ├── phase3.yaml
│       └── phase4.yaml
├── offline/                      # 训练 & 基线构建
│   ├── core/
│   │   ├── data_loader.py
│   │   ├── features.py
│   │   └── model_lstm.py
│   ├── phase1_single_metric/
│   │   ├── train_lstm_cpu.py
│   │   └── build_baseline_bucket.py
│   ├── phase2_multi_metric/
│   ├── phase3_multi_instance/
│   └── phase4_multi_db/
├── online/                       # 在线预测服务
│   ├── core/
│   │   ├── predictor.py
│   │   ├── bucket_loader.py
│   │   └── scoring.py
│   ├── phase1_single_metric/exporter.py
│   └── phase2/phase3/phase4 ...
├── model/
│   └── phaseX_*.pt               # 各阶段模型文件
├── baseline/
│   └── phaseX_bucket_mu_sigma.json
└── scripts/
    ├── run_phase1_offline.sh
    ├── run_phase1_online.sh
    └── run_phaseX_*.sh
```

---

# 📌 4. 安装依赖

```bash
pip install -r requirements.txt
```

核心依赖：

- numpy  
- pandas  
- torch  
- requests  
- pyyaml  
- prometheus-client  
- flask  
- fastapi（任选）

---

# 📌 5. 配置文件

示例：`config/settings.yaml`

```yaml
prometheus:
  url: "http://127.0.0.1:9090"

model:
  phase1_path: "model/phase1_lstm_cpu.pt"

baseline:
  phase1_path: "baseline/phase1_bucket_mu_sigma.json"

alert:
  score_threshold: 3.0
  cpu_threshold: 0.7
```

---

# 📌 6. Phase 1 使用方法（完整可跑）

## 6.1 离线训练模型

```bash
bash scripts/run_phase1_offline.sh
```

脚本等价于执行：

```bash
python offline/phase1_single_metric/train_lstm_cpu.py
python offline/phase1_single_metric/build_baseline_bucket.py
```

生成：

- `model/phase1_lstm_cpu.pt`
- `baseline/phase1_bucket_mu_sigma.json`

---

## 6.2 启动在线推理服务（Prometheus exporter）

```bash
bash scripts/run_phase1_online.sh
```

访问：

```
http://localhost:8080/metrics
```

可以看到：

```
db_ai_cpu_pred{instanceid="cdb-xxx"} 0.63
db_ai_cpu_score{instanceid="cdb-xxx"} 4.21
```

---

# 📌 7. Prometheus 配置采集

```yaml
scrape_configs:
- job_name: "ai-db-anomaly"
  static_configs:
  - targets: ["localhost:8080"]
```

---

# 📌 8. Grafana 使用建议

可直接绘制：

- CPU 实际值 vs 预测值
- score 曲线
- residual 曲线
- 告警标注

---

# 📌 9. Alertmanager 告警规则

```yaml
- alert: AIHighCPU
  expr: db_ai_cpu_score > 3 and cdb_cpu_use_rate > 0.7
  for: 5m
```

---

# 📌 10. 进阶扩展

| 阶段 | 怎么扩展？ |
|------|------------|
| Phase 2 | 修改特征工程，支持多指标输入 |
| Phase 3 | 多实例数据混合训练；metrics 增加 instanceid |
| Phase 4 | 增加 db_type，支持多种数据库指标 |

所有扩展均通过增加配置 + 扩展脚本完成，不影响 Phase1 已跑通的代码。

---

# 📌 11. 常见问题

### Q：每次重启需要重新训练吗？  
不需要。模型与基线文件持久化在 `model/` 和 `baseline/` 下。

### Q：为什么要用时间桶 μ/σ？  
解决“每天/每周固定时间点的正常波峰不应该告警”。

### Q：是否可以改成 Transformer？  
可以，模型层完全可替换，系统结构不变。

---

# 📌 12. License  
Internal / Private Use
