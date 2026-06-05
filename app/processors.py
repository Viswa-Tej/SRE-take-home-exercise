import re
import logging
from collections import Counter
import httpx

logger = logging.getLogger(__name__)

# bail out after 10s — don't let one slow URL block the worker forever
FETCH_TIMEOUT = 10.0


async def run_url_fetch(payload: dict) -> dict:
    url = payload["url"]
    
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=FETCH_TIMEOUT) as client:
            resp = await client.get(url)
    except httpx.TimeoutException:
        raise TimeoutError(f"timed out fetching {url} after {FETCH_TIMEOUT}s")
    except httpx.RequestError as e:
        raise ConnectionError(f"couldn't reach {url}: {e}")

    ctype = resp.headers.get("content-type", "")
    clength = resp.headers.get("content-length")
    final_url = str(resp.url)

    title = None
    if "text/html" in ctype:
        match = re.search(r"<title[^>]*>(.*?)</title>", resp.text, re.IGNORECASE | re.DOTALL)
        if match:
            title = match.group(1).strip()

    return {
        "url": url,
        "final_url": final_url,
        "redirected": final_url != url,
        "status_code": resp.status_code,
        "content_type": ctype,
        # content-length header isn't always present, fall back to actual body size
        "size_bytes": int(clength) if clength else len(resp.content),
        "title": title,
    }


def run_text_stats(payload: dict) -> dict:
    text = payload["text"]
    words = re.findall(r"\b[a-zA-Z]+\b", text.lower())
    freq = Counter(words)

    return {
        "char_count": len(text),
        "word_count": len(words),
        "unique_words": len(freq),
        "line_count": text.count("\n") + 1,
        "top_10_words": freq.most_common(10),
        # edge case: empty string after stripping non-alpha
        "avg_word_len": round(sum(len(w) for w in words) / len(words), 2) if words else 0,
    }
