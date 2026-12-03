"""Photos, places and street routes for interactive answers (and the find_images tool).
Free sources, no API keys: Wikipedia, Wikimedia Commons, OSRM. See core/images.py."""

from fastapi import APIRouter, HTTPException, Query

from core.images import ImageSearchError, search_images, street_route, wiki_place

router = APIRouter(prefix="/api")
CACHE = {"Cache-Control": "public, max-age=3600"}


@router.get("/image-search")
def image_search(q: str = Query(min_length=2, max_length=200)):
    try:
        return {"images": search_images(q)}
    except ImageSearchError as e:
        raise HTTPException(502, "Image search unavailable") from e


@router.get("/wiki")
def wiki(title: str = Query(min_length=1, max_length=200)):
    try:
        return wiki_place(title)
    except ImageSearchError as e:
        raise HTTPException(502, "Wikipedia unavailable") from e


@router.get("/street-route")
def route(coords: str = Query(description="lng,lat;lng,lat;... (2-12 stops)")):
    """Road path through the stops, as the map component expects: {points: [[lat, lng], ...]}."""
    try:
        pts = [tuple(float(v) for v in pair.split(",")) for pair in coords.split(";") if pair.strip()]
        if not 2 <= len(pts) <= 12 or any(len(p) != 2 for p in pts):
            raise ValueError
    except ValueError as e:
        raise HTTPException(400, "coords must be 2-12 lng,lat pairs") from e
    try:
        path = street_route([(lat, lng) for lng, lat in pts])
    except ImageSearchError as e:
        raise HTTPException(502, "Street routing unavailable") from e
    return {"points": [[lat, lng] for lng, lat in path]}
