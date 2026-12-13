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
            {"title": s.get("title"), "sequence": s.get("sequence")}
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

        if has_progress and rec["started"] is None and not rec["started_before_tracking"]:
            if first_run:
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
            elif not first_run and not prev_finished:
                rec["finished_at"] = min(d for d in (last_day, today) if d)

        if last_day:
            rec["last_listened"] = max(rec.get("last_listened") or last_day, last_day)

        books[asin] = rec

    state["updated_at"] = today
    return state
