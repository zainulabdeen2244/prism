from core.images import search_many, used_urls

from .base import Tool, ToolContext, ToolError, ToolResult

MAX_QUERIES = 12
MAX_CALLS = 2  # photo searches per reply: then build with what was found


class FindImages(Tool):
    name = "find_images"
    description = ("Real photos for the app. One call with every item that needs a photo, each named plainly "
                   "('linen apron', 'Badshahi Mosque'); a hero as a scene ('bread on bakery shelves'). Never placeholder URLs.")
    parameters = {
        "queries": {"type": "array", "items": {"type": "string"}, "description": "What each photo shows, 2-4 words"},
    }
    required = ["queries"]

    def run(self, ctx: ToolContext, queries: list[str] | str | None = None, query: str | None = None, count=None) -> ToolResult:
        if isinstance(queries, str):
            queries = [queries]
        items = [" ".join(str(q).split()) for q in (queries or ([query] if query else [])) if str(q).strip()]
        items = list(dict.fromkeys(items))[:MAX_QUERIES]
        if not items:
            raise ToolError("Give queries: a list of things to photograph")
        calls = ctx.counters.get("find_images", 0)
        if calls >= MAX_CALLS:
            return ToolResult(True, "Photo search limit for this reply reached. Build now with the photos you have; "
                                    "reuse one of them or leave out a photo where you have none.")
        ctx.counters["find_images"] = calls + 1
        given = ctx.counters.setdefault("photos_given", set())  # earlier searches in this reply
        results = search_many(items, used_urls(ctx.workspace) | given)
        given.update(photo["url"] for _, photo, _ in results if photo)
        if all(error for _, photo, error in results if not photo) and not any(photo for _, photo, _ in results):
            errors = {e for _, _, e in results if e}
            if errors:
                raise ToolError(f"Photo search failed ({'; '.join(errors)}). Don't retry now: keep the current images and tell the user.")
        lines = []
        for q, photo, error in results:
            if photo:
                lines.append(f"- {q}: {photo['url']}  ({photo['credit']})")
            else:
                lines.append(f"- {q}: none{' (search failed)' if error else ''}")
        missing = sum(1 for _, photo, _ in results if not photo)
        tail = ("\nUse these now. For a 'none', search once more with simpler words, or reuse a photo above."
                if missing and calls + 1 < MAX_CALLS else "\nUse these now and build.")
        return ToolResult(True, "Photos, all different (hotlink with <img src>; credit them in the footer):\n"
                          + "\n".join(lines) + tail)
