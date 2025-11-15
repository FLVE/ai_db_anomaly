"""
周期性分析工具

分析 CPU 数据的周期性特征，帮助确定：
1. 主要周期（小时级、天级、周级）
2. 是否存在分钟级周期
3. 推荐的窗口长度
4. 推荐的时间特征
"""

import sys
import yaml
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime, timedelta, timezone
from scipy import signal
from scipy.fft import fft, fftfreq

sys.path.insert(0, '.')
from offline.core.data_loader import PrometheusClient, load_cpu_history


def analyze_autocorrelation(data: np.ndarray, max_lag: int = 1440) -> dict:
    """
    计算自相关函数，识别周期性

    Args:
        data: CPU 时间序列数据
        max_lag: 最大滞后（分钟）

    Returns:
        周期性分析结果
    """
    # 计算自相关
    autocorr = np.correlate(data - data.mean(), data - data.mean(), mode='full')
    autocorr = autocorr[len(autocorr)//2:]  # 只保留正半轴
    autocorr = autocorr / autocorr[0]  # 归一化

    # 限制最大滞后
    autocorr = autocorr[:min(max_lag, len(autocorr))]

    # 找峰值（周期性信号）
    peaks, properties = signal.find_peaks(
        autocorr,
        height=0.3,  # 相关系数 > 0.3
        distance=30   # 至少间隔 30 分钟
    )

    periods = []
    for peak in peaks[:5]:  # 只看前5个峰值
        periods.append({
            'lag_minutes': int(peak),
            'lag_hours': round(peak / 60, 1),
            'correlation': float(autocorr[peak])
        })

    return {
        'autocorr': autocorr,
        'periods': periods
    }


def analyze_fft(data: np.ndarray, sample_rate_hz: float = 1/60) -> dict:
    """
    使用 FFT 分析频域特征

    Args:
        data: CPU 时间序列
        sample_rate_hz: 采样率（1/60 表示每分钟一个样本）

    Returns:
        频域分析结果
    """
    # FFT
    n = len(data)
    yf = fft(data - data.mean())
    xf = fftfreq(n, 1/sample_rate_hz)[:n//2]  # 只保留正频率

    # 功率谱
    power = 2.0/n * np.abs(yf[:n//2])

    # 找显著频率峰值
    peaks, _ = signal.find_peaks(power, height=np.percentile(power, 90))

    significant_periods = []
    for peak in peaks[:5]:
        freq = xf[peak]
        if freq > 0:
            period_hours = 1 / (freq * 3600)  # 转换为小时
            significant_periods.append({
                'period_hours': round(period_hours, 1),
                'period_minutes': round(period_hours * 60, 0),
                'power': float(power[peak])
            })

    return {
        'frequencies': xf,
        'power': power,
        'significant_periods': significant_periods
    }


def detect_hourly_patterns(df: pd.DataFrame) -> dict:
    """
    检测每小时内的分钟级模式

    Args:
        df: 包含 timestamp 和 cpu 列的 DataFrame

    Returns:
        分钟级模式分析
    """
    df['minute_of_hour'] = df['timestamp'].dt.minute

    # 按分钟分组统计
    minute_stats = df.groupby('minute_of_hour')['cpu'].agg(['mean', 'std', 'count'])

    # 计算变异系数（CV）
    minute_stats['cv'] = minute_stats['std'] / (minute_stats['mean'] + 1e-6)

    # 检测是否有显著的分钟级模式
    has_minute_pattern = minute_stats['cv'].std() > 0.2

    return {
        'has_minute_pattern': has_minute_pattern,
        'minute_stats': minute_stats,
        'peak_minutes': minute_stats.nlargest(3, 'mean').index.tolist()
    }


def recommend_config(periods: list, has_minute_pattern: bool) -> dict:
    """
    基于周期性分析推荐配置

    Args:
        periods: 检测到的周期列表
        has_minute_pattern: 是否有分钟级模式

    Returns:
        推荐配置
    """
    recommendations = {
        'window_length_minutes': 60,  # 默认
        'time_features': ['hour', 'dow'],  # 默认
        'training_strategy': 'single_model'
    }

    if not periods:
        return recommendations

    # 找最短的显著周期
    shortest_period = min(p['lag_minutes'] for p in periods if p['correlation'] > 0.4)

    # 窗口长度建议：覆盖至少一个完整周期
    if shortest_period < 60:
        # 小时内周期
        recommendations['window_length_minutes'] = 60
        recommendations['time_features'] = ['hour', 'dow', 'minute']
        recommendations['note'] = "检测到小时内周期，建议添加 minute 特征"
    elif shortest_period <= 180:
        # 2-3 小时周期
        recommendations['window_length_minutes'] = 120
        recommendations['time_features'] = ['hour', 'dow']
        recommendations['note'] = "检测到2-3小时周期，建议窗口长度 120 分钟"
    elif shortest_period <= 360:
        # 4-6 小时周期
        recommendations['window_length_minutes'] = 240
        recommendations['time_features'] = ['hour', 'dow']
        recommendations['note'] = "检测到4-6小时周期，建议窗口长度 240 分钟"
    else:
        # 天级或更长周期
        recommendations['window_length_minutes'] = 60
        recommendations['time_features'] = ['hour', 'dow']
        recommendations['note'] = "检测到天级周期，当前配置合适"

    # 如果有分钟级模式，建议添加 minute 特征
    if has_minute_pattern:
        if 'minute' not in recommendations['time_features']:
            recommendations['time_features'].append('minute')
        recommendations['note'] = recommendations.get('note', '') + " | 检测到分钟级模式"

    return recommendations


def plot_analysis(df: pd.DataFrame, autocorr_result: dict, fft_result: dict, output_path: str = "logs/periodicity_analysis.png"):
    """
    绘制周期性分析图表
    """
    fig, axes = plt.subplots(3, 1, figsize=(14, 10))

    # 1. 原始时间序列
    ax = axes[0]
    ax.plot(df['timestamp'], df['cpu'], linewidth=0.5, alpha=0.7)
    ax.set_title('CPU Time Series', fontsize=12, fontweight='bold')
    ax.set_xlabel('Time')
    ax.set_ylabel('CPU (%)')
    ax.grid(True, alpha=0.3)

    # 2. 自相关函数
    ax = axes[1]
    lags = np.arange(len(autocorr_result['autocorr']))
    ax.plot(lags / 60, autocorr_result['autocorr'], linewidth=1)

    # 标记检测到的周期
    for period in autocorr_result['periods']:
        ax.axvline(period['lag_hours'], color='red', linestyle='--', alpha=0.5)
        ax.text(period['lag_hours'], 0.9, f"{period['lag_hours']}h",
                rotation=90, verticalalignment='bottom', fontsize=9)

    ax.set_title('Autocorrelation Function (Periodicity Detection)', fontsize=12, fontweight='bold')
    ax.set_xlabel('Lag (hours)')
    ax.set_ylabel('Correlation')
    ax.axhline(0, color='black', linestyle='-', linewidth=0.5)
    ax.axhline(0.3, color='gray', linestyle='--', linewidth=0.5, label='Threshold (0.3)')
    ax.grid(True, alpha=0.3)
    ax.legend()

    # 3. 功率谱（FFT）
    ax = axes[2]
    # 转换频率为周期（小时）
    periods_hours = 1 / (fft_result['frequencies'][1:] * 3600 + 1e-10)
    ax.plot(periods_hours, fft_result['power'][1:], linewidth=1)
    ax.set_xlim(0, 48)  # 只显示 0-48 小时周期
    ax.set_title('Power Spectrum (Frequency Domain)', fontsize=12, fontweight='bold')
    ax.set_xlabel('Period (hours)')
    ax.set_ylabel('Power')
    ax.grid(True, alpha=0.3)

    # 标记显著周期
    for sp in fft_result['significant_periods']:
        if sp['period_hours'] <= 48:
            ax.axvline(sp['period_hours'], color='red', linestyle='--', alpha=0.5)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    print(f"✅ 分析图表已保存到: {output_path}")


def main():
    print("=" * 60)
    print("🔍 CPU 数据周期性分析工具")
    print("=" * 60)
    print()

    # 加载配置
    with open("config/settings.yaml", "r") as f:
        settings = yaml.safe_load(f)
    with open("config/scenarios/phase1.yaml", "r") as f:
        scenario = yaml.safe_load(f)

    # 获取最近 7 天数据进行分析
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=7)

    print(f"📊 数据范围: {start_time.date()} 到 {end_time.date()} (7天)")
    print(f"📍 实例: {scenario['instance']['id']}")
    print()

    df = load_cpu_history(
        prom=prom,
        instanceid=scenario["instance"]["id"],
        metric=scenario["metric"]["name"],
        start=start_time.isoformat(),
        end=end_time.isoformat(),
        step="60s"
    )

    if df.empty or len(df) < 1440:
        print("❌ 数据不足（需要至少1天数据），无法进行周期性分析")
        return

    print(f"✅ 加载了 {len(df)} 个数据点 ({len(df)/60:.1f} 小时)")
    print()

    # 基本统计
    print("📈 基本统计:")
    print(f"   CPU 均值: {df['cpu'].mean():.2f}%")
    print(f"   CPU 标准差: {df['cpu'].std():.2f}%")
    print(f"   CPU 范围: [{df['cpu'].min():.2f}, {df['cpu'].max():.2f}]")
    print()

    # 自相关分析
    print("🔄 自相关分析（检测周期性）...")
    autocorr_result = analyze_autocorrelation(df['cpu'].values, max_lag=1440)

    if autocorr_result['periods']:
        print("   检测到的周期:")
        for i, period in enumerate(autocorr_result['periods'], 1):
            print(f"   {i}. {period['lag_hours']} 小时 ({period['lag_minutes']} 分钟) - 相关系数: {period['correlation']:.3f}")
    else:
        print("   ⚠️  未检测到显著周期")
    print()

    # FFT 频域分析
    print("📡 FFT 频域分析...")
    fft_result = analyze_fft(df['cpu'].values)

    if fft_result['significant_periods']:
        print("   检测到的显著频率成分:")
        for i, sp in enumerate(fft_result['significant_periods'], 1):
            print(f"   {i}. {sp['period_hours']} 小时 ({sp['period_minutes']} 分钟) - 功率: {sp['power']:.2f}")
    else:
        print("   ⚠️  未检测到显著频率成分")
    print()

    # 分钟级模式检测
    print("⏱️  检测小时内分钟级模式...")
    hourly_pattern = detect_hourly_patterns(df)

    if hourly_pattern['has_minute_pattern']:
        print("   ✓ 检测到分钟级模式")
        print(f"   高峰分钟: {hourly_pattern['peak_minutes']}")
    else:
        print("   ✗ 未检测到显著的分钟级模式")
    print()

    # 推荐配置
    print("=" * 60)
    print("💡 推荐配置:")
    print("=" * 60)

    recommendations = recommend_config(
        autocorr_result['periods'],
        hourly_pattern['has_minute_pattern']
    )

    print(f"   窗口长度: {recommendations['window_length_minutes']} 分钟")
    print(f"   时间特征: {', '.join(recommendations['time_features'])}")
    print(f"   训练策略: {recommendations['training_strategy']}")
    if 'note' in recommendations:
        print(f"   备注: {recommendations['note']}")
    print()

    # 生成配置代码
    print("📝 建议的配置更新 (config/scenarios/phase1.yaml):")
    print("-" * 60)
    print(f"""
sequence:
  window_length: {recommendations['window_length_minutes']}  # 分钟

features:
  time_features: {recommendations['time_features']}
""")
    print("-" * 60)
    print()

    # 绘制分析图
    print("📊 生成分析图表...")
    plot_analysis(df, autocorr_result, fft_result)
    print()

    print("=" * 60)
    print("✅ 分析完成！")
    print("=" * 60)


if __name__ == "__main__":
    main()
