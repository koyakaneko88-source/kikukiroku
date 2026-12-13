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

from kiroku import JST, update_state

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


def build_page(state: dict) -> None:
    html = TEMPLATE.read_text(encoding="utf-8")
    data = json.dumps(state, ensure_ascii=False).replace("</", "<\\/")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html.replace("/*__DATA__*/null", data), encoding="utf-8")
    for f in ASSETS.glob("*"):
        shutil.copy(f, OUT.parent / f.name)
    print(f"ページを作成: {OUT}")


def main() -> None:
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if "--build" not in sys.argv:
        import audible

        with audible.Client(auth=load_auth()) as client:
            items = fetch_library(client)
            # 聴いていない本は再生日時が無いので、進み具合のある本だけ問い合わせる
            asins = [it["asin"] for it in items if (it.get("percent_complete") or 0) > 0 or it.get("is_finished")]
            positions = fetch_last_positions(client, asins)
        today = dt.datetime.now(JST).date().isoformat()
        state = update_state(state, items, positions, today)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(items)} 冊を取得しました（{today}）")
    build_page(state)


if __name__ == "__main__":
    main()
