import html
import json
import re
import urllib.parse
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path


NEWS_QUERIES = (
    '"người khiếm thính" OR "người điếc" OR "ngôn ngữ ký hiệu"',
    '"cộng đồng người câm" OR "người khiếm thính"',
)


def _text(element):
    if element is None:
        return ""
    return html.unescape(" ".join("".join(element.itertext()).split()))


def _strip_html(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = html.unescape(value)
    return " ".join(value.split())


def _extract_image(item, raw_description):
    for candidate in item.iter():
        if candidate.tag.lower().split("}")[-1] in {"thumbnail", "content"}:
            image_url = candidate.attrib.get("url")
            if image_url and image_url.startswith(("http://", "https://")):
                return image_url

    match = re.search(
        r"<img[^>]+(?:src|data-src)\s*=\s*[\"']([^\"']+)[\"']",
        raw_description,
        flags=re.I,
    )
    if match and match.group(1).startswith(("http://", "https://")):
        return html.unescape(match.group(1))
    return None


def _fetch_article_image(link):
    if not link or not link.startswith(("http://", "https://")):
        return None
    request = urllib.request.Request(
        link,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/124 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            content_type = response.headers.get_content_type()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                return None
            page = response.read(2_000_000).decode(
                response.headers.get_content_charset() or "utf-8",
                errors="ignore",
            )
    except (OSError, UnicodeError, urllib.error.URLError, urllib.error.HTTPError):
        return None

    patterns = (
        r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
        r'<meta[^>]+(?:property|name)=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']twitter:image["\']',
    )
    for pattern in patterns:
        match = re.search(pattern, page, flags=re.I)
        if match:
            image_url = html.unescape(match.group(1).strip())
            if image_url.startswith("//"):
                image_url = "https:" + image_url
            if image_url.startswith(("http://", "https://")):
                return image_url
    return None


def _add_article_images(articles):
    missing = [
        (index, article["link"])
        for index, article in enumerate(articles)
        if not article.get("image")
    ]
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(_fetch_article_image, link): index
            for index, link in missing
        }
        for future in as_completed(futures):
            try:
                image_url = future.result()
            except (OSError, UnicodeError, urllib.error.URLError):
                image_url = None
            if image_url:
                articles[futures[future]]["image"] = image_url
    return articles


def _published_date(value):
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _google_news_url(query):
    params = urllib.parse.urlencode({
        "q": query,
        "hl": "vi",
        "gl": "VN",
        "ceid": "VN:vi",
    })
    return f"https://news.google.com/rss/search?{params}"


def fetch_news(timeout=12):
    articles = []
    errors = []
    for query in NEWS_QUERIES:
        request = urllib.request.Request(
            _google_news_url(query),
            headers={"User-Agent": "SignTalk/1.0 (+https://signtalk.com.vn)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                root = ET.fromstring(response.read())
        except Exception as error:
            errors.append(str(error))
            continue

        for item in root.findall(".//item"):
            title = _strip_html(_text(item.find("title")))
            link = _text(item.find("link"))
            published = _text(item.find("pubDate"))
            published_at = _published_date(published)
            description_element = item.find("description")
            raw_description = (
                description_element.text or ""
                if description_element is not None
                else ""
            )
            description = _strip_html(raw_description)
            source_element = item.find("source")
            source = _text(source_element) or "Nguồn tin"
            if not title or not link:
                continue
            articles.append({
                "title": title,
                "link": link,
                "source": source,
                "published": published,
                "published_at": (
                    published_at.isoformat() if published_at is not None else None
                ),
                "summary": description[:260],
                "image": _extract_image(item, raw_description),
            })

    unique = {}
    for article in articles:
        key = article["link"]
        unique.setdefault(key, article)
    articles = sorted(
        unique.values(),
        key=lambda article: article["published_at"] or "",
        reverse=True,
    )
    articles = _add_article_images(articles[:40])
    return articles[:40], errors


def load_daily_news(cache_path: Path, force=False):
    cache_path = Path(cache_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).date().isoformat()

    if not force and cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
            if cache.get("date") == today and isinstance(cache.get("articles"), list):
                return cache["articles"], cache.get("errors", [])
        except (OSError, json.JSONDecodeError):
            pass

    articles, errors = fetch_news()
    try:
        cache_path.write_text(
            json.dumps({"date": today, "articles": articles, "errors": errors}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
    return articles, errors
