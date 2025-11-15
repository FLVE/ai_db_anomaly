"""
检查当前配置
"""

import yaml

print("=" * 60)
print("📋 当前配置检查")
print("=" * 60)
print()

# 读取配置
with open("config/settings.yaml", "r") as f:
    settings = yaml.safe_load(f)

with open("config/scenarios/phase1.yaml", "r") as f:
    scenario = yaml.safe_load(f)

# 显示关键配置
print("🎯 实例配置:")
print(f"   实例ID: {scenario['instance']['id']}")
print(f"   指标: {scenario['metric']['name']}")
print()

print("⏱️  序列与特征配置:")
window_length = scenario.get("sequence", {}).get("window_length", 60)
time_features = scenario.get("features", {}).get("time_features", ["hour", "dow"])
print(f"   窗口长度: {window_length} 分钟")
print(f"   时间特征: {time_features}")
print()

print("📚 训练配置:")
train_days = scenario.get("train", {}).get("days", 14)
train_epochs = scenario.get("train", {}).get("epochs", 20)
print(f"   训练数据天数: {train_days} 天")
print(f"   训练轮数: {train_epochs}")
print()

print("🧮 计算:")
# 假设每分钟1个数据点
total_minutes = train_days * 24 * 60
total_samples = total_minutes - window_length
print(f"   预计数据点数: ~{total_minutes:,} 个（{train_days}天 × 24小时 × 60分钟）")
print(f"   预计训练样本数: ~{total_samples:,} 个")
print(f"   每个样本形状: (1, {window_length}, {1 + len(time_features) * 2})")
print(f"                    ↑   ↑        ↑")
print(f"                  batch 窗口    特征维度")
print()

print("📝 说明:")
print(f"   - 从 Prometheus 拉取最近 {train_days} 天的数据")
print(f"   - 每个训练样本包含连续 {window_length} 分钟的数据")
print(f"   - 使用滑动窗口，每次滑动1分钟")
print(f"   - 特征维度 = 1 (cpu) + {len(time_features)} 时间特征 × 2 (sin/cos)")
print()

print("=" * 60)
print("✅ 配置检查完成")
print("=" * 60)
