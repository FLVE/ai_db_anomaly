#!/usr/bin/env python3
"""
实时监控AI异常检测指标
显示实时数据和短期趋势
"""

import requests
import time
import os
from datetime import datetime
from collections import deque

# 配置
METRICS_URL = "http://127.0.0.1:8080/metrics"
REFRESH_INTERVAL = 2  # 秒
HISTORY_SIZE = 20  # 保留最近N个数据点用于趋势显示


class MetricsMonitor:
    def __init__(self):
        self.history = {
            'actual': deque(maxlen=HISTORY_SIZE),
            'pred': deque(maxlen=HISTORY_SIZE),
            'score': deque(maxlen=HISTORY_SIZE),
            'alert': deque(maxlen=HISTORY_SIZE),
        }

    def fetch_metrics(self):
        """从exporter获取指标"""
        try:
            response = requests.get(METRICS_URL, timeout=5)
            if response.status_code != 200:
                return None

            metrics = {}
            for line in response.text.split('\n'):
                if line.startswith('db_ai_cpu_actual'):
                    metrics['actual'] = float(line.split()[-1])
                elif line.startswith('db_ai_cpu_pred'):
                    metrics['pred'] = float(line.split()[-1])
                elif line.startswith('db_ai_cpu_score'):
                    metrics['score'] = float(line.split()[-1])
                elif line.startswith('db_ai_cpu_alert'):
                    metrics['alert'] = int(float(line.split()[-1]))
                elif line.startswith('db_ai_cpu_residual'):
                    metrics['residual'] = float(line.split()[-1])

            return metrics if metrics else None

        except Exception as e:
            return None

    def update_history(self, metrics):
        """更新历史数据"""
        if metrics:
            self.history['actual'].append(metrics.get('actual', 0))
            self.history['pred'].append(metrics.get('pred', 0))
            self.history['score'].append(metrics.get('score', 0))
            self.history['alert'].append(metrics.get('alert', 0))

    def draw_sparkline(self, values, width=40, height=5):
        """绘制简单的ASCII趋势图"""
        if not values or len(values) < 2:
            return ["No data yet..."]

        values_list = list(values)
        min_val = min(values_list)
        max_val = max(values_list)

        if max_val == min_val:
            return [f"Constant value: {min_val:.3f}"]

        # 归一化到0-height范围
        normalized = []
        for v in values_list:
            norm = int((v - min_val) / (max_val - min_val) * (height - 1))
            normalized.append(norm)

        # 绘制
        lines = []
        for row in range(height - 1, -1, -1):
            line = ""
            for val in normalized:
                if val >= row:
                    line += "█"
                else:
                    line += " "
            lines.append(line)

        return lines

    def display(self, metrics):
        """显示指标"""
        # 清屏
        os.system('clear' if os.name != 'nt' else 'cls')

        print("=" * 70)
        print("🤖 AI异常检测系统 - 实时监控")
        print("=" * 70)
        print(f"更新时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print()

        if not metrics:
            print("❌ 无法获取指标数据")
            print("   请确保在线服务正在运行:")
            print("   bash scripts/run_phase1_online.sh")
            print()
            print("=" * 70)
            return

        # 当前值
        actual = metrics.get('actual', 0)
        pred = metrics.get('pred', 0)
        score = metrics.get('score', 0)
        alert = metrics.get('alert', 0)
        residual = metrics.get('residual', 0)

        # 显示当前指标
        print("📊 当前指标:")
        print(f"   实际CPU:      {actual:.4f}")
        print(f"   预测CPU:      {pred:.4f}")
        print(f"   残差:         {residual:+.4f}")
        print()

        print("🔍 异常检测:")
        print(f"   异常评分:     {score:.2f}")

        # 评分可视化
        score_bar_len = min(int(score * 5), 50)
        score_bar = "█" * score_bar_len + "░" * (50 - score_bar_len)
        threshold = 3.0
        threshold_pos = int(threshold * 5)

        print(f"   评分条:       [{score_bar}]")
        print(f"                 {' ' * threshold_pos}↑ 阈值(3.0)")

        # 告警状态
        if alert == 1:
            print(f"   告警状态:     🚨 ALERTING")
        else:
            print(f"   告警状态:     ✅ NORMAL")

        print()
        print("-" * 70)

        # 趋势图
        if len(self.history['actual']) > 1:
            print("📈 CPU趋势 (最近{}个点):".format(len(self.history['actual'])))
            print()

            # 实际CPU趋势
            actual_lines = self.draw_sparkline(self.history['actual'])
            pred_lines = self.draw_sparkline(self.history['pred'])

            print("   实际 CPU:")
            for line in actual_lines:
                print(f"     {line}")

            print()
            print("   预测 CPU:")
            for line in pred_lines:
                print(f"     {line}")

            # 统计信息
            recent_actuals = list(self.history['actual'])
            recent_scores = list(self.history['score'])

            avg_actual = sum(recent_actuals) / len(recent_actuals)
            avg_score = sum(recent_scores) / len(recent_scores)
            max_score = max(recent_scores)

            print()
            print(f"   平均CPU:  {avg_actual:.4f}")
            print(f"   平均Score: {avg_score:.2f}")
            print(f"   最大Score: {max_score:.2f}")

        print()
        print("=" * 70)
        print(f"下次刷新: {REFRESH_INTERVAL}秒后... (按 Ctrl+C 退出)")


def main():
    monitor = MetricsMonitor()

    print("启动实时监控...")
    print("正在连接到 {}...".format(METRICS_URL))
    time.sleep(1)

    try:
        while True:
            metrics = monitor.fetch_metrics()
            monitor.update_history(metrics)
            monitor.display(metrics)
            time.sleep(REFRESH_INTERVAL)

    except KeyboardInterrupt:
        print("\n\n监控已停止")


if __name__ == "__main__":
    main()
