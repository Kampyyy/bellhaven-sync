"""Collects every Bellhaven community from the website.

It follows links from the homepage as well as the directory, because a
community can be announced on the homepage before the directory lists it.
"""
import re
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from config import BASE


class Page(HTMLParser):
    """Keeps the links, the <h1>, the <dt>/<dd> pairs and the plain text."""

    def __init__(self, html):
        super().__init__()
        self.links, self.h1, self.fields, self.text = [], "", {}, []
        self._tag, self._label = None, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs).get("href") or "")
        if tag in ("h1", "dt", "dd"):
            self._tag = tag

    def handle_endtag(self, tag):
        if tag == self._tag:
            self._tag = None

    def handle_data(self, data):
        for line in (" ".join(x.split()) for x in data.split("\n")):
            if not line:
                continue
            self.text.append(line)
            if self._tag == "h1":
                self.h1 = (self.h1 + " " + line).strip()
            elif self._tag == "dt":
                self._label = line.lower()
                self.fields[self._label] = []
            elif self._tag == "dd" and self._label:
                self.fields[self._label].append(line)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "bellhaven-sync/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def parse_community(url, page):
    address = " ".join(page.fields.get("address", []))
    lines = page.fields.get("address", [])
    m = re.search(r"([^,]+),\s*([A-Z]{2})\s+(\d{5})", lines[-1]) if len(lines) > 1 else None
    if not (page.h1 and m):
        raise RuntimeError(f"Could not read name/address on {url} (got {address!r}). Has the site layout changed?")
    return {
        "slug": urlparse(url).path.rsplit("/", 1)[-1],
        "url": url,
        "name": page.h1,
        "street": " ".join(lines[:-1]),
        "city": m[1].strip(), "state": m[2], "zip": m[3],
        "care": page.fields.get("care offerings", []),
        "administrator": " ".join(page.fields.get("administrator", [])),
        "phone": " ".join(page.fields.get("phone", [])),
    }


def scrape():
    """Returns (locations, about_text, warnings). Raises if the result looks incomplete."""
    queue, seen, details, in_directory = [BASE + "/"], set(), {}, set()
    about, listed, claimed = "", None, None
    while queue:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        page = Page(fetch(url))
        path = urlparse(url).path.rstrip("/")
        text = " ".join(page.text)
        if path.startswith("/communities/"):
            details[url] = parse_community(url, page)
        elif path == "/communities":
            if m := re.search(r"(\d+) communities listed", text):
                listed = int(m[1])
        elif path == "/about":
            about = text
        elif path == "":
            if m := re.search(r"serve (\d+) communities", text):
                claimed = int(m[1])
        for href in page.links:
            link = urljoin(url, href).split("#")[0]
            p = urlparse(link)
            if link.startswith(BASE) and (p.path in ("/communities", "/about") or p.path.startswith("/communities/")):
                queue.append(link)
                if path == "/communities" and p.path.startswith("/communities/"):
                    in_directory.add(link)

    # An incomplete scrape would make healthy accounts look "gone", so stop instead.
    if not details:
        raise RuntimeError("No communities found on the website. Stopping.")
    if listed is not None and len(in_directory) < listed:
        raise RuntimeError(f"Directory says {listed} communities but only {len(in_directory)} were found. Stopping.")
    warnings = [f"{d['name']} is on the website but missing from the directory."
                for u, d in details.items() if u not in in_directory]
    if claimed is not None and claimed != len(details):
        warnings.append(f"Homepage says {claimed} communities, found {len(details)}.")
    return sorted(details.values(), key=lambda d: d["name"]), about, warnings
