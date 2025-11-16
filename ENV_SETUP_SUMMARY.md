# 环境变量配置完成总结

## ✅ 已完成的工作

### 1. 创建的文件

| 文件 | 说明 | Git 状态 |
|------|------|---------|
| `.env.example` | 环境变量模板（示例） | ✅ 应提交 |
| `.env` | 实际配置（包含敏感信息） | ❌ 不提交 |
| `.gitignore` | 已更新，忽略 `.env` | ✅ 应提交 |
| `offline/core/config_loader.py` | 配置加载工具 | ✅ 应提交 |
| `test_env_config.py` | 测试脚本 | ✅ 应提交 |
| `ENV_CONFIG_GUIDE.md` | 使用指南 | ✅ 应提交 |

### 2. 修改的文件

| 文件 | 修改内容 |
|------|---------|
| `config/settings.yaml` | 添加环境变量支持 `${PROMETHEUS_URL:...}` |
| `config/scenarios/phase1.yaml` | 添加环境变量支持 `${PHASE1_INSTANCE_ID:...}` |
| `.gitignore` | 添加 `.env` 到忽略列表 |

---

## 🎯 支持的环境变量

### Prometheus 配置

```bash
PROMETHEUS_URL=https://your-prometheus-server.com

# 可选：认证
PROMETHEUS_AUTH_TYPE=basic
PROMETHEUS_USERNAME=your_username
PROMETHEUS_PASSWORD=your_password
# 或
PROMETHEUS_AUTH_TYPE=bearer
PROMETHEUS_TOKEN=your_token
```

### Phase 1 配置

```bash
PHASE1_INSTANCE_ID=cdb-xxxxxxxx
PHASE1_METRIC_NAME=cdb_cpu_use_rate
```

### 告警配置

```bash
ALERT_SCORE_THRESHOLD=3.0
ALERT_CPU_THRESHOLD=0.7
```

---

## 🚀 如何使用

### 方式 1：使用 .env 文件（推荐）

```bash
# 1. 复制模板
cp .env.example .env

# 2. 编辑填入实际值
vim .env

# 3. 直接运行（自动加载 .env）
python3 -m offline.phase1_single_metric.train_lstm_cpu
python3 -m online.phase1_single_metric.exporter
```

### 方式 2：使用系统环境变量

```bash
# 临时设置
export PROMETHEUS_URL="https://your-server.com"
export PHASE1_INSTANCE_ID="cdb-xxxxxxxx"

# 运行程序
python3 -m offline.phase1_single_metric.train_lstm_cpu
```

### 方式 3：直接在命令行传递

```bash
PROMETHEUS_URL="https://..." PHASE1_INSTANCE_ID="cdb-xxx" \
python3 -m offline.phase1_single_metric.train_lstm_cpu
```

---

## 🔧 配置语法

### 在 YAML 中的用法

```yaml
# 语法：${变量名:默认值}

# 示例 1：必需的环境变量（无默认值，未设置会报错）
url: "${PROMETHEUS_URL}"

# 示例 2：可选的环境变量（有默认值）
url: "${PROMETHEUS_URL:https://localhost:9090}"

# 示例 3：数值类型
score_threshold: ${ALERT_SCORE_THRESHOLD:3.0}
```

### 替换规则

- 如果环境变量存在 → 使用环境变量的值
- 如果环境变量不存在且有默认值 → 使用默认值
- 如果环境变量不存在且无默认值 → 报错

---

## ✅ 验证配置

运行测试脚本：

```bash
python3 test_env_config.py
```

**预期输出：**
```
🧪 测试环境变量配置加载
✅ settings.yaml 加载成功
✅ phase1.yaml 加载成功

📊 配置内容验证
✓ Prometheus URL: https://prometheus-base.xiaoe-tools.com
✓ Instance ID: cdb-6gkk27fm
✓ Metric Name: cdb_cpu_use_rate
✓ Alert Score Threshold: 3.0 (type: float)
✓ Alert CPU Threshold: 0.7 (type: float)

🎉 所有测试通过！
```

---

## 🔒 安全提示

### ✅ 正确做法

1. `.env` 已在 `.gitignore` 中，不会被提交
2. 提交 `.env.example` 作为模板
3. 团队成员各自创建自己的 `.env`
4. 生产环境使用独立的 `.env` 配置

### ❌ 错误做法

1. 不要提交 `.env` 到 Git
2. 不要在代码中硬编码敏感信息
3. 不要在公共文档中暴露真实的 Prometheus 地址

### 检查 Git 状态

```bash
# 确认 .env 不在提交列表中
git status

# 如果 .env 出现，立即移除
git rm --cached .env
```

---

## 📚 代码集成

### 在脚本中使用

**旧方式（不推荐）：**
```python
import yaml

with open("config/settings.yaml") as f:
    settings = yaml.safe_load(f)
# 不支持环境变量替换
```

**新方式（推荐）：**
```python
from offline.core.config_loader import load_settings, load_scenario

# 自动加载 .env 并替换环境变量
settings = load_settings()
scenario = load_scenario()

# 使用配置
prom_url = settings["prometheus"]["url"]
instance_id = scenario["instance"]["id"]
```

### 配置加载器 API

```python
from offline.core.config_loader import (
    load_dotenv,           # 仅加载 .env 文件
    load_yaml_with_env,    # 加载 YAML 并替换环境变量
    load_settings,         # 加载 settings.yaml
    load_scenario,         # 加载 scenario YAML
    substitute_env_vars,   # 手动替换环境变量
)

# 示例 1：加载自定义 YAML
config = load_yaml_with_env("config/custom.yaml")

# 示例 2：手动替换
data = {
    "url": "${MY_URL:https://default.com}",
    "port": "${PORT:8080}"
}
result = substitute_env_vars(data)
```

---

## 🧪 故障排查

### 问题 1：找不到 .env 文件

**错误提示：** 使用了默认值，但期望使用 .env 中的值

**解决：**
```bash
# 检查文件是否存在
ls -la .env

# 确保在项目根目录
pwd
# 应该显示：/root/studio/ai_db_anomaly

# 如果不存在，复制模板
cp .env.example .env
vim .env
```

### 问题 2：环境变量未生效

**错误提示：** 配置中仍显示占位符 `${...}`

**可能原因：**
1. .env 文件格式错误
2. 没有使用 `config_loader` 加载

**解决：**
```bash
# 检查 .env 格式（不要有空格在=两边）
cat .env

# 正确：
PROMETHEUS_URL=https://...

# 错误：
PROMETHEUS_URL = https://...  ❌
```

### 问题 3："Environment variable 'XXX' is required but not set"

**错误提示：** 必需的环境变量未设置

**解决：**
```bash
# 方式 1：在 .env 中添加
echo "XXX=value" >> .env

# 方式 2：临时设置
export XXX=value

# 方式 3：修改 YAML 添加默认值
# 将 ${XXX} 改为 ${XXX:default_value}
```

---

## 📦 不同环境的配置管理

### 开发环境

```bash
# .env.development
PROMETHEUS_URL=http://localhost:9090
PHASE1_INSTANCE_ID=cdb-dev-001
ALERT_SCORE_THRESHOLD=2.0  # 开发时更敏感
```

### 测试环境

```bash
# .env.testing
PROMETHEUS_URL=https://prometheus-test.company.com
PHASE1_INSTANCE_ID=cdb-test-001
ALERT_SCORE_THRESHOLD=2.5
```

### 生产环境

```bash
# .env.production
PROMETHEUS_URL=https://prometheus.company.com
PHASE1_INSTANCE_ID=cdb-prod-001
ALERT_SCORE_THRESHOLD=3.0  # 生产环境保守
```

### 切换环境

```bash
# 切换到测试环境
cp .env.testing .env

# 切换到生产环境
cp .env.production .env

# 或使用环境变量覆盖
ENV_FILE=.env.production python3 -m online.phase1_single_metric.exporter
```

---

## 📝 总结

### 优势

1. ✅ **安全性**：敏感信息不提交到 Git
2. ✅ **灵活性**：不同环境使用不同配置
3. ✅ **易维护**：集中管理配置
4. ✅ **兼容性**：支持默认值，向后兼容

### 使用流程

```bash
# 1. 初次设置
cp .env.example .env
vim .env  # 填入实际值

# 2. 测试配置
python3 test_env_config.py

# 3. 正常使用
python3 -m offline.phase1_single_metric.train_lstm_cpu
python3 -m online.phase1_single_metric.exporter

# 4. 更新配置后无需重启训练，服务支持热加载
curl -X POST http://localhost:8080/reload
```

### 关键文件

- **不提交**: `.env`
- **必须提交**: `.env.example`, `config_loader.py`, 更新后的 YAML 文件

所有环境变量配置已完成并测试通过！🎉
