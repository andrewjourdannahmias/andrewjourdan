#!/usr/bin/env python3
"""Dependency-free checks for the site's core HTML and SEO files."""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
GOOGLE_FONT_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com"}
BASE = "https://andrewjourdan.com"
errors = []

class Inspector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = ""
        self.description = ""
        self.canonical = ""
        self.title_open = False
        self.json_open = False
        self.json_buffer = ""
        self.json_blocks = []
        self.share_images = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html": self.lang = a.get("lang") or ""
        if tag == "title": self.title_open = True
        if tag == "meta" and (a.get("name") or "").lower() == "description":
            self.description = a.get("content") or ""
        if tag == "meta" and (a.get("property") or a.get("name") or "").lower() in ("og:image", "twitter:image"):
            self.share_images.append(a.get("content") or "")
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonical = a.get("href") or ""
        if tag == "script" and a.get("type") == "application/ld+json":
            self.json_open, self.json_buffer = True, ""
    def handle_endtag(self, tag):
        if tag == "title": self.title_open = False
        if tag == "script" and self.json_open:
            self.json_blocks.append(self.json_buffer)
            self.json_open = False
    def handle_data(self, data):
        if self.title_open: self.title += data
        if self.json_open: self.json_buffer += data

def fail(message):
    errors.append(message)
    print("FAIL:", message)

def check_html():
    path = ROOT / "index.html"
    if not path.is_file():
        fail("index.html is missing"); return
    source = path.read_text(encoding="utf-8")
    if not source.lstrip().lower().startswith("<!doctype html>"):
        fail("index.html should start with an HTML5 doctype")
    page = Inspector()
    try:
        page.feed(source); page.close()
    except Exception as exc:
        fail(f"index.html parsing failed: {exc}"); return
    if not page.lang.strip(): fail("html element is missing lang")
    if not page.title.strip(): fail("page title is missing")
    if not page.description.strip(): fail("meta description is missing")
    elif len(page.description) > 320: fail("meta description exceeds 320 characters")
    if page.canonical != BASE + "/": fail(f"canonical URL should be {BASE}/")
    if not page.json_blocks: fail("JSON-LD structured data is missing")
    if not page.share_images: fail("og:image / twitter:image metadata is missing")
    for url in page.share_images:
        if url.startswith(BASE + "/") and not (ROOT / url[len(BASE) + 1:]).is_file():
            fail(f"share image {url} points to a file that is not in the repository")
    for i, block in enumerate(page.json_blocks, 1):
        try: json.loads(block)
        except json.JSONDecodeError as exc: fail(f"JSON-LD block {i} is invalid: {exc}")

def check_fonts():
    """Fonts are self-hosted so visitors' IP addresses are not sent to Google Fonts."""
    source = (ROOT / "index.html").read_text(encoding="utf-8")
    # Compare exact hostnames of every absolute URL in the page (never by substring).
    hosts = {urlsplit(url).hostname for url in re.findall(r"""https?://[^\s"'<>()]+""", source)}
    if hosts & GOOGLE_FONT_HOSTS:
        fail("index.html must load fonts from fonts/, not Google Fonts")
    if 'href="fonts/fonts.css"' not in source:
        fail("index.html is missing the self-hosted fonts stylesheet")
    font_css = ROOT / "fonts" / "fonts.css"
    if not font_css.is_file():
        fail("fonts/fonts.css is missing"); return
    files = re.findall(r"url\('([^']+)'\)", font_css.read_text(encoding="utf-8"))
    if not files: fail("fonts/fonts.css has no font files")
    for name in files:
        if not (font_css.parent / name).is_file(): fail(f"fonts/fonts.css points to missing {name}")
    workflow = (ROOT / ".github/workflows/publish-pages.yml").read_text(encoding="utf-8")
    if not re.search(r"^\s*cp -r --parents fonts _site/$", workflow, re.M):
        fail("publish-pages.yml must publish the fonts folder")

def check_sitemap():
    path = ROOT / "sitemap.xml"
    if not path.is_file(): fail("sitemap.xml is missing"); return
    try: root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as exc: fail(f"sitemap.xml is invalid XML: {exc}"); return
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [n.text.strip() for n in root.findall(".//sm:loc", ns) if n.text and n.text.strip()]
    if not urls: fail("sitemap.xml must contain at least one loc URL")
    if BASE + "/" not in urls: fail(f"sitemap must include {BASE}/")
    for url in urls:
        if not url.startswith("https://"): fail(f"sitemap URL must use HTTPS: {url}")

def check_robots():
    path = ROOT / "robots.txt"
    if not path.is_file(): fail("robots.txt is missing"); return
    lines = [line.split(":", 1)[1].strip() for line in path.read_text(encoding="utf-8").splitlines()
             if line.strip().lower().startswith("sitemap:")]
    if BASE + "/sitemap.xml" not in lines: fail(f"robots.txt must reference {BASE}/sitemap.xml")

if __name__ == "__main__":
    print("Running static-site automated checks…")
    if (ROOT / "CNAME").read_text(encoding="utf-8").strip() != "andrewjourdan.com":
        fail("CNAME must match the canonical domain andrewjourdan.com")
    if (ROOT / "docs/CNAME").exists():
        fail("Remove the unused docs/CNAME; Pages publishes from the repository root")
    check_html(); check_fonts(); check_sitemap(); check_robots()
    if errors:
        print(f"\\n{len(errors)} check(s) failed.")
        sys.exit(1)
    print("PASS: HTML SEO metadata, share image, self-hosted fonts, JSON-LD syntax, sitemap XML, and robots.txt sitemap reference.")
