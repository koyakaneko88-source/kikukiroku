import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kiroku import normalize_item, update_state, to_jst_date


def item(asin="A1", pct=0, finished=False, **kw):
    base = {
        "asin": asin,
        "title": "本のタイトル",
        "authors": [{"name": "著者A"}],
        "narrators": [{"name": "読み手B"}],
        "series": [{"title": "シリーズX", "sequence": "2"}],
        "runtime_length_min": 605,
        "product_images": {"500": "https://example.com/c.jpg"},
        "category_ladders": [{"ladder": [{"name": "文学・フィクション"}, {"name": "日本文学"}]}],
        "purchase_date": "2026-11-30T15:30:00.000Z",
        "percent_complete": pct,
        "is_finished": finished,
    }
    base.update(kw)
    return base


def test_normalize_extracts_details():
    b = normalize_item(item())
    assert b["authors"] == ["著者A"]
    assert b["narrators"] == ["読み手B"]
    assert b["series"] == [{"title": "シリーズX", "sequence": "2"}]
    assert b["genres"] == ["文学・フィクション", "日本文学"]
    assert b["length_min"] == 605
    assert b["cover"] == "https://example.com/c.jpg"
    assert b["purchase_date"] == "2026-12-01"  # JST


def test_to_jst_date_handles_audible_formats():
    assert to_jst_date("2026-12-10 16:00:00.123") == "2026-12-11"
    assert to_jst_date("2026-12-10T01:00:00Z") == "2026-12-10"
    assert to_jst_date(None) is None


def test_first_run_marks_in_progress_books_as_before_tracking():
    state = update_state({}, [item(pct=40)], {"A1": "2026-12-12 03:00:00"}, "2026-12-13")
    b = state["books"]["A1"]
    assert state["tracking_since"] == "2026-12-13"
    assert b["started"] is None
    assert b["started_before_tracking"] is True
    assert b["listened_days"] == ["2026-12-12"]


def test_first_run_unstarted_book_has_no_start():
    state = update_state({}, [item(pct=0)], {}, "2026-12-13")
    b = state["books"]["A1"]
    assert b["started"] is None
    assert b["started_before_tracking"] is False
    assert b["listened_days"] == []


def test_later_run_records_start_when_progress_moves():
    state = update_state({}, [item(pct=0)], {}, "2026-12-13")
    state = update_state(state, [item(pct=3)], {"A1": "2026-12-14 12:00:00"}, "2026-12-15")
    b = state["books"]["A1"]
    assert b["started"] == "2026-12-14"
    assert b["listened_days"] == ["2026-12-14"]


def test_new_book_started_after_tracking_uses_today_without_position():
    state = update_state({}, [], {}, "2026-12-13")
    state = update_state(state, [item(asin="B2", pct=5)], {}, "2026-12-16")
    assert state["books"]["B2"]["started"] == "2026-12-16"


def test_listened_days_accumulate_without_duplicates():
    state = update_state({}, [item(pct=10)], {"A1": "2026-12-12 03:00:00"}, "2026-12-13")
    state = update_state(state, [item(pct=20)], {"A1": "2026-12-12 05:00:00"}, "2026-12-13")
    state = update_state(state, [item(pct=30)], {"A1": "2026-12-14 05:00:00"}, "2026-12-14")
    assert state["books"]["A1"]["listened_days"] == ["2026-12-12", "2026-12-14"]


def test_finished_date_recorded_once():
    state = update_state({}, [item(pct=0)], {}, "2026-12-13")
    state = update_state(state, [item(pct=100, finished=True)], {"A1": "2026-12-15 10:00:00"}, "2026-12-16")
    state = update_state(state, [item(pct=100, finished=True)], {"A1": "2026-12-15 10:00:00"}, "2026-12-20")
    assert state["books"]["A1"]["finished_at"] == "2026-12-15"


def test_finished_before_tracking_without_date():
    state = update_state({}, [item(pct=100, finished=True)], {}, "2026-12-13")
    b = state["books"]["A1"]
    assert b["finished"] is True
    assert b["finished_at"] is None
    assert b["started_before_tracking"] is True


def test_finished_at_from_api_listening_status():
    it = item(pct=100, finished=True, listening_status={"finished_at_timestamp": "2026-10-01T12:00:00Z"})
    state = update_state({}, [it], {}, "2026-12-13")
    assert state["books"]["A1"]["finished_at"] == "2026-10-01"


def test_books_removed_from_library_are_kept():
    state = update_state({}, [item(pct=50)], {}, "2026-12-13")
    state = update_state(state, [], {}, "2026-12-14")
    assert "A1" in state["books"]


from kiroku import merge_daily_stats, merge_monthly_stats, build_series


def test_normalize_keeps_series_asin():
    b = normalize_item(item(series=[{"asin": "S1", "title": "シリーズX", "sequence": "2"}]))
    assert b["series"] == [{"asin": "S1", "title": "シリーズX", "sequence": "2"}]


def test_merge_daily_stats_converts_ms_to_minutes_and_keeps_old():
    state = {"daily_minutes": {"2026-11-01": 30}}
    resp = {"aggregated_daily_listening_stats": [
        {"interval_identifier": "2026-12-12", "aggregated_sum": 5_400_000},
        {"interval_identifier": "2026-12-13", "aggregated_sum": 0},
    ]}
    merge_daily_stats(state, resp)
    assert state["daily_minutes"] == {"2026-11-01": 30, "2026-12-12": 90}


def test_merge_monthly_stats():
    state = {}
    resp = {"aggregated_monthly_listening_stats": [
        {"interval_identifier": "2026-11", "aggregated_sum": 36_000_000},
        {"interval_identifier": "2026-12", "aggregated_sum": 60_000},
    ]}
    merge_monthly_stats(state, resp)
    assert state["monthly_minutes"] == {"2026-11": 600, "2026-12": 1}


def test_build_series_orders_children_and_fills_titles():
    catalog = {"product": {"title": "シリーズX", "relationships": [
        {"asin": "B3", "relationship_to_product": "child", "relationship_type": "series", "sequence": "3", "sort": "3"},
        {"asin": "B1", "relationship_to_product": "child", "relationship_type": "series", "sequence": "1", "sort": "1"},
        {"asin": "P0", "relationship_to_product": "parent", "relationship_type": "series"},
    ]}}
    products = {"B3": {"title": "三巻", "product_images": {"500": "c3"}}}
    s = build_series("S1", catalog, products, fallback_title="X")
    assert s["title"] == "シリーズX"
    assert [v["asin"] for v in s["items"]] == ["B1", "B3"]
    assert s["items"][1] == {"asin": "B3", "sequence": "3", "title": "三巻", "cover": "c3", "release_date": None}


def test_dominant_color_skips_white_margin():
    from PIL import Image
    from spine_colors import dominant_color
    im = Image.new("RGB", (100, 100), (250, 250, 250))
    for x in range(10, 90):
        for y in range(30, 100):
            im.putpixel((x, y), (30, 60, 140))
    r, g, b = dominant_color(im)
    assert b > r and b > 100


def test_spine_style_text_contrast():
    from spine_colors import spine_style
    dark = spine_style((20, 20, 30))
    light = spine_style((240, 220, 120))
    assert dark["fg"] == "#f3e7cc"
    assert light["fg"] == "#2a1d12"
    assert dark["bg"].startswith("#") and len(dark["bg"]) == 7


def test_book_appearing_later_with_old_listening_is_before_tracking():
    # 記録開始後に初めてライブラリに現れた本（アーカイブから戻した本など）
    state = update_state({}, [item(asin="A1", pct=10)], {}, "2026-12-13")
    state = update_state(state, [item(asin="A1", pct=10), item(asin="OLD", pct=100, finished=True)],
                         {"OLD": "2025-06-14 10:00:00"}, "2026-12-14")
    b = state["books"]["OLD"]
    assert b["started"] is None and b["started_before_tracking"] is True
    assert b["finished_at"] == "2025-06-14"  # 今日ではなく最後に聴いた日


def test_finished_at_falls_back_to_last_listened_on_first_run():
    state = update_state({}, [item(pct=100, finished=True)], {"A1": "2026-03-01 10:00:00"}, "2026-12-13")
    assert state["books"]["A1"]["finished_at"] == "2026-03-01"


def test_repair_impossible_dates_in_existing_state():
    bad = {"tracking_since": "2026-12-13", "books": {"A1": {
        "asin": "A1", "started": "2025-06-14", "started_before_tracking": False, "finished": True,
        "finished_at": "2026-12-13", "last_listened": "2025-06-14", "listened_days": ["2025-06-14"], "first_seen": "2026-12-13"}}}
    state = update_state(bad, [item(pct=100, finished=True)], {"A1": "2025-06-14 10:00:00"}, "2026-12-23")
    b = state["books"]["A1"]
    assert b["finished_at"] == "2025-06-14"
    assert b["started"] is None and b["started_before_tracking"] is True


def test_normal_start_after_tracking_is_kept():
    state = update_state({}, [item(pct=0)], {}, "2026-12-13")
    state = update_state(state, [item(pct=40)], {"A1": "2026-12-16 10:00:00"}, "2026-12-17")
    state = update_state(state, [item(pct=100, finished=True)], {"A1": "2026-12-21 10:00:00"}, "2026-12-22")
    b = state["books"]["A1"]
    assert b["started"] == "2026-12-16" and b["finished_at"] == "2026-12-21"


from kiroku import mark_series_seen


def test_build_series_keeps_release_date():
    catalog = {"product": {"title": "S", "relationships": [
        {"asin": "N5", "relationship_to_product": "child", "sequence": "5", "sort": "5"}]}}
    s = build_series("S1", catalog, {"N5": {"title": "五巻", "release_date": "2026-12-20"}})
    assert s["items"][0]["release_date"] == "2026-12-20"


def test_mark_series_seen_first_time_marks_everything_old():
    state = {"series": {"S1": {"items": [{"asin": "B1"}, {"asin": "B2"}]}}}
    mark_series_seen(state, "2026-12-23")
    assert state["series_item_seen"] == {"B1": "0000-00-00", "B2": "0000-00-00"}


def test_mark_series_seen_records_new_volume_date():
    state = {"series": {"S1": {"items": [{"asin": "B1"}, {"asin": "B9"}]}}, "series_item_seen": {"B1": "0000-00-00"}}
    mark_series_seen(state, "2026-12-23")
    assert state["series_item_seen"]["B9"] == "2026-12-23"
    assert state["series_item_seen"]["B1"] == "0000-00-00"


def test_spine_palette_has_band_and_accent_distinct_from_bg():
    from PIL import Image
    from spine_colors import spine_palette
    im = Image.new("RGB", (100, 100), (30, 60, 140))
    for x in range(100):
        for y in range(70, 100):
            im.putpixel((x, y), (200, 60, 70))
    for x in range(40, 60):
        for y in range(10, 30):
            im.putpixel((x, y), (240, 210, 60))
    sp = spine_palette(im)
    for k in ("bg", "fg", "foil", "band", "accent"):
        assert sp[k].startswith("#") and len(sp[k]) == 7
    assert sp["band"] != sp["bg"]


def test_spine_palette_single_color_cover_still_has_band():
    from PIL import Image
    from spine_colors import spine_palette
    sp = spine_palette(Image.new("RGB", (50, 50), (40, 40, 40)))
    assert sp["band"] != sp["bg"]
