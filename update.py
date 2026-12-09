import io, html, datetime
import requests, pandas as pd, yfinance as yf
from bs4 import BeautifulSoup

JPX = "https://www.jpx.co.jp"
PAGE = JPX + "/markets/statistics-equities/misc/01.html"
MIN_P, MAX_P, MIN_T = 300, 8500, 5e8

def load_list():
    soup = BeautifulSoup(requests.get(PAGE, timeout=30).text, "html.parser")
    href = next(a["href"] for a in soup.find_all("a", href=True) if "data_j" in a["href"])
    df = pd.read_excel(io.BytesIO(requests.get(JPX + href, timeout=60).content))
    df = df[df["市場・商品区分"].str.contains("内国株式")].copy()
    df["code"] = df["コード"].astype(str)
    return df.set_index("code")[["銘柄名", "33業種区分"]]

info = load_list()
codes = list(info.index)
surge, sig = [], []
last_day = None

for i in range(0, len(codes), 400):
    batch = codes[i:i + 400]
    try:
        data = yf.download([c + ".T" for c in batch], period="4mo", group_by="ticker",
                           auto_adjust=False, progress=False, threads=True)
    except Exception as e:
        print("skip", i, e)
        continue
    newest = data.index.max()
    for code in batch:
        try:
            d = data[code + ".T"].dropna(subset=["Close", "Volume"])
            if len(d) < 30 or d.index[-1] != newest:
                continue
            c, o, v = d["Close"], d["Open"], d["Volume"]
            dev = (c / c.rolling(25).mean() - 1) * 100
            vr = v / v.shift(1).replace(0, float("nan"))
            chg = (c / c.shift(1) - 1) * 100
            t5 = (c * v).rolling(5).mean()
            last_day = newest
            name, sector = info.loc[code, "銘柄名"], info.loc[code, "33業種区分"]
            if MIN_P <= c.iloc[-1] <= MAX_P and t5.iloc[-1] >= MIN_T:
                surge.append((chg.iloc[-1], code, name, c.iloc[-1], t5.iloc[-1]))
            for k in (-1, -2):
                if not (MIN_P <= c.iloc[k] <= MAX_P and t5.iloc[k] >= MIN_T):
                    continue
                if c.iloc[k] <= o.iloc[k]:
                    continue
                p = None
                if dev.iloc[k] <= -15 and vr.iloc[k] >= 3:
                    p = "A"
                elif dev.iloc[k] <= -10 and vr.iloc[k] >= 2:
                    p = "B"
                if p:
                    sig.append((t5.iloc[k], p, code, name, sector, d.index[k].strftime("%m/%d"),
                                c.iloc[-1], dev.iloc[k], vr.iloc[k]))
                    break
        except Exception:
            continue

def table(head, rows):
    h = "<table><tr>" + "".join(f"<th>{x}</th>" for x in head) + "</tr>"
    for r in rows:
        h += "<tr>" + "".join(f"<td>{html.escape(str(x))}</td>" for x in r) + "</tr>"
    return h + "</table>"

surge.sort(reverse=True)
sig.sort(reverse=True)
s_rows = [(f"{x[0]:+.1f}%", x[1], x[2], f"{x[3]:,.0f}", f"{x[4]/1e8:.1f}億") for x in surge[:20]]
g_rows = [(x[1], x[2], x[3], x[4], x[5], f"{x[6]:,.0f}", f"{x[7]:.1f}%", f"{x[8]:.1f}倍",
           f"{x[0]/1e8:.1f}億") for x in sig]

now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
day = last_day.strftime("%Y/%m/%d") if last_day is not None else "取得失敗"
page = f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>急騰ランキング</title>
<style>
body{{font-family:sans-serif;margin:8px;background:#111;color:#eee;font-size:14px}}
h2{{font-size:16px;margin:18px 0 6px}}
.w{{overflow-x:auto}}
table{{border-collapse:collapse;white-space:nowrap}}
th,td{{border:1px solid #444;padding:4px 8px;text-align:right}}
th{{background:#222}}
td:nth-child(2),td:nth-child(3){{text-align:left}}
small{{color:#999}}
</style></head><body>
<h1 style="font-size:18px">急騰ランキング</h1>
<small>データ日: {day} / 更新: {now.strftime('%m/%d %H:%M')}<br>
株価{MIN_P}〜{MAX_P}円・5日平均売買代金{MIN_T/1e8:.0f}億円以上</small>
<h2>当日の上昇率 TOP20</h2>
<div class="w">{table(["上昇率", "コード", "銘柄", "株価", "売買代金"], s_rows)}</div>
<h2>押し目反発サイン(直近2営業日)</h2>
<small>A=急騰リバウンド / B=主力株の押し目</small>
<div class="w">{table(["コード", "銘柄", "型", "業種", "サイン日", "現在値", "乖離率", "出来高", "売買代金"], g_rows) if False else table(["型", "コード", "銘柄", "業種", "日", "現在値", "乖離", "出来高", "売買代金"], g_rows)}</div>
</body></html>"""

with open("index.html", "w", encoding="utf-8") as f:
    f.write(page)
print("done", day, len(s_rows), len(g_rows))
