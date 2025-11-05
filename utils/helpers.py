from bs4 import BeautifulSoup
import re, json, io, requests, time, asyncio
from urllib.parse import urlsplit, urlunsplit

def init_event_loop():
    """
    Ensure there is an event loop for async calls when running inside Streamlit.
    This avoids "There is no current event loop in thread 'ScriptRunner.scriptThread'".
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(asyncio.sleep(0.01))

init_event_loop()

def strip_query(u: str) -> str:
    p = urlsplit(u)
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))

def find_all_image_urls(raw_html: str):
    """
    Find common image URLs (jpg/jpeg/webp) in HTML text (very permissive).
    """
    pattern = re.compile(r'https?://[^\s"\'<>]+?\.(?:jpg|jpeg|webp)(?:\?[^\s"\'<>]*)?', re.IGNORECASE)
    urls = pattern.findall(raw_html or "")
    normalized, seen = [], set()
    for u in urls:
        clean = strip_query(u)
        if clean not in seen:
            seen.add(clean)
            normalized.append(clean)
    return normalized

def _first(*vals):
    """Return first non-empty string-like value."""
    for v in vals:
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""

def _jsonlds(soup: BeautifulSoup):
    """Parse all application/ld+json blocks and return list of parsed objects."""
    out = []
    for s in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            if not s.string:
                continue
            data = json.loads(s.string)
            # some pages return a single dict or a list
            if isinstance(data, list):
                out.extend(data)
            else:
                out.append(data)
        except Exception:
            # try to recover some malformed JSON by stripping whitespace/newlines
            try:
                data = json.loads(s.string.strip())
                if isinstance(data, list):
                    out.extend(data)
                else:
                    out.append(data)
            except Exception:
                continue
    return out

def _get_residence(lds):
    """Try to pick a residence-like JSON-LD entry (fallback to first dict)."""
    if not lds:
        return {}
    for o in lds:
        t = o.get("@type") if isinstance(o, dict) else None
        if t and any(k in str(t).lower() for k in ("residence", "apartment", "house", "product", "offer")):
            return o
    # fallback: return first dict-like item
    for o in lds:
        if isinstance(o, dict):
            return o
    return {}

def download_with_poll(url, filename, max_retries=12, wait_seconds=1.0):
    """
    Poll the transform URL until it's ready (non-202) then download and return (filename, BytesIO).
    """
    for attempt in range(max_retries):
        r = requests.get(url, stream=True, timeout=30)
        if r.status_code == 202:
            time.sleep(wait_seconds)
            continue
        r.raise_for_status()
        file_bytes = io.BytesIO()
        for chunk in r.iter_content(chunk_size=8192):
            if chunk:
                file_bytes.write(chunk)
        file_bytes.seek(0)
        return filename, file_bytes
    raise RuntimeError("Transformation did not finish in time (kept returning 202).")