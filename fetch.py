"""Audibleからライブラリを取得して記録を更新し、ページを作る。

ログイン情報は次のどちらかから読む:
  - 環境変数 AUDIBLE_AUTH（auth.json の中身そのもの。GitHub Actions 用）
  - 同じフォルダの auth.json（手元で試す用）

使い方: python fetch.py          （取得＋ページ生成）
       python fetch.py --build  （取得せずページだけ作り直す）
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path

from kiroku import JST, build_series, mark_series_seen, merge_daily_stats, merge_monthly_stats, update_state

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "data" / "state.json"
TEMPLATE = ROOT / "template.html"
OUT = ROOT / "site" / "index.html"
ASSETS = ROOT / "assets"

RESPONSE_GROUPS = ",".join([
    "contributors", "media", "product_attrs", "product_desc", "product_extended_attrs",
    "series", "category_ladders", "is_finished", "percent_complete", "listening_status",
])


def load_auth():
    import audible

    raw = os.environ.get("AUDIBLE_AUTH")
    if raw:
        return audible.Authenticator.from_dict(json.loads(raw))
    path = ROOT / "auth.json"
    if path.exists():
        return audible.Authenticator.from_file(path)
    sys.exit("ログイン情報がありません。先に python login.py を実行してください。")


def fetch_library(client) -> list[dict]:
    items, page = [], 1
    while True:
        r = client.get(
            "1.0/library",
            num_results=1000,
            page=page,
            response_groups=RESPONSE_GROUPS,
            image_sizes="500,1024",
            sort_by="-PurchaseDate",
        )
        batch = r.get("items", [])
        items.extend(batch)
        if len(batch) < 1000:
            return items
        page += 1


def fetch_last_positions(client, asins: list[str]) -> dict:
    """本ごとの「最後に再生位置が更新された日時」を取る。"""
    out = {}
    for i in range(0, len(asins), 25):
        chunk = asins[i : i + 25]
        try:
            r = client.get("1.0/annotations/lastpositions", asins=",".join(chunk))
        except Exception as e:  # 一部失敗しても全体は止めない
            print(f"warn: lastpositions 取得失敗 ({e})", file=sys.stderr)
            continue
        for a in r.get("asin_last_position_heard_annots", []):
            lp = a.get("last_position_heard") or {}
            if lp.get("last_updated"):
                out[a["asin"]] = lp["last_updated"]
    return out


def safe(label, fn, *args):
    """追加情報の取得は失敗しても全体を止めない。"""
    try:
        return fn(*args)
    except Exception as e:
        print(f"warn: {label} 取得失敗 ({type(e).__name__}: {e})", file=sys.stderr)
        DEBUG.setdefault("errors", []).append(f"{label}: {type(e).__name__}: {str(e)[:300]}")
        return None


DEBUG: dict = {}


def _try_stats(client, label, **params):
    try:
        r = client.get("1.0/stats/aggregates", **params)
        return r
    except Exception as e:
        DEBUG.setdefault("errors", []).append(f"{label} {params}: {type(e).__name__}: {str(e)[:300]}")
        return None


def fetch_stats(client, state: dict, today: dt.date) -> None:
    # 日ごと（直近30日）。Audibleの受け付ける形が分からないので何通りか試す
    start = (today - dt.timedelta(days=29)).isoformat()
    for label, store in (("daily", "Audible"), ("daily_nostore", None)):
        params = dict(daily_listening_interval_duration="30", daily_listening_interval_start_date=start)
        if store:
            params["store"] = store
        r = _try_stats(client, label, **params)
        if r is not None:
            merge_daily_stats(state, r)
            break

    if state.get("monthly_minutes"):
        years = sorted({today.year, (today - dt.timedelta(days=31)).year})
    else:  # 初回は購入した最初の年から全部
        first = min((b.get("purchase_date") or today.isoformat())[:4] for b in state["books"].values())
        years = range(int(first), today.year + 1)
    for y in years:
        r = _try_stats(client, f"monthly{y}", monthly_listening_interval_duration="12",
                       monthly_listening_interval_start_date=f"{y}-01", store="Audible")
        if r is None:
            r = _try_stats(client, f"monthly{y}_nostore", monthly_listening_interval_duration="12",
                           monthly_listening_interval_start_date=f"{y}-01")
        if r is not None:
            merge_monthly_stats(state, r)


def fetch_series(client, state: dict, today: str) -> None:
    """シリーズの全巻一覧（1日1回）。"""
    has_dates = all("release_date" in it for sr in (state.get("series") or {}).values() for it in sr.get("items", []))
    if state.get("series_updated") == today and has_dates:
        return
    wanted = {}
    for b in state["books"].values():
        for s in b.get("series") or []:
            if s.get("asin"):
                wanted[s["asin"]] = s.get("title") or ""
    owned = set(state["books"])
    catalogs = {}
    for sasin in wanted:
        try:
            catalogs[sasin] = client.get(f"1.0/catalog/products/{sasin}", response_groups="relationships,product_attrs")
        except Exception as e:
            print(f"warn: シリーズ {sasin} 取得失敗 ({e})", file=sys.stderr)
    DEBUG["series_count"] = len(catalogs)

    missing = sorted({
        r["asin"]
        for c in catalogs.values()
        for r in (c.get("product") or {}).get("relationships") or []
        if r.get("relationship_to_product") == "child" and r.get("asin") and r["asin"] not in owned
    })
    products = {}
    for i in range(0, len(missing), 40):
        chunk = missing[i : i + 40]
        try:
            r = client.get("1.0/catalog/products", asins=",".join(chunk),
                           response_groups="product_attrs,media", image_sizes="500")
            for p in r.get("products") or []:
                products[p["asin"]] = p
        except Exception as e:
            print(f"warn: 未購入の巻の情報 取得失敗 ({e})", file=sys.stderr)
    for asin, b in state["books"].items():  # 持っている巻はライブラリの情報を使う
        products.setdefault(asin, {"title": b["title"], "product_images": {"500": b.get("cover")}, "release_date": b.get("release_date")})

    series = {}
    for sasin, cat in catalogs.items():
        s = build_series(sasin, cat, products, fallback_title=wanted[sasin])
        if s["items"]:
            series[sasin] = s
    if series:
        state["series"] = series
        state["series_updated"] = today
        mark_series_seen(state, today)


def _write(template: Path, out: Path, data: str) -> None:
    html = template.read_text(encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html.replace("/*__DATA__*/null", data), encoding="utf-8")
    for f in ASSETS.glob("*"):
        shutil.copy(f, out.parent / f.name)
    print(f"ページを作成: {out}")


def fill_spines(state: dict) -> None:
    """背表紙の色がまだ無い本だけ、表紙の画像から色を作る（一度作れば保存される）。"""
    import httpx
    from spine_colors import spine_from_bytes

    # 帯の色（band）が無い古い記録も作り直す
    todo = [b for b in state.get("books", {}).values() if b.get("cover") and not (b.get("spine") or {}).get("band")]
    with httpx.Client(timeout=15, follow_redirects=True) as http:
        for b in todo:
            try:
                r = http.get(b["cover"])
                r.raise_for_status()
                b["spine"] = spine_from_bytes(r.content)
            except Exception as e:
                print(f"warn: 背表紙の色 {b.get('title')} ({e})", file=sys.stderr)


def build_page(state: dict) -> None:
    data = json.dumps(state, ensure_ascii=False).replace("</", "<\\/")
    _write(TEMPLATE, OUT, data)
    # 確認用（お母さまのページに出す前に見る）: preview/template.html → site/preview/
    preview = ROOT / "preview" / "template.html"
    if preview.exists():
        _write(preview, OUT.parent / "preview" / "index.html", data)


def main() -> None:
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if "--spines" in sys.argv:  # 手元で背表紙の色だけ作る
        fill_spines(state)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    elif "--build" not in sys.argv:
        import audible

        with audible.Client(auth=load_auth()) as client:
            items = fetch_library(client)
            # 聴いていない本は再生日時が無いので、進み具合のある本だけ問い合わせる
            asins = [it["asin"] for it in items if (it.get("percent_complete") or 0) > 0 or it.get("is_finished")]
            positions = fetch_last_positions(client, asins)
            today_d = dt.datetime.now(JST).date()
            today = today_d.isoformat()
            state = update_state(state, items, positions, today)
            safe("聴いた時間", fetch_stats, client, state, today_d)
            safe("シリーズ", fetch_series, client, state, today)
            safe("背表紙の色", fill_spines, state)
        for msg in DEBUG.get("errors", []):
            print("warn:", msg, file=sys.stderr)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(items)} 冊を取得しました（{today}）")
    build_page(state)


if __name__ == "__main__":
    main()
