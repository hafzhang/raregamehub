"""
主调度器

规则：
- 解析/结构错误（StructureChanged）直接失败，不重试。
- 网络超时、5xx 才重试，最多 2 次，间隔 30 秒。
- 失败不覆盖旧数据：先写 .tmp，校验通过才替换正式 JSON。
"""
import sys
import json
import time
import importlib
import httpx
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPTS_DIR.parent
DATA_DIR = PROJECT_ROOT / "src" / "data" / "games"
HISTORY_PATH = PROJECT_ROOT / "src" / "data" / "krillion-history.json"

SLUGS = ["krillion", "krillion-unlimited", "minellion", "undrillion", "fortkrillion"]

NETWORK_ERRORS = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.RemoteProtocolError,
)


def _validate_game(data: dict, slug: str):
    answers = data.get("answers", {})
    prompts = answers.get("prompts", [])
    if len(prompts) == 0:
        raise ValueError(f"{slug}: no prompts")
    if slug == "krillion" and len(prompts) != 7:
        raise ValueError(f"{slug}: expected 7 prompts, got {len(prompts)}")
    for p in prompts:
        if not p.get("prompt"):
            raise ValueError(f"{slug}: prompt {p.get('index')} has empty text")


def safe_write(path: Path, data, validator=None):
    """先写临时文件，校验通过再原子替换。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        if validator:
            validator(json.loads(tmp.read_text(encoding="utf-8")))
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def run_spider(slug: str):
    module = importlib.import_module(f"{slug}_spider")
    last_error = None

    for attempt in range(3):  # 首次 + 2 次重试
        try:
            return module.fetch_today()
        except Exception as e:
            last_error = e
            retryable = isinstance(e, NETWORK_ERRORS) or (
                isinstance(e, httpx.HTTPStatusError)
                and e.response is not None
                and e.response.status_code >= 500
            )
            if not retryable:
                raise
            if attempt < 2:
                print(f"  {slug}: retryable error ({e.__class__.__name__}), wait 30s", file=sys.stderr)
                time.sleep(30)

    raise last_error


def run_history():
    module = importlib.import_module("krillion_spider")
    if not hasattr(module, "fetch_history"):
        return
    fresh = module.fetch_history()
    if not fresh:
        print("  history: no published dives found")
        return

    existing = json.loads(HISTORY_PATH.read_text(encoding="utf-8")) if HISTORY_PATH.exists() else {}
    dives = {d["dive_no"]: d for d in existing.get("dives", [])}
    for d in fresh:
        dives[d["dive_no"]] = d
    merged = {
        "game": "krillion",
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        "dives": sorted(dives.values(), key=lambda d: d["dive_no"], reverse=True)[:60],
    }
    safe_write(HISTORY_PATH, merged)
    print(f"  history: {len(fresh)} published dives scanned, {len(merged['dives'])} stored")


def main():
    fatal = {}
    warnings = {}
    print(f"Spider run at {datetime.now(timezone.utc).isoformat()}")

    for slug in SLUGS:
        print(f"→ {slug}")
        try:
            data = run_spider(slug)
            safe_write(DATA_DIR / f"{slug}.json", data, lambda d: _validate_game(d, slug))
            print(f"  ok: {len(data['answers']['prompts'])} prompts, status={data['answers'].get('status', 'n/a')}")
        except Exception as e:
            fatal[slug] = f"{e.__class__.__name__}: {e}"
            print(f"  FAILED: {e}", file=sys.stderr)

    # 归档回扫是辅助数据：失败只告警，不阻断已抓到的当日数据上线
    try:
        run_history()
    except Exception as e:
        warnings["history"] = f"{e.__class__.__name__}: {e}"
        print(f"  history WARNING: {e}", file=sys.stderr)

    err = SCRIPTS_DIR / "errors.json"
    if fatal or warnings:
        safe_write(err, {
            "fatal": fatal,
            "warnings": warnings,
            "time": datetime.now(timezone.utc).isoformat(),
        })
    elif err.exists():
        err.unlink()

    if fatal:
        sys.exit(1)
    print("All spiders succeeded")


if __name__ == "__main__":
    main()
