"""
spider.py 调用的 5 个独立入口。
每个文件只暴露 fetch_today() 函数，返回完整游戏 JSON。
"""

# 动态导入 other_spiders 里的函数
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
other = importlib.import_module("other_spiders")

def fetch_today():
    return other.fetch_krillion_unlimited()
