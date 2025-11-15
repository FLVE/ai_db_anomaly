"""
online.core.bucket_loader

加载时间桶残差基线 (μ, σ)
"""

import json
from typing import Dict


def load_bucket_stats(path: str) -> Dict[str, dict]:
    with open(path, "r") as f:
        return json.load(f)


def get_bucket_key(hour: int, dow: int) -> str:
    return f"{hour}-{dow}"
