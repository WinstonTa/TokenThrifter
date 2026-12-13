"""Find official Claude programs, credits and hackathons. Standard library only, no LLM.

Run:  python tracker.py          check all sources and write report.html
      python tracker.py --open   same, then open the report in your browser
"""

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "state.json"
REPORT_FILE = ROOT / "report.html"
USER_AGENT = "claude-offer-tracker/0.1"
DELAY_SECONDS = 0.5
NEWS_WINDOW_DAYS = 120

# Pages worth watching all the time. The report flags them when their text changes.
PROGRAM_PAGES = [
    "https://claude.com/contact-sales/claude-for-oss",
    "https://claude.com/programs/startups",
    "https://claude.com/programs/campus",
    "https://claude.com/programs/team-plan-for-scientists",
    "https://claude.com/programs/frontier-academy",
    "https://claude.com/community/ambassadors",
    "https://claude.com/solutions/education",
    "https://claude.com/solutions/nonprofits",
    "https://www.anthropic.com/science",
    "https://claude.com/pricing",
]

SITEMAPS = [
    "https://claude.com/sitemap.xml",
    "https://www.anthropic.com/sitemap.xml",
]

OFFER_WORDS = re.compile(
    r"\b(free|credits?|discount|grants?|hackathons?|programs?|students?|startups?|"
    r"open[- ]source|ambassadors?|fellows?(hip)?|promo(tion)?|usage limits?)\b",
    re.I,
)
CLAUDE_WORDS = re.compile(r"\b(claude|anthropic)\b", re.I)
# Words that suggest resold or shared access. Matching posts are dropped.
SHADY_WORDS = re.compile(
    r"\b(shared? accounts?|account sharing|resell\w*|cracked|leaked|bypass\w*|"
    r"unlimited claude|cheap (claude|api)|keygen)\b",
    re.I,
)


@dataclass
class Item:
    section: str
    title: str
    url: str
    detail: str = ""
    digest: str = ""
    status: str = ""  # "new", "updated" or ""


class Fetcher:
    """HTTP GET that respects robots.txt and waits between requests."""

    def __init__(self):
        self._robots = {}

    def _download(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        time.sleep(DELAY_SECONDS)
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read(5_000_000).decode("utf-8", errors="replace")

    def _allowed(self, url):
        parts = urllib.parse.urlsplit(url)
        host = f"{parts.scheme}://{parts.netloc}"
        if host not in self._robots:
            parser = urllib.robotparser.RobotFileParser()
            try:
                parser.parse(self._download(host + "/robots.txt").splitlines())
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                parser.parse([])
            self._robots[host] = parser
        return self._robots[host].can_fetch(USER_AGENT, url)

    def get(self, url):
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        return self._download(url)


def visible_text(page):
    page = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", " ", page)
    page = re.sub(r"(?s)<!--.*?-->|<[^>]+>", " ", page)
    return " ".join(html.unescape(page).split())


def page_meta(page):
    """Return (title, description) of an HTML page."""
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    description = ""
    for tag in re.findall(r"(?is)<meta\b[^>]*>", page):
        if re.search(r'(name|property)=["\'](og:)?description["\']', tag, re.I):
            content = re.search(r'content=(["\'])(.*?)\1', tag, re.I | re.S)
            if content:
                description = html.unescape(content.group(2)).strip()
                break
    name = html.unescape(title.group(1)).strip() if title else ""
    return name, description


def digest_of(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def parse_sitemap(xml):
    """Return (url, lastmod or None) pairs."""
    pairs = []
    for block in re.findall(r"(?s)<url>(.*?)</url>", xml):
        loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block)
        if not loc:
            continue
        stamp = re.search(r"<lastmod>\s*(\d{4}-\d{2}-\d{2})", block)
        pairs.append((html.unescape(loc.group(1)), stamp.group(1) if stamp else None))
    return pairs


def is_announcement(url):
    """English news, article or program pages (no translations, docs or marketplace)."""
    path = urllib.parse.urlsplit(url).path
    return bool(re.match(r"/(news|resources/articles|programs)/[^/]+$", path))


def check_programs(fetcher, errors):
    items = []
    for url in PROGRAM_PAGES:
        try:
            page = fetcher.get(url)
        except Exception as error:
            errors.append(f"{url}: {error}")
            continue
        title, description = page_meta(page)
        items.append(Item("Standing programs and pricing", title or url, url,
                          description, digest_of(visible_text(page))))
    return items


def check_announcements(fetcher, errors, state):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=NEWS_WINDOW_DAYS)).date().isoformat()
    cache = state.setdefault("pages", {})
    items = []
    for sitemap in SITEMAPS:
        try:
            pairs = parse_sitemap(fetcher.get(sitemap))
        except Exception as error:
            errors.append(f"{sitemap}: {error}")
            continue
        for url, lastmod in pairs:
            if not is_announcement(url) or url in PROGRAM_PAGES:
                continue
            if lastmod and lastmod < cutoff:
                continue
            cached = cache.get(url)
            if not cached or cached.get("lastmod") != lastmod:
                # No lastmod and an irrelevant slug: not worth a download.
                if not lastmod and not OFFER_WORDS.search(url.replace("-", " ")):
                    continue
                try:
                    title, description = page_meta(fetcher.get(url))
                except Exception as error:
                    errors.append(f"{url}: {error}")
                    continue
                cached = {"lastmod": lastmod, "title": title, "description": description}
                cache[url] = cached
            if OFFER_WORDS.search(f"{cached['title']} {cached['description']}"):
                detail = cached["description"]
                if lastmod:
                    detail = f"Page changed {lastmod}. {detail}"
                items.append(Item("Announcements", cached["title"] or url, url, detail))
    return sorted(items, key=lambda i: cache[i.url]["lastmod"] or "", reverse=True)


def check_devpost(fetcher, errors):
    found = {}
    for term in ("claude", "anthropic"):
        url = "https://devpost.com/api/hackathons?" + urllib.parse.urlencode(
            [("search", term), ("status[]", "open"), ("status[]", "upcoming")])
        try:
            for hackathon in json.loads(fetcher.get(url))["hackathons"]:
                found[hackathon["url"]] = hackathon
        except Exception as error:
            errors.append(f"Devpost search '{term}': {error}")
    return [
        Item("Hackathons (matched a Claude search, check the rules for credits)",
             hackathon["title"].strip(), url,
             hackathon.get("submission_period_dates", "dates unknown"))
        for url, hackathon in found.items()
    ]


def relevant_post(title):
    if title.startswith("Show HN") or SHADY_WORDS.search(title):
        return False
    return bool(CLAUDE_WORDS.search(title) and OFFER_WORDS.search(title))


def check_hacker_news(fetcher, errors):
    since = int(time.time()) - 45 * 24 * 3600
    found = {}
    for query in ("claude free", "claude credits", "claude hackathon", "claude program"):
        url = "https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode({
            "query": query, "tags": "story", "hitsPerPage": 50,
            "numericFilters": f"created_at_i>{since}",
        })
        try:
            for hit in json.loads(fetcher.get(url))["hits"]:
                title = hit.get("title") or ""
                if not relevant_post(title):
                    continue
                link = f"https://news.ycombinator.com/item?id={int(hit['objectID'])}"
                found[link] = Item("Hacker News (unverified, check the official source)",
                                   title, link, hit.get("created_at", "")[:10])
        except Exception as error:
            errors.append(f"Hacker News '{query}': {error}")
    return list(found.values())


def mark_changes(items, state):
    """Set each item's status by comparing with earlier runs, then remember it."""
    seen = state.setdefault("seen", {})
    baseline = set(state.setdefault("sections", []))
    for item in items:
        previous = seen.get(item.url)
        if previous is None:
            # The first run of a section is the baseline, so nothing is "new" yet.
            item.status = "new" if item.section in baseline else ""
        elif item.digest and previous != item.digest:
            item.status = "updated"
        seen[item.url] = item.digest
    state["sections"] = sorted(baseline | {item.section for item in items})
    return items


def render_report(items, errors, now):
    esc = html.escape
    sections = {}
    for item in items:
        sections.setdefault(item.section, []).append(item)
    body = []
    for name, group in sections.items():
        body.append(f"<h2>{esc(name)}</h2><ul>")
        for item in sorted(group, key=lambda i: not i.status):
            if not item.url.startswith(("https://", "http://")):
                continue
            badge = f"<b>{esc(item.status.upper())}</b> " if item.status else ""
            body.append(f'<li>{badge}<a href="{esc(item.url)}">{esc(item.title)}</a>'
                        f"<p>{esc(item.detail)}</p></li>")
        body.append("</ul>")
    if errors:
        body.append("<h2>Sources that failed</h2><ul>")
        body.extend(f"<li>{esc(message)}</li>" for message in errors)
        body.append("</ul>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Claude offers</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 760px; margin: 2rem auto; padding: 0 1rem; }}
h2 {{ font-size: 1.1rem; margin-top: 2rem; }}
ul {{ list-style: none; padding: 0; }}
li {{ border-top: 1px solid color-mix(in srgb, currentColor 20%, transparent); padding: .6rem 0; }}
li p {{ margin: .2rem 0 0; font-size: .9rem; opacity: .75; }}
b {{ font-size: .75rem; border: 1px solid; border-radius: 4px; padding: 0 .3rem; }}
</style></head><body>
<h1>Claude offers</h1>
<p>Checked {esc(now)}. Only trust offers you can confirm on anthropic.com, claude.com or
the organizer's own page. Never buy shared accounts or keys.</p>
{"".join(body)}
</body></html>
"""


def load_state(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(f"{path.name} is unreadable, starting fresh.", file=sys.stderr)
        return {}


def main():
    arguments = argparse.ArgumentParser(description="Track official Claude offers.")
    arguments.add_argument("--open", action="store_true", help="open the report when done")
    options = arguments.parse_args()
    # Windows consoles may not be able to print every character in a page title.
    sys.stdout.reconfigure(errors="replace")

    state = load_state(STATE_FILE)
    fetcher, errors, items = Fetcher(), [], []
    for label, check in (
        ("program pages", lambda: check_programs(fetcher, errors)),
        ("announcements", lambda: check_announcements(fetcher, errors, state)),
        ("hackathons", lambda: check_devpost(fetcher, errors)),
        ("Hacker News", lambda: check_hacker_news(fetcher, errors)),
    ):
        print(f"Checking {label}...", flush=True)
        items.extend(check())

    mark_changes(items, state)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    REPORT_FILE.write_text(render_report(items, errors, now), encoding="utf-8")
    STATE_FILE.write_text(json.dumps(state, indent=1), encoding="utf-8")

    changed = [item for item in items if item.status]
    print(f"\n{len(items)} results, {len(changed)} new or updated, {len(errors)} errors.")
    for item in changed:
        print(f"  [{item.status}] {item.title}\n      {item.url}")
    print(f"Report: {REPORT_FILE}")
    if options.open:
        webbrowser.open(REPORT_FILE.as_uri())
    return 0 if items else 1


if __name__ == "__main__":
    sys.exit(main())
