"""
诊断脚本：查看当前训练数据和模型的状态
"""

import yaml
import torch
import pandas as pd
from datetime import datetime, timedelta, timezone

from offline.core.data_loader import PrometheusClient, load_cpu_history
from offline.core.features import add_time_features
from offline.core.model_lstm import LSTMPredictor

def main():
    print("=== 数据和模型诊断 ===\n")

    # 加载配置
    with open("config/settings.yaml", "r") as f:
        settings = yaml.safe_load(f)
    with open("config/scenarios/phase1.yaml", "r") as f:
        scenario = yaml.safe_load(f)

    # 获取最近 7 天数据样本
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=7)

    print(f"获取数据范围: {start_time.date()} 到 {end_time.date()}")

    df = load_cpu_history(
        prom=prom,
        instanceid=scenario["instance"]["id"],
        metric=scenario["metric"]["name"],
        start=start_time.isoformat(),
        end=end_time.isoformat(),
        step="60s"
    )

    if df.empty:
        print("❌ 无法获取数据")
        return

    print(f"\n✅ 获取到 {len(df)} 条数据\n")

    # 分析 CPU 数据分布
    print("📊 CPU 数据统计：")
    print(f"   - 最小值: {df['cpu'].min():.2f}")
    print(f"   - 最大值: {df['cpu'].max():.2f}")
    print(f"   - 平均值: {df['cpu'].mean():.2f}")
    print(f"   - 中位数: {df['cpu'].median():.2f}")
    print(f"   - 标准差: {df['cpu'].std():.2f}")

    # 检查时间特征
    df = add_time_features(df)
    print(f"\n📊 时间特征统计：")
    print(f"   - hour_sin 范围: [{df['hour_sin'].min():.2f}, {df['hour_sin'].max():.2f}]")
    print(f"   - hour_cos 范围: [{df['hour_cos'].min():.2f}, {df['hour_cos'].max():.2f}]")
    print(f"   - dow_sin 范围: [{df['dow_sin'].min():.2f}, {df['dow_sin'].max():.2f}]")
    print(f"   - dow_cos 范围: [{df['dow_cos'].min():.2f}, {df['dow_cos'].max():.2f}]")

    # 加载模型并测试预测
    print(f"\n🤖 模型检查：")
    try:
        model = LSTMPredictor(input_dim=5)
        model.load_state_dict(torch.load("model/phase1_lstm_cpu.pt", map_location="cpu"))
        model.eval()

        # 构造一个测试样本（取最后60个点）
        if len(df) >= 60:
            test_sample = df.tail(60)[["cpu", "hour_sin", "hour_cos", "dow_sin", "dow_cos"]].values
            X_test = torch.tensor(test_sample, dtype=torch.float32).unsqueeze(0)

            with torch.no_grad():
                pred = model(X_test).item()

            actual = df.iloc[-1]["cpu"]
            print(f"   - 实际 CPU: {actual:.2f}")
            print(f"   - 预测 CPU: {pred:.2f}")
            print(f"   - 残差: {actual - pred:.2f}")
            print(f"   - 相对误差: {abs(actual - pred) / (actual + 1e-6) * 100:.1f}%")
        else:
            print("   - 数据不足，无法测试预测")

    except Exception as e:
        print(f"   ❌ 模型加载失败: {e}")

    print(f"\n⚠️  问题分析：")
    print(f"   如果 CPU 值范围很大（如 0-100），而时间特征在 [-1, 1]")
    print(f"   则特征尺度不一致，LSTM 难以训练")
    print(f"   建议：添加数据归一化（MinMaxScaler 或 StandardScaler）")

if __name__ == "__main__":
    main()
