"""Collect quotes for assets.json and write site/data.json.
Yahoo Finance chart API for indices/stocks/commodities, CoinGecko for crypto.
Past prices (3 months / 1 year ago) are refreshed once a day and carried over.
Any symbol whose fetch fails keeps its previous value."""
import json, os, sys, time, datetime as dt
from curl_cffi import requests

PAGES = os.environ.get("PAGES_URL", "")
assets = json.load(open("assets.json", encoding="utf-8"))["assets"]
s = requests.Session(impersonate="chrome")
NOW = time.time()
T3, T1 = NOW - 91 * 86400, NOW - 365 * 86400
HIST_MAX_AGE = 20 * 3600

q = {}
if PAGES:
    try:
        q = s.get(PAGES.rstrip("/") + "/data.json", timeout=20).json().get("q", {})
    except Exception as e:
        print("no previous data:", e)

def at(series, target):
    """Last value at or before target; None if history doesn't reach back."""
    if not series or series[0][0] > target + 5 * 86400:
        return None
    best = None
    for t, v in series:
        if t <= target and v is not None:
            best = v
    return best

def need_hist(sym):
    return NOW - q.get(sym, {}).get("hd", 0) > HIST_MAX_AGE

def yahoo(sym):
    old = q.get(sym, {})
    r = s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
              params={"range": "5d", "interval": "1d"}, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    m = res["meta"]
    p = m["regularMarketPrice"]
    closes = [c for c in (res["indicators"]["quote"][0].get("close") or [])]
    ts = res.get("timestamp") or []
    # previous close = last daily close dated before the current trading day
    day = dt.datetime.fromtimestamp(m.get("regularMarketTime", NOW)).date()
    prevs = [c for t, c in zip(ts, closes) if c is not None and dt.datetime.fromtimestamp(t).date() < day]
    pc = prevs[-1] if prevs else m.get("chartPreviousClose")
    out = {"p": p, "c": p - pc if pc else None, "cp": (p / pc - 1) * 100 if pc else None,
           "t": m.get("regularMarketTime", 0) * 1000,
           "p3": old.get("p3"), "p1": old.get("p1"), "hd": old.get("hd", 0)}
    if need_hist(sym):
        h = s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
                  params={"range": "1y", "interval": "1d"}, timeout=20)
        h.raise_for_status()
        hr = h.json()["chart"]["result"][0]
        ser = list(zip(hr.get("timestamp") or [], hr["indicators"]["quote"][0].get("close") or []))
        # 1y range starts ~365 days back; allow a few days slack for 1-year lookup
        out["p3"], out["p1"], out["hd"] = at(ser, T3), at(ser, T1 + 4 * 86400), NOW
    return out

ok = fail = 0
for a in assets:
    sec, sym = a[0], a[3]
    if not sym or sec == "cry":
        continue
    for attempt in range(2):
        try:
            q[sym] = yahoo(sym); ok += 1; break
        except Exception as e:
            if attempt: fail += 1; print("yahoo fail", sym, repr(e)[:200])
            time.sleep(2)
    time.sleep(0.3)

ids = [a[3] for a in assets if a[0] == "cry" and a[3]]
CG = "https://api.coingecko.com/api/v3"
if ids:
    try:
        r = s.get(f"{CG}/coins/markets", params={"vs_currency": "usd", "ids": ",".join(ids)}, timeout=30)
        r.raise_for_status()
        got = r.json()
        for c in got:
            old = q.get(c["id"], {})
            t = dt.datetime.fromisoformat(c["last_updated"].replace("Z", "+00:00")).timestamp() * 1000
            q[c["id"]] = {"p": c["current_price"], "c": c.get("price_change_24h"),
                          "cp": c.get("price_change_percentage_24h"), "t": t,
                          "p3": old.get("p3"), "p1": old.get("p1"), "hd": old.get("hd", 0)}
            ok += 1
        missing = set(ids) - {c["id"] for c in got}
        if missing:
            print("coingecko missing ids:", missing)
            for mid in missing:
                try:
                    sr = s.get(f"{CG}/search", params={"query": mid.split("-")[0]}, timeout=20).json()
                    print("  candidates:", [(c["id"], c["symbol"], c["name"]) for c in sr.get("coins", [])[:6]])
                except Exception as e:
                    print("  search fail", repr(e)[:100])
    except Exception as e:
        fail += 1; print("coingecko fail", repr(e)[:200])
    todo = [c for c in ids if c in q and need_hist(c)][:3]  # free tier: a few per run
    for cid in todo:
        try:
            time.sleep(15)
            h = s.get(f"{CG}/coins/{cid}/market_chart",
                      params={"vs_currency": "usd", "days": "365", "interval": "daily"}, timeout=30)
            h.raise_for_status()
            ser = [(t / 1000, v) for t, v in h.json()["prices"]]
            q[cid].update(p3=at(ser, T3), p1=at(ser, T1 + 4 * 86400), hd=NOW)
        except Exception as e:
            print("coingecko history fail", cid, repr(e)[:200])

os.makedirs("site", exist_ok=True)
json.dump({"updated": dt.datetime.now(dt.timezone.utc).isoformat(), "q": q},
          open("site/data.json", "w"), separators=(",", ":"))
print(f"ok={ok} fail={fail}")
if ok == 0:
    sys.exit("nothing fetched")
