"""Photo search: the right source for the query, relevant photos only (no network)."""

import core.images as images


def fake_openverse(results):
    def get(url, params=None, timeout=None, retry=True):
        assert url == images.OPENVERSE
        return {"results": results}
    return get


def photo(title, url, w=1024, h=768, **extra):
    return {"title": title, "url": url, "width": w, "height": h, "license": "by", "license_version": "2.0",
            "creator": "Ann", "tags": [], **extra}


def test_openverse_keeps_relevant_photos_best_first(monkeypatch):
    monkeypatch.setattr(images, "_get", fake_openverse([
        photo("TEDx conference stage", "https://x/ted.jpg"),               # nothing in common: dropped
        photo("Ceramic mug", "https://x/mug.jpg"),
        photo("Handmade ceramic coffee mug", "https://x/best.jpg"),        # most words in common: first
        photo("Ceramic mug tiny", "https://x/tiny.jpg", w=300, h=300),     # too small: dropped
        photo("Ceramic mug banner", "https://x/wide.jpg", w=3000, h=500),  # too wide: dropped
    ]))
    found = images._openverse("handmade ceramic mug")
    assert [p["url"] for p in found] == ["https://x/best.jpg", "https://x/mug.jpg"]
    assert found[0]["credit"] == "Handmade ceramic coffee mug by Ann, CC BY 2.0"


def test_places_ask_wikipedia_first_things_ask_openverse(monkeypatch):
    calls = []
    monkeypatch.setattr(images, "_photos", images._Cache())
    monkeypatch.setattr(images, "_wikimedia_photos", lambda q: calls.append(("wiki", q)) or [{"url": "https://w/1.jpg", "title": "", "credit": "Wikimedia Commons"}] * 0)
    monkeypatch.setattr(images, "_wikimedia_named", lambda q: calls.append(("wiki-named", q)) or [])
    monkeypatch.setattr(images, "_openverse", lambda q: calls.append(("openverse", q)) or [])
    images.search_photos("Badshahi Mosque Lahore")
    assert calls[0] == ("wiki", "Badshahi Mosque Lahore")
    calls.clear()
    images.search_photos("cotton throw blanket")
    assert calls == [("openverse", "cotton throw blanket"), ("openverse", "throw blanket"), ("wiki-named", "cotton throw blanket")]


def test_wikimedia_fallback_for_objects_needs_a_matching_file_name(monkeypatch):
    monkeypatch.setattr(images, "_wikimedia", lambda q: [
        "https://upload.wikimedia.org/a/Lautrec_in_bed_1893.jpg", "https://upload.wikimedia.org/b/Wool_blanket_red.jpg"])
    assert [p["url"] for p in images._wikimedia_named("throw blanket")] == ["https://upload.wikimedia.org/b/Wool_blanket_red.jpg"]


def test_placeholder_images_are_flagged(ctx, workspace):
    import json
    from tools.registry import ToolRegistry
    reg = ToolRegistry()
    html = '<img src="https://picsum.photos/seed/a/600"><img src="https://placehold.co/400x300">'
    out = reg.execute("write_file", json.dumps({"path": "index.html", "content": html}), ctx).output
    assert "2 placeholder image(s) (picsum.photos, placehold.co)" in out and "find_images" in out
    out = reg.execute("write_file", json.dumps({"path": "ok.html", "content": '<img src="https://live.staticflickr.com/1/a_b.jpg">'}), ctx).output
    assert "placeholder" not in out
    # An edit that leaves one placeholder still warns; the last one removed: no warning.
    out = reg.execute("edit_file", json.dumps({"path": "index.html", "old_text": "https://placehold.co/400x300",
                                               "new_text": "https://live.staticflickr.com/2/c.jpg"}), ctx).output
    assert "1 placeholder image(s)" in out
    out = reg.execute("edit_file", json.dumps({"path": "index.html", "old_text": "https://picsum.photos/seed/a/600",
                                               "new_text": "https://live.staticflickr.com/3/d.jpg"}), ctx).output
    assert "placeholder" not in out


def test_search_many_gives_different_unused_photos(monkeypatch):
    shared = [{"url": f"https://x/{n}.jpg", "title": n, "credit": n} for n in ("a", "b", "c")]
    monkeypatch.setattr(images, "search_photos", lambda q, limit=8: shared)
    results = images.search_many(["towels", "rug", "basket"], exclude={"https://x/a.jpg"})
    assert [p["url"] if p else None for _, p, _ in results] == ["https://x/b.jpg", "https://x/c.jpg", None]


def test_find_images_tool_skips_photos_already_in_the_project(ctx, workspace, monkeypatch):
    import json
    from tools.registry import ToolRegistry
    (workspace / "app.js").write_text('const img = "https://x/a.jpg";')
    monkeypatch.setattr(images, "search_photos", lambda q, limit=8: [
        {"url": "https://x/a.jpg", "title": q, "credit": "A, CC BY 2.0"}, {"url": f"https://x/{q}.jpg", "title": q, "credit": "B, CC BY 2.0"}])
    out = ToolRegistry().execute("find_images", json.dumps({"queries": ["mug", "rug", "mug"]}), ctx).output
    assert "- mug: https://x/mug.jpg" in out and "- rug: https://x/rug.jpg" in out
    assert "https://x/a.jpg" not in out and out.count("- mug") == 1


def test_style_words_do_not_make_a_match(monkeypatch):
    monkeypatch.setattr(images, "_openverse_budget", images._Budget())
    monkeypatch.setattr(images, "_get", fake_openverse([
        photo("Portrait of Astronaut Nick Hague", "https://x/nasa.jpg"),     # only "portrait": style word
        photo("G606 Fig Leaf Macro", "https://x/leaf.jpg"),                  # only "macro": style word
        photo("Wedding couple at golden hour", "https://x/couple.jpg"),
        photo("Gold wedding rings", "https://x/rings.jpg"),
    ]))
    couple = [p["url"] for p in images._openverse("wedding couple golden hour portrait")]
    assert couple[0] == "https://x/couple.jpg" and "https://x/nasa.jpg" not in couple  # best match first
    rings = [p["url"] for p in images._openverse("wedding rings detail macro")]
    assert rings[0] == "https://x/rings.jpg" and "https://x/leaf.jpg" not in rings


def test_openverse_budget_stops_before_the_limit_and_backs_off():
    budget = images._Budget(per_minute=3)
    assert [budget.take() for _ in range(4)] == [True, True, True, False]
    fresh = images._Budget()
    fresh.block()
    assert not fresh.take()


def test_at_most_two_photo_searches_per_reply(ctx, monkeypatch):
    import json
    from tools.registry import ToolRegistry
    monkeypatch.setattr(images, "search_photos", lambda q, limit=8: [{"url": f"https://x/{q}.jpg", "title": q, "credit": "c"}])
    reg = ToolRegistry()
    first = reg.execute("find_images", json.dumps({"queries": ["cake"]}), ctx).output
    assert "https://x/cake.jpg" in first
    reg.execute("find_images", json.dumps({"queries": ["rings"]}), ctx)
    third = reg.execute("find_images", json.dumps({"queries": ["dress"]}), ctx).output
    assert "limit for this reply" in third and "https://x/dress.jpg" not in third


def test_slow_searches_stop_at_the_deadline(monkeypatch):
    import time as _time
    def slow(q, limit=8):
        if q == "slow":
            _time.sleep(2)
        return [{"url": f"https://x/{q}.jpg", "title": q, "credit": "c"}]
    monkeypatch.setattr(images, "search_photos", slow)
    t0 = _time.time()
    out = images.search_many(["fast", "slow"], deadline=0.5)
    assert _time.time() - t0 < 1.5
    assert out[0][1]["url"] == "https://x/fast.jpg" and out[1] == ("slow", None, "too slow")


def test_pexels_first_when_a_key_is_set(monkeypatch):
    import config
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")

    class Resp:
        status_code = 200
        def json(self):
            return {"photos": [
                {"alt": "Bride holding a bouquet of roses", "photographer": "Ann", "src": {"large": "https://p/1.jpg"}},
                {"alt": "Wedding bouquet", "photographer": "Bo", "src": {"large": "https://p/2.jpg"}}]}
    monkeypatch.setattr(images.httpx, "get", lambda *a, **k: Resp())
    found = images._pexels("bride holding bouquet")
    assert [p["url"] for p in found] == ["https://p/1.jpg", "https://p/2.jpg"]  # best alt match first
    assert found[0]["credit"] == "Bride holding a bouquet of roses by Ann on Pexels"
    assert images.photo_source() == "pexels"


def test_no_duplicate_photos_across_searches_in_one_reply(ctx, monkeypatch):
    import json
    from tools.registry import ToolRegistry
    same = [{"url": "https://x/1.jpg", "title": "t", "credit": "c"}, {"url": "https://x/2.jpg", "title": "t", "credit": "c"}]
    monkeypatch.setattr(images, "search_photos", lambda q, limit=8: same)
    reg = ToolRegistry()
    first = reg.execute("find_images", json.dumps({"queries": ["couple"]}), ctx).output
    second = reg.execute("find_images", json.dumps({"queries": ["couple walking"]}), ctx).output
    assert "https://x/1.jpg" in first and "https://x/1.jpg" not in second and "https://x/2.jpg" in second
