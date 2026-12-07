"""
目标站 HTML 结构变化检测。
每月手动跑一次，防止爬虫在目标站改版后静默失败。
"""
import sys
import httpx
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0"

def check_krillion_run():
    print("\nkrillion.run structure check:")
    try:
        r = httpx.get("https://krillion.run/answers/dive-1/", headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=True)
        soup = BeautifulSoup(r.text, "html.parser")
    except Exception as e:
        print(f"  ❌ Could not fetch: {e}")
        return False

    checks = {
        "h3 prompt title": bool(soup.find("h3")),
        "h4 tier name": bool(soup.find("h4")),
        "One in a Krillion text": "One in a Krillion" in r.text,
        "Plankton tier text": "Plankton" in r.text,
    }
    all_ok = True
    for name, ok in checks.items():
        status = "✅" if ok else "❌ CHANGED"
        if not ok:
            all_ok = False
        print(f"  {status} {name}")

    # 如果检测到变化，打印页面 snippet 帮助调试
    if not all_ok:
        print(f"\n  Page snippet (first 500 chars):")
        print(f"  {r.text[:500]}")

    return all_ok

def check_other():
    """其他站检测占位。"""
    print("\nOther sites:")
    sites = [
        ("minellion official", "https://minellion.io"),
        ("beebom minellion", "https://beebom.com/puzzle/minellion/"),
    ]
    for name, url in sites:
        try:
            r = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=15, follow_redirects=True)
            print(f"  ✅ {name}: HTTP {r.status_code} ({len(r.text)} bytes)")
        except Exception as e:
            print(f"  ⚠️  {name}: {e}")

if __name__ == "__main__":
    ok = check_krillion_run()
    check_other()
    sys.exit(0 if ok else 1)
