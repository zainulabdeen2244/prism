// PRISM addition: a full-screen photo viewer and a place card (opened from map pins).
// Both render into their own React root on <body>, so a card's overflow never clips them.
import "./viewer.css";

import { useEffect, useRef, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { withBase } from "../base-path";
import { searchImages } from "./media";

let root: Root | null = null;
let host: HTMLDivElement | null = null;

function show(node: React.ReactNode) {
  if (!host) {
    host = document.createElement("div");
    host.className = "iui-layer";
    document.body.append(host);
    root = createRoot(host);
  }
  root!.render(node);
}

function close() {
  root?.render(null);
}

/** Bigger Wikimedia thumbnail for the viewer (falls back to the original URL if it fails). */
function large(url: string): string {
  return /\/\/(upload|thumb)\.wikimedia\.org\//.test(url) ? url.replace(/\/(\d+)px-/, (m, px) => (Number(px) < 1280 ? "/1280px-" : m)) : url;
}

/** Where a photo comes from: the Commons file page for Wikimedia images, else the site. */
function source(url: string): { label: string; href: string } | null {
  try {
    const u = new URL(url);
    if (u.hostname.endsWith("wikimedia.org") && u.pathname.includes("/commons/")) {
      const parts = u.pathname.split("/");
      const file = decodeURIComponent(parts.includes("thumb") ? parts[parts.indexOf("thumb") + 3] : parts[parts.length - 1]);
      return { label: "commons.wikimedia.org", href: `https://commons.wikimedia.org/wiki/File:${encodeURIComponent(file)}` };
    }
    return { label: u.hostname.replace(/^www\./, ""), href: u.origin };
  } catch {
    return null;
  }
}

/** Escape closes; focus moves into the dialog and back to where it was. */
function useModal(ref: React.RefObject<HTMLElement | null>, onKey?: (e: KeyboardEvent) => void) {
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); close(); return; }
      onKey?.(e);
    };
    window.addEventListener("keydown", key, true);
    return () => { window.removeEventListener("keydown", key, true); previous?.focus?.(); };
  }, []);
}

const X = () => <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M5 5l10 10M15 5 5 15" /></svg>;
const Chevron = ({ left }: { left?: boolean }) => (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d={left ? "M12 4 6 10l6 6" : "m8 4 6 6-6 6"} /></svg>
);

function Lightbox({ images: first, index: start, query }: { images: string[]; index: number; query?: string }) {
  const [images, setImages] = useState(first);
  const [index, setIndex] = useState(start);
  const [broken, setBroken] = useState<string[]>([]);
  const ref = useRef<HTMLDivElement>(null);
  const count = images.length;
  const go = (step: number) => setIndex((i) => (i + step + count) % count);
  useModal(ref, (e) => {
    if (e.key === "ArrowRight") go(1);
    if (e.key === "ArrowLeft") go(-1);
  });
  // More photos of the same thing, after the ones already shown.
  useEffect(() => {
    if (!query) return;
    searchImages(query).then((more) => setImages((list) => [...new Set([...list, ...more])].slice(0, 12)));
  }, [query]);
  const url = images[index];
  const src = broken.includes(url) ? url : large(url);
  const from = source(url);
  return (
    <div className="iui-lightbox" role="dialog" aria-modal="true" aria-label={query || "Photo"} tabIndex={-1} ref={ref}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <button className="iui-lb-btn iui-lb-close" type="button" aria-label="Close" onClick={close}><X /></button>
      {count > 1 && <span className="iui-lb-count">{index + 1} / {count}</span>}
      <img key={src} className="iui-lb-img" src={src} alt={query || ""} referrerPolicy="no-referrer"
        onError={() => setBroken((b) => (b.includes(url) ? b : [...b, url]))} />
      {count > 1 && <button className="iui-lb-btn iui-lb-prev" type="button" aria-label="Previous photo" onClick={() => go(-1)}><Chevron left /></button>}
      {count > 1 && <button className="iui-lb-btn iui-lb-next" type="button" aria-label="Next photo" onClick={() => go(1)}><Chevron /></button>}
      {from && <a className="iui-lb-source" href={from.href} target="_blank" rel="noopener noreferrer">{from.label}</a>}
    </div>
  );
}

/** Opens the photo viewer at `index`; with `query`, more photos of it are added. */
export function openLightbox(images: string[], index = 0, query?: string) {
  const list = images.filter(Boolean);
  if (list.length) show(<Lightbox key={Date.now()} images={list} index={Math.min(index, list.length - 1)} query={query} />);
}

type Wiki = { photos?: string[]; extract?: string; description?: string; url?: string };
export type PlaceInfo = { label: string; lat: number; lng: number; category?: string; icon?: string | null };

function PlaceCard({ place }: { place: PlaceInfo }) {
  const [photos, setPhotos] = useState<string[] | null>(null);
  const [wiki, setWiki] = useState<Wiki>({});
  const ref = useRef<HTMLDivElement>(null);
  useModal(ref);
  useEffect(() => {
    let active = true;
    fetch(withBase(`/api/wiki?title=${encodeURIComponent(place.label)}`))
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}))
      .then((w: Wiki) => { if (active) setWiki(w); });
    searchImages(place.label).then((list) => { if (active) setPhotos(list); });
    return () => { active = false; };
  }, [place.label]);
  const all = [...new Set([...(wiki.photos ?? []), ...(photos ?? [])])];
  const shown = all.slice(0, 2);
  const directions = `https://www.google.com/maps/dir/?api=1&destination=${place.lat},${place.lng}`;
  const about = [place.category, wiki.description].filter(Boolean).join(" · ");
  return (
    <div className="iui-place-scrim" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div className="iui-place" role="dialog" aria-modal="true" aria-label={place.label} tabIndex={-1} ref={ref}>
        <button className="iui-lb-btn iui-place-close" type="button" aria-label="Close" onClick={close}><X /></button>
        <div className={`iui-place-photos${shown.length === 1 ? " is-one" : ""}`}>
          {shown.length ? shown.map((url, i) => (
            <button key={url} type="button" className="iui-place-photo" aria-label={`Open photo ${i + 1} of ${place.label}`}
              onClick={() => openLightbox(all, i, place.label)}>
              <img src={url} alt="" referrerPolicy="no-referrer" />
            </button>
          )) : <div className={`iui-place-photo${photos === null ? " is-loading" : " is-empty"}`}>{photos === null ? "" : place.icon || "📍"}</div>}
        </div>
        <div className="iui-place-body">
          <h2 className="iui-place-title">{place.icon ? `${place.icon} ` : ""}{place.label}</h2>
          {about && <div className="iui-place-meta">{about}</div>}
          <div className="iui-place-actions">
            <a className="iui-place-btn is-primary" href={directions} target="_blank" rel="noopener noreferrer">Directions</a>
            {wiki.url && <a className="iui-place-btn" href={wiki.url} target="_blank" rel="noopener noreferrer">Wikipedia</a>}
            {all.length > 2 && <button className="iui-place-btn" type="button" onClick={() => openLightbox(all, 0, place.label)}>All photos</button>}
          </div>
          {wiki.extract && <p className="iui-place-text">{wiki.extract}</p>}
        </div>
      </div>
    </div>
  );
}

export function openPlace(place: PlaceInfo) {
  show(<PlaceCard key={`${place.label}-${Date.now()}`} place={place} />);
}
