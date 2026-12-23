"""Audibleのライブラリ情報を毎日の記録（state）に反映する処理。

ネットワークを使わない純粋な関数だけをここに置く（テストしやすくするため）。
"""
from __future__ import annotations

import copy
import datetime as dt
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


def to_jst_date(value: str | None) -> str | None:
    """Audibleの日時文字列（UTC）を日本時間の日付 'YYYY-MM-DD' にする。"""
    if not value:
        return None
    s = str(value).strip().replace("Z", "+00:00")
    if " " in s and "T" not in s:
        s = s.replace(" ", "T", 1)
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        try:
            d = dt.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return s[:10] if len(s) >= 10 else None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(JST).date().isoformat()


def _names(people) -> list[str]:
    return [p.get("name") for p in (people or []) if p.get("name")]


def _cover(item) -> str | None:
    imgs = item.get("product_images") or {}
    for size in ("500", "1024", "252"):
        if imgs.get(size):
            return imgs[size]
    return next(iter(imgs.values()), None)


def _genres(item) -> list[str]:
    ladders = item.get("category_ladders") or []
    if not ladders:
        return []
    return [c.get("name") for c in ladders[0].get("ladder", []) if c.get("name")]


def _finished_at(item) -> str | None:
    ls = item.get("listening_status") or {}
    return to_jst_date(ls.get("finished_at_timestamp"))


def normalize_item(item: dict) -> dict:
    """ライブラリの1冊を、ページ表示に必要な形にする。"""
    pct = item.get("percent_complete")
    if pct is None:
        pct = (item.get("listening_status") or {}).get("percent_complete") or 0
    finished = bool(item.get("is_finished") or (item.get("listening_status") or {}).get("is_finished"))
    return {
        "asin": item["asin"],
        "title": item.get("title") or "",
        "subtitle": item.get("subtitle"),
        "authors": _names(item.get("authors")),
        "narrators": _names(item.get("narrators")),
        "series": [
            {"asin": s.get("asin"), "title": s.get("title"), "sequence": s.get("sequence")}
            if s.get("asin") else {"title": s.get("title"), "sequence": s.get("sequence")}
            for s in (item.get("series") or [])
            if s.get("title")
        ],
        "genres": _genres(item),
        "length_min": item.get("runtime_length_min"),
        "cover": _cover(item),
        "purchase_date": to_jst_date(item.get("purchase_date")),
        "release_date": item.get("release_date"),
        "summary": item.get("merchandising_summary"),
        "percent": round(float(pct or 0), 1),
        "finished": finished,
    }


def _repair(rec: dict, since: str) -> None:
    """ありえない日付の組み合わせを直す（以前の記録の誤りもここで直る）。"""
    last = rec.get("last_listened")
    # 記録開始後に「今日聴き終えた」と記録したのに、実際は記録開始より前から聴いていない本
    # （Audibleが返した正しい聴き終えた日は記録開始より前なので、ここには当たらない）
    if rec.get("finished_at") and last and rec["finished_at"] >= since and last < since:
        rec["finished_at"] = last
    if rec.get("started") and rec["started"] < since:
        rec["started"] = None  # 記録開始より前の日付は「記録開始より前」として扱う
        rec["started_before_tracking"] = True
    if rec.get("started") and rec.get("finished_at") and rec["started"] > rec["finished_at"]:
        rec["started"] = rec["finished_at"]


def update_state(state: dict, items: list[dict], last_positions: dict, today: str) -> dict:
    """前回までの記録に、今回取得したライブラリと最終再生日時を反映する。

    last_positions: {asin: Audibleの最終再生位置の更新日時}
    today: 日本時間の今日 'YYYY-MM-DD'
    """
    state = copy.deepcopy(state) if state else {}
    first_run = "tracking_since" not in state
    if first_run:
        state["tracking_since"] = today
    books = state.setdefault("books", {})

    for raw in items:
        meta = normalize_item(raw)
        asin = meta["asin"]
        rec = books.get(asin)
        if rec is None:
            rec = {
                "started": None,
                "started_before_tracking": False,
                "listened_days": [],
                "finished_at": None,
                "first_seen": today,
            }
        prev_finished = rec.get("finished", False)
        rec.update(meta)

        last_day = to_jst_date(last_positions.get(asin))
        has_progress = meta["percent"] > 0 or meta["finished"]

        since = state["tracking_since"]
        if has_progress and rec["started"] is None and not rec["started_before_tracking"]:
            # 最後に聴いたのが記録開始より前なら、聞き始めも記録開始より前
            if first_run or (last_day and last_day < since):
                rec["started_before_tracking"] = True
            else:
                rec["started"] = min(d for d in (last_day, today) if d)

        if has_progress and last_day and last_day not in rec["listened_days"]:
            rec["listened_days"].append(last_day)
            rec["listened_days"].sort()

        if meta["finished"] and not rec["finished_at"]:
            api_date = _finished_at(raw)
            if api_date:
                rec["finished_at"] = api_date
            elif last_day:  # 聴き終えると最後の再生位置が更新されるので、その日を聴き終えた日とみなす
                rec["finished_at"] = last_day
            elif not first_run and not prev_finished:
                rec["finished_at"] = today

        if last_day:
            rec["last_listened"] = max(rec.get("last_listened") or last_day, last_day)

        _repair(rec, since)
        books[asin] = rec

    state["updated_at"] = today
    return state


def _minutes(ms) -> int:
    return round((ms or 0) / 60000)


def merge_daily_stats(state: dict, resp: dict) -> None:
    """日ごとの聴いた時間（ミリ秒）を分にして記録に足す。0分の日は入れない。"""
    daily = state.setdefault("daily_minutes", {})
    for row in resp.get("aggregated_daily_listening_stats") or []:
        day, mins = row.get("interval_identifier"), _minutes(row.get("aggregated_sum"))
        if day and mins > 0:
            daily[day] = mins
    state["daily_minutes"] = dict(sorted(daily.items()))


def merge_monthly_stats(state: dict, resp: dict) -> None:
    monthly = state.setdefault("monthly_minutes", {})
    for row in resp.get("aggregated_monthly_listening_stats") or []:
        month, mins = row.get("interval_identifier"), _minutes(row.get("aggregated_sum"))
        if month and mins > 0:
            monthly[month] = mins
    state["monthly_minutes"] = dict(sorted(monthly.items()))


def _seq_key(v):
    try:
        return (0, float(v.get("sort") or v.get("sequence") or 0))
    except ValueError:
        return (1, str(v.get("sequence")))


def build_series(series_asin: str, catalog: dict, products: dict, fallback_title: str = "") -> dict:
    """シリーズの全巻（持っていない巻も含む）を巻順に並べる。

    catalog: catalog/products/{series_asin}?response_groups=relationships の応答
    products: {asin: catalog の商品情報}（題名・表紙用）
    """
    prod = catalog.get("product") or {}
    children = [
        r for r in prod.get("relationships") or []
        if r.get("relationship_to_product") == "child" and r.get("asin")
    ]
    children.sort(key=_seq_key)
    items = []
    for r in children:
        p = products.get(r["asin"]) or {}
        items.append({
            "asin": r["asin"],
            "sequence": r.get("sequence"),
            "title": p.get("title") or r.get("title"),
            "cover": _cover(p),
            "release_date": p.get("release_date") or r.get("release_date"),
        })
    return {"asin": series_asin, "title": prod.get("title") or fallback_title, "items": items}


def mark_series_seen(state: dict, today: str) -> None:
    """シリーズの各巻を初めて見つけた日を覚える（新刊のお知らせ用）。

    初めて動かしたときに今ある巻は全部「前から有る」扱いにして、いっせいに新刊扱いになるのを防ぐ。
    """
    first = "series_item_seen" not in state
    seen = state.setdefault("series_item_seen", {})
    for s in (state.get("series") or {}).values():
        for it in s.get("items") or []:
            if it.get("asin") and it["asin"] not in seen:
                seen[it["asin"]] = "0000-00-00" if first else today
