# 环境变量配置指南

## 🎯 概述

为了保护敏感信息（如 Prometheus 地址、实例 ID 等），系统支持通过 `.env` 文件管理配置。

**优势：**
- ✅ 敏感信息不会被提交到 Git
- ✅ 不同环境（开发/测试/生产）可以使用不同的配置
- ✅ 配置集中管理，易于维护

---

## 📁 相关文件

| 文件 | 用途 | 是否提交 Git |
|------|------|-------------|
| `.env.example` | 配置模板（示例） | ✅ 提交 |
| `.env` | 实际配置（包含敏感信息） | ❌ 不提交 |
| `.gitignore` | 忽略 `.env` 文件 | ✅ 提交 |
| `config/settings.yaml` | 通用配置（支持环境变量） | ✅ 提交 |
| `config/scenarios/phase1.yaml` | 场景配置（支持环境变量） | ✅ 提交 |

---

## 🚀 快速开始

### 1. 复制模板文件

```bash
cd /path/to/ai_db_anomaly
cp .env.example .env
```

### 2. 编辑 .env 文件

```bash
vim .env
```

填入实际值：

```bash
# ===== Prometheus 配置 =====
PROMETHEUS_URL=https://your-prometheus-server.com

# ===== Phase 1: 单实例单指标配置 =====
PHASE1_INSTANCE_ID=cdb-xxxxxxxx
PHASE1_METRIC_NAME=cdb_cpu_use_rate

# ===== 告警配置 =====
ALERT_SCORE_THRESHOLD=3.0
ALERT_CPU_THRESHOLD=0.7
```

### 3. 运行程序

程序会自动加载 `.env` 文件：

```bash
# 训练模型
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 启动在线服务
python3 -m online.phase1_single_metric.exporter
```

---

## 🔧 配置项说明

### Prometheus 配置

```bash
# Prometheus 服务器地址（必填）
PROMETHEUS_URL=https://prometheus-base.xiaoe-tools.com
```

**可选：认证配置**

如果 Prometheus 需要认证：

```bash
# Basic Auth
PROMETHEUS_AUTH_TYPE=basic
PROMETHEUS_USERNAME=your_username
PROMETHEUS_PASSWORD=your_password

# 或使用 Bearer Token
PROMETHEUS_AUTH_TYPE=bearer
PROMETHEUS_TOKEN=your_token
```

### Phase 1 配置

```bash
# MySQL 实例 ID（必填）
PHASE1_INSTANCE_ID=cdb-6gkk27fm

# 监控指标名称（必填）
PHASE1_METRIC_NAME=cdb_cpu_use_rate
```

### 告警配置

```bash
# 异常评分阈值（默认 3.0，即 3σ）
ALERT_SCORE_THRESHOLD=3.0

# CPU 硬阈值（默认 0.7，即 70%）
ALERT_CPU_THRESHOLD=0.7
```

**调优建议：**
- 告警太多：增大 `ALERT_SCORE_THRESHOLD` 到 3.5 或 4.0
- 告警太少：减小 `ALERT_SCORE_THRESHOLD` 到 2.5 或 2.0

---

## 📝 环境变量语法

### 在 YAML 配置文件中使用

**语法：** `${VAR_NAME:default_value}`

- `${VAR_NAME}` - 必须存在，否则报错
- `${VAR_NAME:default}` - 如果不存在则使用默认值

**示例：**

```yaml
# config/settings.yaml
prometheus:
  url: "${PROMETHEUS_URL:https://default-server.com}"

# 如果 PROMETHEUS_URL 环境变量存在，使用其值
# 否则使用 https://default-server.com
```

### 支持的配置文件

**settings.yaml:**
```yaml
prometheus:
  url: "${PROMETHEUS_URL:https://prometheus-base.xiaoe-tools.com}"

alert:
  score_threshold: ${ALERT_SCORE_THRESHOLD:3.0}
  cpu_threshold: ${ALERT_CPU_THRESHOLD:0.7}
```

**phase1.yaml:**
```yaml
instance:
  id: "${PHASE1_INSTANCE_ID:cdb-6gkk27fm}"

metric:
  name: "${PHASE1_METRIC_NAME:cdb_cpu_use_rate}"
```

---

## 🔒 安全最佳实践

### 1. 不要提交 .env 到 Git

`.env` 已经在 `.gitignore` 中，确保不会被意外提交：

```bash
# 检查 Git 状态
git status

# 确保 .env 不在列表中
# 如果出现，立即从缓存移除：
git rm --cached .env
```

### 2. 使用不同环境的配置

**开发环境：**
```bash
cp .env.example .env.development
# 编辑 .env.development

# 使用时复制
cp .env.development .env
```

**生产环境：**
```bash
cp .env.example .env.production
# 编辑 .env.production

# 使用时复制
cp .env.production .env
```

### 3. 定期更新密钥

如果 Prometheus 的认证信息变更：

```bash
# 更新 .env
vim .env

# 重启服务（会自动加载新配置）
curl -X POST http://localhost:8080/reload
```

---

## 🐛 故障排查

### 问题 1: "Environment variable 'XXX' is required but not set"

**原因：** 环境变量未设置且没有默认值

**解决：**
1. 检查 `.env` 文件是否存在
2. 检查变量名是否拼写正确
3. 确保 `.env` 文件在项目根目录

```bash
# 查看当前环境变量
cat .env

# 手动测试
export PROMETHEUS_URL="https://test.com"
python3 -m offline.phase1_single_metric.train_lstm_cpu
```

### 问题 2: 配置未生效

**原因：** `.env` 文件位置不对或格式错误

**解决：**
```bash
# 确保在项目根目录
cd /root/studio/ai_db_anomaly
ls -la .env

# 检查格式（每行格式：KEY=VALUE）
cat .env

# 不要有空格在等号两边（错误）
# PROMETHEUS_URL = https://...  ❌

# 正确格式
# PROMETHEUS_URL=https://...  ✅
```

### 问题 3: Python 找不到配置加载模块

**原因：** 运行目录不对

**解决：**
```bash
# 确保在项目根目录运行
cd /root/studio/ai_db_anomaly

# 使用模块方式运行（推荐）
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 不要直接运行脚本
# python3 offline/phase1_single_metric/train_lstm_cpu.py  ❌
```

---

## 🧪 测试配置

创建测试脚本验证环境变量加载：

```python
# test_env.py
from offline.core.config_loader import load_settings, load_scenario

# 加载配置
settings = load_settings()
scenario = load_scenario()

# 打印关键配置
print("Prometheus URL:", settings["prometheus"]["url"])
print("Instance ID:", scenario["instance"]["id"])
print("Metric Name:", scenario["metric"]["name"])
print("Alert Score Threshold:", settings["alert"]["score_threshold"])
```

运行测试：
```bash
python3 test_env.py
```

**预期输出：**
```
Prometheus URL: https://prometheus-base.xiaoe-tools.com
Instance ID: cdb-6gkk27fm
Metric Name: cdb_cpu_use_rate
Alert Score Threshold: 3.0
```

---

## 📚 进阶用法

### 在代码中使用配置加载器

**旧方式（不推荐）：**
```python
import yaml

with open("config/settings.yaml") as f:
    settings = yaml.safe_load(f)
```

**新方式（推荐）：**
```python
from offline.core.config_loader import load_settings, load_scenario

# 自动加载 .env 并替换环境变量
settings = load_settings()
scenario = load_scenario()
```

### 自定义环境变量

您可以添加自己的环境变量：

**.env:**
```bash
# 自定义配置
MY_CUSTOM_THRESHOLD=5.0
MY_EMAIL=alert@example.com
```

**config/settings.yaml:**
```yaml
alert:
  score_threshold: ${MY_CUSTOM_THRESHOLD:3.0}
  email: "${MY_EMAIL:noreply@example.com}"
```

---

## ✅ 总结

**使用环境变量的好处：**
1. ✅ 敏感信息不泄露到 Git
2. ✅ 多环境配置管理方便
3. ✅ 修改配置不需要改代码

**关键步骤：**
1. 复制 `.env.example` 为 `.env`
2. 编辑 `.env` 填入实际值
3. 运行程序自动加载配置
4. 确保 `.env` 不提交到 Git

**配置文件位置：**
- `.env` - 实际配置（不提交）
- `.env.example` - 模板（提交）
- `config/settings.yaml` - 通用配置
- `config/scenarios/phase1.yaml` - 场景配置
