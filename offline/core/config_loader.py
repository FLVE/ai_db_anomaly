"""
offline.core.config_loader

配置文件加载工具，支持环境变量替换

功能：
- 从 .env 文件加载环境变量
- 支持 ${VAR_NAME:default_value} 语法
- 递归替换 YAML 配置中的环境变量
"""

import os
import re
import yaml
from typing import Any, Dict
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


def load_dotenv():
    """
    加载 .env 文件中的环境变量

    查找顺序：
    1. 当前工作目录的 .env
    2. 项目根目录的 .env
    """
    # 尝试找到项目根目录
    current_dir = Path.cwd()
    project_root = current_dir

    # 向上查找，直到找到包含 requirements.txt 或 README.md 的目录
    while project_root != project_root.parent:
        if (project_root / "requirements.txt").exists() or (project_root / "README.md").exists():
            break
        project_root = project_root.parent

    # 尝试加载 .env 文件
    env_files = [
        current_dir / ".env",
        project_root / ".env",
    ]

    loaded = False
    for env_file in env_files:
        if env_file.exists():
            logger.info(f"Loading environment variables from: {env_file}")
            _load_env_file(env_file)
            loaded = True
            break

    if not loaded:
        logger.debug("No .env file found, using system environment variables only")


def _load_env_file(env_file: Path):
    """
    手动解析 .env 文件并设置环境变量

    支持格式：
    - KEY=value
    - KEY="value"
    - KEY='value'
    - # 注释
    - 空行
    """
    with open(env_file, 'r', encoding='utf-8') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()

            # 跳过空行和注释
            if not line or line.startswith('#'):
                continue

            # 解析 KEY=VALUE
            match = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$', line)
            if not match:
                logger.warning(f"Skipping invalid line {line_num} in {env_file}: {line}")
                continue

            key, value = match.groups()

            # 去除引号
            value = value.strip()
            if (value.startswith('"') and value.endswith('"')) or \
               (value.startswith("'") and value.endswith("'")):
                value = value[1:-1]

            # 设置环境变量（不覆盖已有的）
            if key not in os.environ:
                os.environ[key] = value
                logger.debug(f"Set {key}={value}")


def substitute_env_vars(data: Any) -> Any:
    """
    递归替换数据结构中的环境变量占位符

    支持语法：
    - ${VAR_NAME}           - 必须存在，否则报错
    - ${VAR_NAME:default}   - 如果不存在使用默认值

    Args:
        data: 任意数据结构（dict, list, str, etc.）

    Returns:
        替换后的数据
    """
    if isinstance(data, dict):
        return {k: substitute_env_vars(v) for k, v in data.items()}

    elif isinstance(data, list):
        return [substitute_env_vars(item) for item in data]

    elif isinstance(data, str):
        return _substitute_string(data)

    else:
        return data


def _substitute_string(s: str) -> Any:
    """
    替换字符串中的环境变量

    Examples:
        "${PROMETHEUS_URL}" → "https://..."
        "${PHASE1_INSTANCE_ID:cdb-default}" → "cdb-6gkk27fm" 或 "cdb-default"
        "prefix_${VAR}_suffix" → "prefix_value_suffix"
    """
    # 匹配 ${VAR_NAME} 或 ${VAR_NAME:default}
    pattern = r'\$\{([A-Za-z_][A-Za-z0-9_]*)(?::([^}]*))?\}'

    def replace_match(match):
        var_name = match.group(1)
        default_value = match.group(2)

        # 从环境变量获取值
        value = os.environ.get(var_name)

        if value is not None:
            return value
        elif default_value is not None:
            return default_value
        else:
            raise ValueError(
                f"Environment variable '{var_name}' is required but not set. "
                f"Please set it in .env file or system environment."
            )

    result = re.sub(pattern, replace_match, s)

    # 尝试转换为数字类型（如果整个字符串都是占位符）
    if result != s and s.startswith('${') and s.endswith('}'):
        # 尝试转换为 float
        try:
            return float(result)
        except ValueError:
            pass

    return result


def load_yaml_with_env(yaml_file: str) -> Dict:
    """
    加载 YAML 文件并替换环境变量

    Args:
        yaml_file: YAML 文件路径

    Returns:
        解析并替换后的配置字典

    Raises:
        FileNotFoundError: 文件不存在
        ValueError: 必需的环境变量未设置
    """
    # 确保加载了 .env
    load_dotenv()

    # 读取 YAML
    with open(yaml_file, 'r', encoding='utf-8') as f:
        raw_config = yaml.safe_load(f)

    # 替换环境变量
    config = substitute_env_vars(raw_config)

    logger.debug(f"Loaded config from {yaml_file} with environment variable substitution")

    return config


# 便捷函数：加载标准配置文件
def load_settings(path: str = "config/settings.yaml") -> Dict:
    """加载 settings.yaml"""
    return load_yaml_with_env(path)


def load_scenario(path: str = "config/scenarios/phase1.yaml") -> Dict:
    """加载 scenario 配置"""
    return load_yaml_with_env(path)
