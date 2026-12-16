#!/usr/bin/env python3
"""付费榜"僵尸 App"扫描器

判定一个 app 是否属于"长期没维护但仍在付费榜"：
  1. 榜单：Apple 官方付费榜（可指定国家/分类）
  2. 单 app 停更：iTunes lookup 的 currentVersionReleaseDate
  3. 开发者是否也停了：按 artistId 拉该开发者全部 app，取最新一次发布

用法:
  python3 scripts/paid-zombie-scan.py                 # 默认 cn 摄影/效率/工具
  python3 scripts/paid-zombie-scan.py us 6008 6007    # 指定国家与分类
  python3 scripts/paid-zombie-scan.py cn 6008 --min-years 5

注意: iTunes lookup 的单 app 数据受国家影响，价格/评分以指定 storefront 为准。
"""
import json
import sys
import urllib.request
import datetime

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
GENRES = {
    6000: "商务", 6002: "工具", 6007: "效率", 6008: "摄影与录像",
    6015: "财务", 6017: "教育", 6020: "医疗", 6024: "美食佳饮",
}


def get(url, retries=2):
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.load(urllib.request.urlopen(req, timeout=30))
        except Exception as e:  # 网络抖动时重试
            last = e
    raise last


def chart(cc, genre, limit=100):
    url = (f"https://itunes.apple.com/{cc}/rss/toppaidapplications/"
           f"limit={limit}/genre={genre}/json")
    feed = get(url)["feed"]
    return [(i, e["id"]["attributes"]["im:id"])
            for i, e in enumerate(feed["entry"], 1)]


def lookup(ids, cc):
    out = {}
    for i in range(0, len(ids), 60):
        chunk = ids[i:i + 60]
        url = (f"https://itunes.apple.com/lookup?id={','.join(chunk)}"
               f"&country={cc}&entity=software")
        for r in get(url).get("results", []):
            out[str(r["trackId"])] = r
    return out


def artist_latest(artist_id, cc, cache):
    if artist_id in cache:
        return cache[artist_id]
    url = (f"https://itunes.apple.com/lookup?id={artist_id}"
           f"&country={cc}&entity=software&limit=200")
    dates = [r.get("currentVersionReleaseDate", "")[:10]
             for r in get(url).get("results", [])
             if r.get("wrapperType") == "software"]
    cache[artist_id] = max(dates) if dates else ""
    return cache[artist_id]


def years_since(date_str, today):
    try:
        d = datetime.date(*map(int, date_str.split("-")))
    except Exception:
        return 0.0
    return (today - d).days / 365.25


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    min_years = 2.0
    for a in sys.argv[1:]:
        if a.startswith("--min-years"):
            min_years = float(a.split("=")[1])

    cc = args[0] if args else "cn"
    genres = [int(g) for g in args[1:]] or [6008, 6007, 6002]
    today = datetime.date.today()
    cache = {}
    rows = []

    for g in genres:
        try:
            entries = chart(cc, g)
        except Exception as e:
            print(f"# 榜单拉取失败 {cc}/{g}: {e}")
            continue
        meta = lookup([i for _, i in entries], cc)
        for rank, app_id in entries:
            r = meta.get(app_id)
            if not r:
                continue
            last = r.get("currentVersionReleaseDate", "")[:10]
            y = years_since(last, today)
            rows.append({
                "cc": cc, "genre": GENRES.get(g, g), "rank": rank,
                "name": r["trackName"], "seller": r.get("sellerName", ""),
                "price": r.get("price"), "last": last, "years": y,
                "ratings": r.get("userRatingCount"), "ver": r.get("version"),
                "minos": r.get("minimumOsVersion"),
                "artist_id": r.get("artistId"),
            })

    stale = [r for r in rows if r["years"] >= min_years]
    for r in stale:
        r["dev_latest"] = artist_latest(r["artist_id"], cc, cache)
        r["dev_years"] = years_since(r["dev_latest"], today)
        # 真僵尸 = app 和开发者都停；半僵尸 = app 停但开发者还在发
        r["kind"] = "真僵尸" if r["dev_years"] >= min_years else "半僵尸"

    stale.sort(key=lambda r: (-r["years"], r["rank"]))

    print(f"# {cc} 付费榜 {len(rows)} 个在榜 app，其中停更 >= {min_years} 年的 {len(stale)} 个\n")
    print(f"{'类型':<4} {'分类':<6} {'榜位':>4} {'停更':>6} {'价格':>7} {'评分':>7} "
          f"{'最低iOS':>7}  {'App':<30} {'开发者':<24} 开发者最新发布")
    for r in stale:
        print(f"{r['kind']:<4} {r['genre']:<6} {r['rank']:>4} {r['years']:>5.1f}y "
              f"{'$' + str(r['price']):>7} {str(r['ratings']):>7} {str(r['minos']):>7}  "
              f"{r['name'][:30]:<30} {r['seller'][:24]:<24} {r['dev_latest']}")

    out = "paid-zombie-scan.json"
    json.dump(stale, open(out, "w"), ensure_ascii=False, indent=1)
    print(f"\n# 明细已写入 {out}")


if __name__ == "__main__":
    main()