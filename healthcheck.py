#!/usr/bin/env python3
"""Site health check for thescapegallery.com.
Checks: internal links resolve, images exist, JSON-LD valid, sitemap parity,
llms.txt parity, footer sibling links, meta title/description lengths.
Run from repo root: python3 healthcheck.py
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
SIBLINGS = [
    "petzonesd.com",
    "masterscaper.com",
    "apistogrammarama.com",
    "flowerhornhobby.com",
    "discusguides.com",
]

errors = []
warnings = []


def find_html_files():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        if ".git" in dirpath:
            continue
        for f in filenames:
            if f.endswith(".html"):
                out.append(os.path.relpath(os.path.join(dirpath, f), ROOT))
    return sorted(out)


class LinkImgExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.imgs = []
        self.title = None
        self.meta_desc = None
        self._in_title = False
        self.jsonld_blocks = []
        self._in_jsonld = False
        self._jsonld_buf = ""

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "a" and "href" in d:
            self.links.append(d["href"])
        if tag == "img" and "src" in d:
            self.imgs.append(d["src"])
        if tag == "link" and d.get("rel") == "icon" and "href" in d:
            self.imgs.append(d["href"])
        if tag == "title":
            self._in_title = True
        if tag == "meta" and d.get("name") == "description":
            self.meta_desc = d.get("content", "")
        if tag == "script" and d.get("type") == "application/ld+json":
            self._in_jsonld = True
            self._jsonld_buf = ""

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "script" and self._in_jsonld:
            self.jsonld_blocks.append(self._jsonld_buf)
            self._in_jsonld = False

    def handle_data(self, data):
        if self._in_title:
            self.title = (self.title or "") + data
        if self._in_jsonld:
            self._jsonld_buf += data


def resolve_link(page_path, href):
    if href.startswith(("http://", "https://", "mailto:", "tel:", "#", "javascript:")):
        return None  # external or anchor, skip
    href_clean = href.split("#")[0]
    if href_clean == "":
        return None
    if href_clean.startswith("/"):
        target = os.path.join(ROOT, href_clean.lstrip("/"))
    else:
        target = os.path.join(ROOT, os.path.dirname(page_path), href_clean)
    target = os.path.normpath(target)
    return target


def check_path_exists(target):
    if os.path.isfile(target):
        return True
    if os.path.isdir(target) and os.path.isfile(os.path.join(target, "index.html")):
        return True
    return False


def main():
    html_files = find_html_files()
    print(f"Found {len(html_files)} HTML files.")

    footer_site_pages = []

    for page in html_files:
        full = os.path.join(ROOT, page)
        with open(full, encoding="utf-8") as fh:
            content = fh.read()
        parser = LinkImgExtractor()
        try:
            parser.feed(content)
        except Exception as e:
            errors.append(f"{page}: HTML parse error: {e}")
            continue

        # Links
        for href in parser.links:
            target = resolve_link(page, href)
            if target is None:
                continue
            if not check_path_exists(target):
                errors.append(f"{page}: broken internal link -> {href}")

        # Images
        for src in parser.imgs:
            if src.startswith(("http://", "https://", "data:")):
                continue
            target = resolve_link(page, src)
            if target and not os.path.isfile(target):
                errors.append(f"{page}: broken image -> {src}")

        # JSON-LD validity
        for block in parser.jsonld_blocks:
            block_stripped = block.strip()
            if not block_stripped:
                continue
            try:
                json.loads(block_stripped)
            except json.JSONDecodeError as e:
                errors.append(f"{page}: invalid JSON-LD: {e}")

        # Meta title/description length
        if parser.title:
            t = parser.title.strip()
            if len(t) > 60:
                warnings.append(f"{page}: title {len(t)} chars (>60): {t!r}")
            if len(t) == 0:
                errors.append(f"{page}: empty <title>")
        else:
            errors.append(f"{page}: missing <title>")

        if parser.meta_desc is not None:
            d = parser.meta_desc.strip()
            if len(d) > 160:
                warnings.append(f"{page}: meta description {len(d)} chars (>160)")
            if len(d) == 0:
                errors.append(f"{page}: empty meta description")
        else:
            errors.append(f"{page}: missing meta description")

        # Footer sibling links (only check real content pages, not 404)
        if page != "404.html":
            present = [s for s in SIBLINGS if s in content]
            missing = [s for s in SIBLINGS if s not in content]
            footer_site_pages.append((page, present, missing))
            if missing:
                warnings.append(f"{page}: footer missing sibling(s): {missing}")

    # Sitemap parity
    sitemap_path = os.path.join(ROOT, "sitemap.xml")
    if os.path.isfile(sitemap_path):
        try:
            tree = ET.parse(sitemap_path)
            ns = {"ns": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            urls = [el.text.strip() for el in tree.findall(".//ns:loc", ns)]
            print(f"Sitemap has {len(urls)} URLs.")
            # Build expected URL set from content pages (exclude 404)
            expected_pages = [p for p in html_files if p != "404.html"]
            expected_count = len(expected_pages)
            if len(urls) != expected_count:
                warnings.append(
                    f"sitemap.xml has {len(urls)} URLs but {expected_count} content pages found"
                )
            # check each sitemap url path exists locally
            for u in urls:
                path = urlparse(u).path.lstrip("/")
                if path == "":
                    local = os.path.join(ROOT, "index.html")
                elif path.endswith("/"):
                    local = os.path.join(ROOT, path, "index.html")
                else:
                    local = os.path.join(ROOT, path)
                if not os.path.isfile(local) and not os.path.isfile(local + ".html") and not os.path.isfile(os.path.join(ROOT, path, "index.html")):
                    errors.append(f"sitemap.xml: URL does not resolve to a file: {u}")
        except ET.ParseError as e:
            errors.append(f"sitemap.xml: parse error: {e}")
    else:
        errors.append("sitemap.xml missing")

    # llms.txt parity
    llms_path = os.path.join(ROOT, "llms.txt")
    if os.path.isfile(llms_path):
        with open(llms_path, encoding="utf-8") as fh:
            llms_content = fh.read()
        llms_links = re.findall(r"https?://[^\s)]+", llms_content)
        print(f"llms.txt references {len(llms_links)} links.")
        for link in llms_links:
            path = urlparse(link).path.lstrip("/")
            if path == "":
                local = os.path.join(ROOT, "index.html")
            else:
                local = os.path.join(ROOT, path)
                if not os.path.isfile(local):
                    local = os.path.join(ROOT, path, "index.html")
            if not os.path.isfile(local):
                errors.append(f"llms.txt: link does not resolve: {link}")
    else:
        warnings.append("llms.txt missing")

    # robots.txt / CNAME sanity
    robots_path = os.path.join(ROOT, "robots.txt")
    if not os.path.isfile(robots_path):
        errors.append("robots.txt missing")
    cname_path = os.path.join(ROOT, "CNAME")
    if os.path.isfile(cname_path):
        with open(cname_path, encoding="utf-8") as fh:
            cname = fh.read().strip()
        if cname != "thescapegallery.com":
            warnings.append(f"CNAME unexpected value: {cname!r}")
    else:
        errors.append("CNAME missing")

    print(f"\nFooter sibling check across {len(footer_site_pages)} content pages:")
    for page, present, missing in footer_site_pages:
        status = "OK" if not missing else f"MISSING {missing}"
        print(f"  {page}: {len(present)}/{len(SIBLINGS)} siblings - {status}")

    print(f"\n{'='*60}")
    print(f"ERRORS: {len(errors)}")
    for e in errors:
        print(f"  [ERROR] {e}")
    print(f"\nWARNINGS: {len(warnings)}")
    for w in warnings:
        print(f"  [WARN] {w}")

    if errors:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
