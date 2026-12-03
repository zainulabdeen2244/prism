"""Real photos and place facts (free, no API key).

Photos: Openverse (openverse.org: millions of Creative Commons photos from Flickr and others)
is best for products, food and things; Wikipedia/Commons is best for named places and
landmarks. search_photos() asks the better one first and the other if it finds too little.
Used by the find_images tool (photos for the apps PRISM builds) and by the chat's
interactive answers (SearchImage, MapView) through /api/image-search, /api/wiki and
/api/street-route. The Wikipedia part is ported from open-intelligent-ui (MIT).
"""

import re
import threading
import time
from collections import OrderedDict
from urllib.parse import quote

import httpx

HEADERS = {"User-Agent": "PRISM app builder (https://github.com/thesysdev/open-intelligent-ui port)"}
TIMEOUT = 8.0
SKIP = re.compile(r"\.svg|icon|logo|\bmap\b|_map|flag|seal|coat[_ ]of[_ ]arms|signature|diagram", re.I)
MAX_IMAGES = 4


class _Cache:
    """Small in-memory LRU; only successful answers are kept."""

    def __init__(self, size: int = 500):
        self.size, self.data, self.lock = size, OrderedDict(), threading.Lock()

    def get(self, key):
        with self.lock:
            if key in self.data:
                self.data.move_to_end(key)
                return self.data[key]
        return None

    def put(self, key, value):
        with self.lock:
            self.data[key] = value
            self.data.move_to_end(key)
            while len(self.data) > self.size:
                self.data.popitem(last=False)


_images, _wiki, _routes = _Cache(), _Cache(), _Cache(200)


class ImageSearchError(Exception):
    pass


def _get(url: str, params: dict | None = None, timeout: float = TIMEOUT, retry: bool = True) -> dict:
    for attempt in range(3 if retry else 1):  # Wikimedia often resets a connection: retry after a pause
        try:
            r = httpx.get(url, params=params, headers=HEADERS, timeout=timeout, follow_redirects=True)
            break
        except httpx.TimeoutException as e:
            raise ImageSearchError("timed out") from e  # slow: waiting again would only double the delay
        except httpx.HTTPError as e:
            if attempt == (2 if retry else 0):
                raise ImageSearchError(str(e)) from e
            time.sleep(0.4 * (attempt + 1))
    if r.status_code == 404:
        return {}
    if r.status_code in (403, 429):
        raise ImageSearchError("too many photo searches for now (limit per minute/day)")
    if r.status_code >= 400:
        raise ImageSearchError(f"HTTP {r.status_code}")
    data = r.json()
    if isinstance(data, dict) and "error" in data:  # MediaWiki rate limits answer 200 + error
        raise ImageSearchError(str(data["error"])[:200])
    return data


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^\w]+", text.lower()) if len(w) > 3}


def _keep(url: str, seen: list[str]) -> bool:
    return isinstance(url, str) and url.startswith("https://") and not SKIP.search(url) and url not in seen


OPENVERSE = "https://api.openverse.org/v1/images/"
OPENVERSE_TIMEOUT = 20.0
AI_MADE = re.compile(r"dall[·\-. ]?e|midjourney|stable diffusion|ai[- ]generated|generative ai", re.I)  # new searches can take 10+ s there; repeated ones are cached and fast
_photos = _Cache()


# Words that describe how a photo looks, not what it shows ("wedding rings detail macro" must not
# match a fig leaf "macro" shot): they never count as a match.
STYLE_WORDS = {"photo", "photos", "image", "images", "picture", "portrait", "portraits", "closeup", "close",
               "macro", "detail", "details", "shot", "shots", "golden", "hour", "view", "background", "scene",
               "beautiful", "modern", "aesthetic", "style", "stock", "high", "quality", "light", "lighting"}


def _subject(q: str) -> set[str]:
    words = _words(q)
    return (words - STYLE_WORDS) or words


def _needed(wanted: set[str]) -> int:
    """How many subject words a photo must match: half of them, rounded up (1 of 2, 2 of 3 or 4)."""
    return max(1, -(-len(wanted) // 2))


class _Budget:
    """Openverse allows 20 anonymous searches a minute: stay under it, and after a refusal (403/429)
    leave it alone for a minute instead of retrying into the limit."""

    def __init__(self, per_minute: int = 17):
        self.per_minute, self.times, self.blocked_until, self.lock = per_minute, [], 0.0, threading.Lock()

    def take(self) -> bool:
        with self.lock:
            now = time.time()
            if now < self.blocked_until:
                return False
            self.times = [t for t in self.times if now - t < 60]
            if len(self.times) >= self.per_minute:
                return False
            self.times.append(now)
            return True

    def block(self):
        with self.lock:
            self.blocked_until = time.time() + 60


_openverse_budget = _Budget()


def _openverse(q: str) -> list[dict]:
    """Creative Commons photos whose title fits the query best, as {url, title, credit}."""
    if not _openverse_budget.take():
        raise ImageSearchError("Openverse is busy (search limit)")
    try:
        data = _get(OPENVERSE, {"q": q, "page_size": "20", "category": "photograph", "mature": "false"},
                    OPENVERSE_TIMEOUT, retry=False)
    except ImageSearchError as e:
        if "too many" in str(e):
            _openverse_budget.block()
        raise
    wanted = _subject(q)
    need = _needed(wanted)
    ranked = []
    for r in data.get("results") or []:
        url, w, h = r.get("url") or "", r.get("width") or 0, r.get("height") or 0
        if not url.startswith("https://") or SKIP.search(url) or (w and w < 500) or (w and h and not 0.5 <= w / h <= 2.2):
            continue
        title = " ".join(str(r.get("title") or "").split())[:80]
        if AI_MADE.search(title) or any(AI_MADE.search(t.get("name", "")) for t in r.get("tags") or []):
            continue  # real photos only, not AI-generated pictures
        in_title = wanted & _words(title)
        in_tags = wanted & {w for t in r.get("tags") or [] for w in _words(str(t.get("name", "")))}
        if len(in_title | in_tags) < need:
            continue  # too little in common with the query: likely the wrong thing
        score = len(in_title) + len(in_tags - in_title) * 0.5
        lic = f"CC {str(r.get('license', '')).upper()} {r.get('license_version') or ''}".strip()
        if r.get("license") in ("cc0", "pdm"):
            lic = "public domain"
        credit = f"{title or 'Photo'}" + (f" by {r['creator']}" if r.get("creator") else "") + f", {lic}"
        ranked.append((-score, len(ranked), {"url": url, "title": title, "credit": credit}))
    return [item for *_, item in sorted(ranked)]


PEXELS = "https://api.pexels.com/v1/search"


def _pexels(q: str) -> list[dict]:
    """Pexels photos (needs PEXELS_API_KEY): fast, high quality, free to use; credit the photographer."""
    import config
    if not config.PEXELS_API_KEY:
        return []
    try:
        r = httpx.get(PEXELS, params={"query": q, "per_page": "15"}, timeout=10,
                      headers={**HEADERS, "Authorization": config.PEXELS_API_KEY})
    except httpx.HTTPError as e:
        raise ImageSearchError(f"Pexels: {e}") from e
    if r.status_code == 429:
        raise ImageSearchError("Pexels: too many photo searches this hour")
    if r.status_code >= 400:
        raise ImageSearchError(f"Pexels: HTTP {r.status_code}")
    wanted = _subject(q)
    ranked = []
    for p in r.json().get("photos") or []:
        url = (p.get("src") or {}).get("large") or ""
        alt = " ".join(str(p.get("alt") or "").split())[:80]
        if not url.startswith("https://"):
            continue
        # Pexels' own search is good; its alt text decides the order when it describes the photo.
        score = len(wanted & _words(alt))
        credit = f"{alt or 'Photo'} by {p.get('photographer') or 'unknown'} on Pexels"
        ranked.append((-score, len(ranked), {"url": url, "title": alt, "credit": credit}))
    return [item for *_, item in sorted(ranked)]


def photo_source() -> str:
    import config
    return "pexels" if config.PEXELS_API_KEY else "openverse"


def _is_place(q: str) -> bool:
    """Named places/landmarks ("Badshahi Mosque", "Hanna Lake Quetta") start with capitals."""
    words = [w for w in q.split() if w[:1].isalpha()]
    return bool(words) and sum(w[0].isupper() for w in words) >= max(1, len(words) // 2 + 1)


def search_photos(query: str, limit: int = MAX_IMAGES) -> list[dict]:
    """Up to `limit` photos {url, title, credit}: the better source first, the other as backup."""
    q = " ".join(query.split())[:200]
    if len(q) < 2:
        return []
    cached = _photos.get(q.lower())
    if cached is not None:
        return cached[:limit]
    place = _is_place(q)
    words = q.split()
    shorter = " ".join(words[-2:]) if len(words) > 2 else ""  # "cotton throw blanket" -> "throw blanket"
    # Places: Wikipedia, then Openverse. Things: Openverse (then a shorter query); Wikimedia only
    # if that found nothing at all, because its search returns unrelated photos for objects.
    if place:
        steps = [(_wikimedia_photos, q), (_pexels, q), (_openverse, q)]
    else:
        steps = [(_pexels, q), (_openverse, q), (_openverse, shorter), (_wikimedia_named, q)]
    found: list[dict] = []
    errors = []
    for source, text in steps:
        if not text or len(found) >= (min(limit, 3) if place else 1):
            continue
        try:
            for item in source(text):
                if item["url"] not in {f["url"] for f in found}:
                    found.append(item)
        except ImageSearchError as e:
            errors.append(str(e))
    if not found and errors:
        raise ImageSearchError("; ".join(errors))
    found = found[:8]
    _photos.put(q.lower(), found)
    return found[:limit]


def search_images(query: str, limit: int = MAX_IMAGES) -> list[str]:
    """Photo URLs only (the chat's SearchImage and photo viewer)."""
    return [p["url"] for p in search_photos(query, limit)]


def _wikimedia_photos(q: str) -> list[dict]:
    return [{"url": u, "title": "", "credit": "Wikimedia Commons"} for u in _wikimedia(q)]


def _wikimedia_named(q: str) -> list[dict]:
    """For objects: only files whose name shares a word with the query ("Jute_-_Kolkata.jpg"
    for "jute rug"; not "Lautrec_in_bed.jpg" for "throw blanket")."""
    wanted = _subject(q)
    return [p for p in _wikimedia_photos(q) if wanted & _words(p["url"].rsplit("/", 1)[-1].replace("_", " "))]


def _wikimedia(q: str) -> list[str]:
    """Lead photos of matching Wikipedia articles, then Wikimedia Commons files."""
    cached = _images.get(q.lower())
    if cached is not None:
        return cached
    found: list[str] = []
    # 1. Lead photos of Wikipedia articles whose title shares a word with the query.
    data = _get("https://en.wikipedia.org/w/api.php", {
        "action": "query", "format": "json", "formatversion": "2", "generator": "search",
        "gsrsearch": q, "gsrlimit": "6", "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": "960",
    })
    wanted = _words(q)
    for page in (data.get("query") or {}).get("pages", []):
        url = (page.get("thumbnail") or {}).get("source")
        if wanted & _words(page.get("title", "")) and _keep(url, found):
            found.append(url)
    # 2. Wikimedia Commons files, with shorter queries if needed.
    words = q.split()
    for attempt in dict.fromkeys([q, " ".join(words[:3]), " ".join(words[:2])]):
        if len(found) >= 3 or not attempt:
            break
        try:
            data = _get("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "formatversion": "2", "generator": "search",
            "gsrsearch": f"{attempt} filetype:bitmap", "gsrnamespace": "6", "gsrlimit": "6",
            "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": "960",
            })
        except ImageSearchError:
            if found:
                break  # keep what Wikipedia already gave
            raise
        for page in (data.get("query") or {}).get("pages", []):
            info = (page.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if str(info.get("mime", "")).startswith("image/") and _keep(url, found):
                found.append(url)
    found = found[:MAX_IMAGES]
    _images.put(q.lower(), found)
    return found


def wiki_place(title: str) -> dict:
    """Coordinates, up to 3 photos, a short summary and the link of the Wikipedia article
    with this exact title."""
    t = title.strip()[:200]
    if not t:
        return {"photos": []}
    cached = _wiki.get(t.lower())
    if cached is not None:
        return cached
    slug = quote(t.replace(" ", "_"), safe="")
    summary = _get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}")
    media = _get(f"https://en.wikipedia.org/api/rest_v1/page/media-list/{slug}")
    photos: list[str] = []
    lead = (summary.get("thumbnail") or {}).get("source")
    if _keep(lead, photos):
        photos.append(lead)
    for item in media.get("items", []):
        if item.get("type") != "image" or not item.get("srcset"):
            continue
        url = item["srcset"][-1].get("src", "")
        url = "https:" + url if url.startswith("//") else url
        name = re.sub(r"^\d+px-", "", url.split("?")[0].rsplit("/", 1)[-1])
        if _keep(url, photos) and not any(name in p for p in photos):
            photos.append(url)
        if len(photos) >= 3:
            break
    coords = summary.get("coordinates") or {}
    result = {"photos": photos[:3]}
    if summary.get("type") == "standard":  # a real article, not a disambiguation page
        result.update(extract=(summary.get("extract") or "")[:600], description=summary.get("description") or "",
                      url=((summary.get("content_urls") or {}).get("desktop") or {}).get("page") or "")
    if "lat" in coords and "lon" in coords:
        result.update(lat=coords["lat"], lng=coords["lon"])
    _wiki.put(t.lower(), result)
    return result


def street_route(points: list[tuple[float, float]]) -> list[list[float]]:
    """Road path through the points (lat, lng) from the public OSRM demo server: [[lng, lat], ...]."""
    if len(points) < 2 or len(points) > 12:
        return []
    key = ";".join(f"{lng:.5f},{lat:.5f}" for lat, lng in points)
    cached = _routes.get(key)
    if cached is not None:
        return cached
    data = _get(f"https://router.project-osrm.org/route/v1/driving/{key}",
                {"overview": "full", "geometries": "geojson"})
    routes = data.get("routes") or []
    coords = routes[0]["geometry"]["coordinates"] if routes else []
    _routes.put(key, coords)
    return coords


# ---- making sure apps use real, fitting photos (find_images, write_file, edit_file) ----------

# Placeholder and random-image services: the photos never match the app.
PLACEHOLDER = re.compile(
    r"https?://(?:[\w-]+\.)*(?:picsum\.photos|placehold\.(?:co|it)|via\.placeholder\.com|placeholder\.com|"
    r"dummyimage\.com|placekitten\.com|placeimg\.com|fakeimg\.pl|loremflickr\.com|source\.unsplash\.com|"
    r"lorempixel\.com|placebear\.com|baconmockup\.com)[^\s\"'`)<>]*", re.I)
_URL = re.compile(r"https?://[^\s\"'`)<>]+")
TEXT_FILES = {".html", ".htm", ".js", ".mjs", ".css", ".json", ".md"}


def placeholder_note(text: str) -> str:
    """A short warning for the model when a file still uses placeholder images."""
    found = PLACEHOLDER.findall(text)
    if not found:
        return ""
    hosts = sorted({re.sub(r"^https?://(?:www\.)?", "", u).split("/")[0] for u in found})
    return (f"\nWarning: {len(found)} placeholder image(s) ({', '.join(hosts)}) do not match the app. "
            "Replace them with real photos: one find_images call with every item.")


def used_urls(workspace) -> set[str]:
    """Every URL already in the project's text files (so the same photo is not used twice)."""
    out: set[str] = set()
    for p in workspace.rglob("*"):
        if p.suffix.lower() in TEXT_FILES and p.is_file() and "node_modules" not in p.parts:
            try:
                out.update(_URL.findall(p.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                continue
    return out


SEARCH_DEADLINE = 35.0  # seconds for one find_images call; slower searches count as "none"


def search_many(queries: list[str], exclude: set[str] = frozenset(), workers: int | None = None,
                deadline: float = SEARCH_DEADLINE) -> list[tuple[str, dict | None, str]]:
    """The best photo for each query, all different and not already used: [(query, photo|None, error)].
    Searches run a few at a time (Openverse allows 20 a minute) and stop at the deadline."""
    from concurrent.futures import ThreadPoolExecutor, wait

    def one(q):
        try:
            return q, search_photos(q, 8), ""
        except ImageSearchError as e:
            return q, [], str(e)

    workers = workers or (4 if photo_source() == "pexels" else 2)  # Openverse fails with many at once
    pool = ThreadPoolExecutor(max(1, min(workers, len(queries))))
    futures = [pool.submit(one, q) for q in queries]
    wait(futures, timeout=deadline)
    pool.shutdown(wait=False, cancel_futures=True)  # late searches still fill the cache for next time
    results = [f.result() if f.done() and not f.cancelled() else (q, [], "too slow")
               for q, f in zip(queries, futures)]
    taken = set(exclude)
    out = []
    for q, options, error in results:
        choice = next((p for p in options if p["url"] not in taken), None)
        if choice:
            taken.add(choice["url"])
        out.append((q, choice, error))
    return out
