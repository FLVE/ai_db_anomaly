# 环境变量配置修复完成

## ❌ 问题现象

```
ERROR - Failed to query Prometheus: No connection adapters were found for
'${PROMETHEUS_URL:http://127.0.0.1:9090}/api/v1/query_range'
```

**原因：** 代码中使用了 `yaml.safe_load()` 直接加载配置文件，没有替换环境变量占位符。

---

## ✅ 已修复的文件

### 1. online/core/predictor.py

**修改前：**
```python
import yaml

def _load_config(self):
    with open(self.settings_path, "r") as f:
        self.settings = yaml.safe_load(f)  # 不支持环境变量
    with open(self.scenario_path, "r") as f:
        self.scenario = yaml.safe_load(f)
```

**修改后：**
```python
from offline.core.config_loader import load_yaml_with_env

def _load_config(self):
    """加载配置文件（支持环境变量替换）"""
    self.settings = load_yaml_with_env(self.settings_path)
    self.scenario = load_yaml_with_env(self.scenario_path)
```

### 2. offline/phase1_single_metric/train_lstm_cpu.py

**修改：**
- 移除 `import yaml`
- 添加 `from offline.core.config_loader import load_yaml_with_env`
- 修改 `load_config()` 函数使用 `load_yaml_with_env()`

### 3. offline/phase1_single_metric/build_baseline_bucket.py

**修改：** 同上

---

## 🧪 验证测试

```bash
python3 test_env_config.py
```

**结果：**
```
✅ settings.yaml 加载成功
✅ phase1.yaml 加载成功

✓ Prometheus URL: https://prometheus-base.xiaoe-tools.com
✓ Instance ID: cdb-6gkk27fm
✓ Metric Name: cdb_cpu_use_rate

🎉 所有测试通过！
```

---

## 📝 现在如何使用

### 1. 确保 .env 文件存在

```bash
# 检查
ls .env

# 如果不存在，从模板复制
cp .env.example .env
vim .env
```

### 2. 直接运行程序

环境变量会自动加载并替换：

```bash
# 训练模型
python3 -m offline.phase1_single_metric.train_lstm_cpu

# 构建基线
python3 -m offline.phase1_single_metric.build_baseline_bucket

# 启动在线服务
python3 -m online.phase1_single_metric.exporter
```

### 3. 验证配置正确性

```bash
# 方式 1：运行测试脚本
python3 test_env_config.py

# 方式 2：手动测试
python3 -c "
from offline.core.config_loader import load_settings
settings = load_settings()
print('Prometheus URL:', settings['prometheus']['url'])
"
```

---

## 🔧 仍需修改的文件（可选）

以下文件也使用了 `yaml.safe_load()`，如果要使用需要修改：

- `offline/phase1_single_metric/debug_plot_cpu_pred.py`
- `online/phase3_multi_instance/exporter.py`
- `offline/phase3_multi_instance/*.py`

**修改方法相同：**
1. 移除 `import yaml`
2. 添加 `from offline.core.config_loader import load_yaml_with_env`
3. 将 `yaml.safe_load(f)` 替换为 `load_yaml_with_env(path)`

---

## ✅ 修复总结

**问题：** 环境变量占位符 `${...}` 没有被替换

**解决：**
1. ✅ 创建 `config_loader.py` 提供环境变量替换功能
2. ✅ 修改核心模块使用 `load_yaml_with_env()`
3. ✅ 测试通过

**影响范围：**
- ✅ 在线推理服务 (online/core/predictor.py)
- ✅ 训练脚本 (train_lstm_cpu.py)
- ✅ 基线构建 (build_baseline_bucket.py)

**验证方式：**
```bash
python3 test_env_config.py  # 配置加载测试
python3 -m online.phase1_single_metric.exporter  # 在线服务测试
```

所有修复已完成！环境变量现在可以正常工作了！🎉
