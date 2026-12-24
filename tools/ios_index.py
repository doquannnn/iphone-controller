#!/usr/bin/env -S python3 -I
"""Chỉ mục tri thức iOS (RAG cục bộ) cho repo IPhone-controller.

Chỉ dùng thư viện chuẩn Python + SQLite FTS5 (BM25). Không cần mạng khi tìm kiếm.

Lệnh:
  status                         phiên bản đang chỉ mục, số tài liệu/đoạn, phiên bản máy & Apple mới nhất
  update [--version X] [--skip-guide] [--refresh-guide]
                                 tải/cập nhật nguồn rồi build lại (dùng khi người dùng nói "update chỉ mục")
  fetch  [...]                   chỉ tải nguồn (không build)
  build                          build lại DB từ cache thô (xác định, không cần mạng)
  search "từ khoá" [-k 8] [--source S] [--full] [--json]
  show <chunk_id | url | doc_id>  in toàn văn tài liệu

Nguồn (xem knowledge/README.md):
  release-notes  developer.apple.com — iOS & iPadOS <major>.x Release Notes (DocC JSON)
  security       support.apple.com/100100 — About the security content of iOS <major>.x
  updates        support.apple.com/149076 — About iOS <major> Updates (tính năng mới cho người dùng)
  guide          support.apple.com/guide/iphone — iPhone User Guide (~1000 chủ đề)
  local          README repo, hồ sơ iPhone (devicectl), danh sách framework SDK Xcode
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import html
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KDIR = ROOT / "knowledge" / "ios"
RAW = KDIR / "raw"                      # cache thô (gitignore)
DB = KDIR / "index.sqlite"              # chỉ mục FTS5 (gitignore)
PROFILE = KDIR / "device-profile.json"  # commit: hồ sơ iPhone, KHÔNG có danh sách app
APPS = KDIR / "device-apps.json"        # riêng tư (gitignore): app cài trên iPhone + bundle ID
MANIFEST = KDIR / "manifest.json"       # commit: phiên bản, số lượng, thời điểm
CHANGELOG = KDIR / "CHANGELOG.md"       # commit: lịch sử cập nhật
ALIASES = ROOT / "knowledge" / "vi_aliases.json"


def device_config(key: str, *env_names: str) -> str:
    """Giá trị từ biến môi trường (env_names, rồi key), nếu không có thì từ config/device.env."""
    for name in (*env_names, key):
        if os.environ.get(name):
            return os.environ[name]
    for line in (ROOT / "config" / "device.env").read_text().splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip() == key:
            return v.strip()
    return ""


DEVICE_UDID = device_config("UDID", "IOS_UDID")
DEVICE_MODEL = device_config("IOS_MODEL")

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/19.0 Safari/605.1.15")
DEV_DOCS = "https://developer.apple.com/tutorials/data/documentation/"
RN_INDEX = DEV_DOCS + "ios-ipados-release-notes.json"
SEC_INDEX = "https://support.apple.com/en-us/100100"
UPDATES_PAGE = "https://support.apple.com/en-us/149076"   # "About iOS 27 Updates" — đổi khi lên iOS major mới
GUIDE_HOME = "https://support.apple.com/guide/iphone/welcome/ios"
GDMF = "https://gdmf.apple.com/v2/pmv"
DELAY = float(os.environ.get("IOS_INDEX_DELAY", "0.4"))
WORKERS = int(os.environ.get("IOS_INDEX_WORKERS", "6"))


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ───────────────────────────── HTTP ─────────────────────────────
_last_req = 0.0
_rate_lock = threading.Lock()


def _throttle():
    """Giãn cách thời điểm BẮT ĐẦU request ≥ DELAY giây (dùng chung cho mọi luồng)."""
    global _last_req
    with _rate_lock:
        gap = DELAY - (time.time() - _last_req)
        if gap > 0:
            time.sleep(gap)
        _last_req = time.time()


def http_get(url: str, tries: int = 6) -> bytes:
    """GET lịch sự: giãn cách DELAY giây, lùi luỹ thừa khi 429/5xx."""
    wait = 5.0
    for attempt in range(tries):
        _throttle()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                                                   "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                log(f"  HTTP {e.code} {url} — chờ {wait:.0f}s")
                time.sleep(wait)
                wait = min(wait * 2, 120)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < tries - 1:
                log(f"  lỗi mạng {e} — chờ {wait:.0f}s")
                time.sleep(wait)
                wait = min(wait * 2, 120)
                continue
            raise
    raise RuntimeError("unreachable")


def http_json(url: str):
    return json.loads(http_get(url))


# ───────────────────────────── cache thô ─────────────────────────────
def doc_path(source: str, doc_id: str) -> Path:
    return RAW / source / (re.sub(r"[^A-Za-z0-9._-]+", "_", doc_id) + ".json.gz")


def save_doc(doc: dict) -> str:
    """Ghi tài liệu; trả về 'new' | 'changed' | 'same'."""
    body = json.dumps({k: doc[k] for k in ("title", "breadcrumb", "sections")}, ensure_ascii=False, sort_keys=True)
    doc["hash"] = hashlib.sha256(body.encode()).hexdigest()[:16]
    p = doc_path(doc["source"], doc["id"])
    status = "new"
    if p.exists():
        old = load_doc(p)
        if old.get("hash") == doc["hash"]:
            status = "same"
            doc["first_seen"] = old.get("first_seen", old.get("fetched_at"))
            doc["changed_at"] = old.get("changed_at", old.get("fetched_at"))
        else:
            status = "changed"
            doc["first_seen"] = old.get("first_seen", old.get("fetched_at"))
            doc["changed_at"] = doc["fetched_at"]
    else:
        doc["first_seen"] = doc["changed_at"] = doc["fetched_at"]
    p.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    return status


def load_doc(p: Path) -> dict:
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def all_docs():
    for p in sorted(RAW.glob("*/*.json.gz")):
        yield load_doc(p)


def make_doc(source, doc_id, url, title, sections, version="", breadcrumb="", published="", extra=None):
    d = {"source": source, "id": doc_id, "url": url, "title": title, "breadcrumb": breadcrumb,
         "version": version, "published": published, "fetched_at": now_iso(),
         "sections": [s for s in sections if s.get("text", "").strip() or s.get("heading", "").strip()]}
    if extra:
        d.update(extra)
    return d


# ───────────────────────────── HTML → văn bản ─────────────────────────────
class Sectionizer(HTMLParser):
    """Chuyển HTML bài viết thành [{heading, level, text}] theo h1–h4; bỏ ảnh (giữ alt)."""
    BLOCK = {"p", "li", "div", "tr", "br", "ul", "ol", "table", "dd", "dt", "section", "blockquote"}
    SKIP = {"script", "style", "noscript", "svg", "button", "nav", "footer", "form"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections = [{"heading": "", "level": 0, "text": ""}]
        self.in_h = None
        self.hbuf = []
        self.skip = 0
        self.links = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self.in_h = int(tag[1])
            self.hbuf = []
        elif tag == "img" and a.get("alt"):
            self._emit(f" [{a['alt']}] ")
        elif tag == "li":
            self._emit("\n- ")
        elif tag in self.BLOCK:
            self._emit("\n")
        elif tag in ("td", "th"):
            self._emit(" | ")
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if self.in_h and tag == f"h{self.in_h}":
            h = re.sub(r"\s+", " ", "".join(self.hbuf)).strip()
            self.sections.append({"heading": h, "level": self.in_h, "text": ""})
            self.in_h = None
        elif tag in self.BLOCK:
            self._emit("\n")

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_h:
            self.hbuf.append(data)
        else:
            self._emit(data)

    def _emit(self, s):
        self.sections[-1]["text"] += s

    def result(self):
        out = []
        for s in self.sections:
            t = re.sub(r"[ \t ]+", " ", s["text"])
            t = re.sub(r" *\n *", "\n", t)
            t = re.sub(r"\n{2,}", "\n", t).strip()
            if t or s["heading"]:
                out.append({"heading": s["heading"], "level": s["level"], "text": t})
        return out


def sectionize(fragment: str):
    p = Sectionizer()
    p.feed(fragment)
    p.close()
    return p.result(), p.links


# ───────────────────────────── nguồn: release notes ─────────────────────────────
def docc_inline(items, refs) -> str:
    out = []
    for it in items or []:
        t = it.get("type")
        if t == "text":
            out.append(it.get("text", ""))
        elif t == "codeVoice":
            out.append(f"`{it.get('code', '')}`")
        elif t in ("emphasis", "strong", "newTerm", "inlineHead", "subscript", "superscript", "strikethrough"):
            out.append(docc_inline(it.get("inlineContent"), refs))
        elif t == "reference":
            r = refs.get(it.get("identifier"), {})
            ttl = it.get("overridingTitle") or r.get("title") or it.get("identifier", "").rsplit("/", 1)[-1]
            out.append(f"`{ttl}`" if r.get("kind") == "symbol" else ttl)
        elif t == "link":
            out.append(it.get("title") or it.get("destination", ""))
        elif t == "image":
            continue
        elif "inlineContent" in it:
            out.append(docc_inline(it["inlineContent"], refs))
    return "".join(out)


def docc_blocks(blocks, refs, sections, depth=0):
    """Duyệt DocC content blocks; heading mở section mới."""
    ind = "  " * depth
    for b in blocks or []:
        t = b.get("type")
        if t == "heading":
            sections.append({"heading": b.get("text", ""), "level": b.get("level", 2), "text": ""})
            continue
        cur = sections[-1]
        if t == "paragraph":
            cur["text"] += ind + docc_inline(b.get("inlineContent"), refs) + "\n"
        elif t in ("unorderedList", "orderedList"):
            for item in b.get("items", []):
                sub = [{"heading": "", "level": 0, "text": ""}]
                docc_blocks(item.get("content"), refs, sub, depth + 1)
                txt = "\n".join(s["text"].strip() for s in sub if s["text"].strip())
                cur["text"] += ind + "- " + txt.strip() + "\n"
        elif t == "aside":
            sub = [{"heading": "", "level": 0, "text": ""}]
            docc_blocks(b.get("content"), refs, sub, depth)
            label = b.get("name") or b.get("style", "Note").title()
            cur["text"] += f"{ind}{label}: " + " ".join(s["text"].strip() for s in sub) + "\n"
        elif t == "codeListing":
            cur["text"] += "\n".join(b.get("code", [])) + "\n"
        elif t == "table":
            for row in b.get("rows", []):
                cells = []
                for cell in row:
                    sub = [{"heading": "", "level": 0, "text": ""}]
                    docc_blocks(cell, refs, sub, depth)
                    cells.append(" ".join(s["text"].strip() for s in sub))
                cur["text"] += "| " + " | ".join(cells) + " |\n"
        elif "content" in b:
            docc_blocks(b["content"], refs, sections, depth)
        elif "inlineContent" in b:
            cur["text"] += ind + docc_inline(b["inlineContent"], refs) + "\n"


def version_from_title(title: str) -> str:
    m = re.search(r"\b(\d+(?:\.\d+){0,2})\b", title)
    return m.group(1) if m else ""


def fetch_release_notes(major: str, stats: dict):
    log(f"[release-notes] mục lục {RN_INDEX}")
    idx = http_json(RN_INDEX)
    want = []
    for r in idx.get("references", {}).values():
        ttl = r.get("title", "")
        if re.match(rf"iOS & iPadOS {major}(\.\d+)* Release Notes$", ttl) and r.get("url"):
            want.append((ttl, r["url"]))
    for ttl, rel in sorted(set(want)):
        url = "https://developer.apple.com" + rel
        d = http_json(DEV_DOCS + rel.removeprefix("/documentation/") + ".json")
        refs = d.get("references", {})
        sections = [{"heading": "", "level": 0, "text": docc_inline(d.get("abstract"), refs) + "\n"}]
        for sec in d.get("primaryContentSections", []):
            docc_blocks(sec.get("content"), refs, sections)
        doc = make_doc("release-notes", rel.rsplit("/", 1)[-1], url, ttl, sections,
                       version=version_from_title(ttl), breadcrumb="Apple Developer › iOS & iPadOS Release Notes")
        st = save_doc(doc)
        stats[st] = stats.get(st, 0) + 1
        stats.setdefault("docs", []).append((doc["source"], ttl, st))
        log(f"  {st:7} {ttl}")


# ───────────────────────────── nguồn: security + updates (support.apple.com) ─────────────────────────────
def kb_article(url: str):
    """Trang KB support.apple.com → (title, sections). Lấy từ <h1> tới hết nội dung bài."""
    h = http_get(url).decode("utf-8", "replace")
    i = h.find("<h1")
    end_markers = ['class="gb-footer', 'id="ac-globalfooter', 'class="article-feedback', "Helpful?", "<footer"]
    ends = [h.find(m, i) for m in end_markers]
    ends = [e for e in ends if e > i]
    frag = h[i:min(ends) if ends else len(h)]
    secs, links = sectionize(frag)
    title = secs[0]["heading"] if secs and secs[0]["heading"] else (secs[1]["heading"] if len(secs) > 1 else url)
    return title, secs, h, links


def fetch_security(major: str, stats: dict):
    log(f"[security] mục lục {SEC_INDEX}")
    h = http_get(SEC_INDEX).decode("utf-8", "replace")
    links = re.findall(r'<a href="(https://support\.apple\.com/en-us/\d+)"[^>]*>\s*(iOS ' + re.escape(major) + r'(?:\.\d+)*(?: and iPadOS [\d.]+)?)\s*<', h)
    seen = set()
    for url, label in links:
        if url in seen:
            continue
        seen.add(url)
        title, secs, _, _ = kb_article(url)
        doc = make_doc("security", url.rsplit("/", 1)[-1], url, title, secs,
                       version=version_from_title(label), breadcrumb="Apple security releases")
        st = save_doc(doc)
        stats[st] = stats.get(st, 0) + 1
        stats.setdefault("docs", []).append((doc["source"], title, st))
        log(f"  {st:7} {title}")


def fetch_updates(major: str, stats: dict):
    log(f"[updates] {UPDATES_PAGE}")
    title, secs, _, _ = kb_article(UPDATES_PAGE)
    if f"iOS {major}" not in title:
        raise RuntimeError(f"Trang {UPDATES_PAGE} là '{title}', không phải 'About iOS {major} Updates'. "
                           f"Tìm ID bài 'About iOS {major} Updates' trên support.apple.com rồi sửa UPDATES_PAGE trong tools/ios_index.py")
    # Gắn số phiên bản vào từng section "iOS 27.x" để tìm theo phiên bản
    doc = make_doc("updates", UPDATES_PAGE.rsplit("/", 1)[-1], UPDATES_PAGE, title, secs,
                   version=major, breadcrumb="Apple Support › About iOS updates")
    st = save_doc(doc)
    stats[st] = stats.get(st, 0) + 1
    stats.setdefault("docs", []).append((doc["source"], title, st))
    log(f"  {st:7} {title}")


# ───────────────────────────── nguồn: iPhone User Guide ─────────────────────────────
class TocParser(HTMLParser):
    """Mục lục User Guide: URL chủ đề → breadcrumb (các section lồng nhau)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []       # tên section theo độ sâu <ul>
        self.ul_depth = 0
        self.pending = None   # tên section vừa đọc từ <button class=section>
        self.ul_section = []  # mỗi <ul> mở: tên section của nó (hoặc None)
        self.in_name = False
        self.name_buf = []
        self.cur = None       # 'section' | ('topic', href)
        self.topics = []      # (url, title, breadcrumb)
        self.active = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "ul" and ("toc" in (a.get("class") or "").split() or self.active):
            self.active = True
            self.ul_section.append(self.pending)
            self.pending = None
        elif not self.active:
            return
        elif tag == "button" and "section" in (a.get("class") or ""):
            self.cur = "section"
        elif tag == "a" and "toc-item" in (a.get("class") or ""):
            self.cur = ("topic", a.get("href", ""))
        elif tag == "span" and a.get("class") == "name" and self.cur:
            self.in_name = True
            self.name_buf = []

    def handle_endtag(self, tag):
        if not self.active:
            return
        if tag == "span" and self.in_name:
            self.in_name = False
            name = re.sub(r"\s+", " ", "".join(self.name_buf)).strip()
            if self.cur == "section":
                self.pending = name
            elif isinstance(self.cur, tuple):
                crumb = " › ".join(s for s in self.ul_section if s)
                self.topics.append((self.cur[1], name, crumb))
            self.cur = None
        elif tag == "ul":
            self.ul_section.pop()
            if not self.ul_section:
                self.active = False

    def handle_data(self, data):
        if self.in_name:
            self.name_buf.append(data)


def norm_guide_url(u: str) -> str:
    m = re.search(r"/guide/iphone/([a-z0-9-]+)/", u)
    return f"https://support.apple.com/guide/iphone/{m.group(1)}/ios" if m else u


def parse_guide_page(h: str):
    i = h.find("<div class='AppleTopic")
    if i < 0:
        i = h.find("<h1>")
    e = h.find("<div id='aside-hidden-content'", i)
    frag = h[i:e if e > i else len(h)]
    # bỏ khối "See also" (chỉ là danh sách liên kết)
    secs, _ = sectionize(frag)
    meta = {}
    for k in ("publish_date", "os_version", "topic_id"):
        m = re.search(k + r'\s*:\s*[`"]([^`"]*)', h)
        if m:
            meta[k] = m.group(1).strip()
    pd = meta.get("publish_date", "")
    if re.fullmatch(r"\d{8}", pd):
        meta["publish_date"] = f"{pd[4:]}-{pd[:2]}-{pd[2:4]}"
    return secs, meta


def fetch_guide(stats: dict, refresh: bool, max_age_days: float | None, target: str = ""):
    log(f"[guide] mục lục {GUIDE_HOME}")
    home = http_get(GUIDE_HOME).decode("utf-8", "replace")
    tp = TocParser()
    tp.feed(home)
    topics, seen = [], set()
    for href, title, crumb in tp.topics:
        u = norm_guide_url(href)
        if u in seen or "/guide/iphone/" not in u:
            continue
        seen.add(u)
        topics.append((u, title, crumb))
    log(f"  {len(topics)} chủ đề trong mục lục")
    if len(topics) < 200:
        raise RuntimeError(f"Mục lục User Guide chỉ có {len(topics)} chủ đề — cấu trúc trang có thể đã đổi, dừng để tránh xoá nhầm.")
    keep = set()
    todo = []
    for u, title, crumb in topics:
        slug = u.split("/guide/iphone/")[1].split("/")[0]
        keep.add(slug)
        p = doc_path("guide", slug)
        if p.exists() and refresh and target:
            # đang tải lại vì đổi phiên bản: trang đã tải cho đúng phiên bản này thì bỏ qua (tiếp tục được khi bị ngắt)
            if load_doc(p).get("target_ios") == target:
                stats["g_cached"] = stats.get("g_cached", 0) + 1
                continue
        if p.exists() and not refresh:
            if max_age_days is None:
                stats["g_cached"] = stats.get("g_cached", 0) + 1
                continue
            old = load_doc(p)
            age = (dt.datetime.now().astimezone() - dt.datetime.fromisoformat(old["fetched_at"])).total_seconds() / 86400
            if age < max_age_days:
                stats["g_cached"] = stats.get("g_cached", 0) + 1
                continue
        todo.append((u, title, crumb, slug))
    log(f"  cần tải {len(todo)} trang ({WORKERS} luồng), dùng cache {stats.get('g_cached', 0)}")
    lock = threading.Lock()
    errors = 0
    done = 0

    def one(item):
        nonlocal errors, done
        u, title, crumb, slug = item
        try:
            h = http_get(u).decode("utf-8", "replace")
            secs, meta = parse_guide_page(h)
            if secs and secs[0]["heading"] == "" and not secs[0]["text"]:
                secs = secs[1:]
            ttl = next((x["heading"] for x in secs if x["level"] == 1), title)
            doc = make_doc("guide", slug, u, ttl, secs, version=meta.get("os_version", ""),
                           breadcrumb="iPhone User Guide" + (" › " + crumb if crumb else ""),
                           published=meta.get("publish_date", ""), extra={"toc_title": title, "target_ios": target})
            st = save_doc(doc)
        except Exception as e:  # một trang lỗi không làm hỏng cả lượt
            with lock:
                errors += 1
            log(f"  ! {u}: {e}")
            return
        with lock:
            stats["g_" + st] = stats.get("g_" + st, 0) + 1
            if st != "same":
                stats.setdefault("docs", []).append(("guide", ttl, st))
            done += 1
            if done % 50 == 0:
                log(f"  {done}/{len(todo)}  (mới {stats.get('g_new', 0)}, đổi {stats.get('g_changed', 0)}, giữ {stats.get('g_same', 0)}, lỗi {errors})")

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(one, todo))
    # chủ đề đã bị Apple gỡ khỏi mục lục
    removed = []
    for p in (RAW / "guide").glob("*.json.gz"):
        slug = p.name.removesuffix(".json.gz")
        if slug not in keep:
            removed.append(slug)
            p.unlink()
    if removed:
        stats["removed"] = len(removed)
        stats.setdefault("docs", []).extend(("guide", s, "removed") for s in removed)
    stats["guide_errors"] = errors


# ───────────────────────────── nguồn: local ─────────────────────────────
def devicectl_json(args):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "o.json"
        try:
            subprocess.run(["xcrun", "devicectl", *args, "--json-output", str(out)],
                           capture_output=True, timeout=90, check=True)
            return json.loads(out.read_text())["result"]
        except Exception:
            return None


def device_info():
    """Hồ sơ iPhone qua devicectl; None nếu máy không kết nối."""
    det = devicectl_json(["device", "info", "details", "--device", DEVICE_UDID])
    if not det:
        return None
    dp = det.get("deviceProperties", {})
    hp = det.get("hardwareProperties", {})
    info = {
        "name": dp.get("name"), "osVersion": dp.get("osVersionNumber"), "osBuild": dp.get("osBuildUpdate"),
        "productType": hp.get("productType"), "marketingName": hp.get("marketingName"),
        "deviceType": hp.get("deviceType"), "cpuType": (hp.get("cpuType") or {}).get("name"),
        "udid": hp.get("udid"), "developerMode": dp.get("developerModeStatus"),
        "bootedFromSnapshot": dp.get("bootedFromSnapshot"), "ddiServicesAvailable": dp.get("ddiServicesAvailable"),
        "supportedCPUTypes": [c.get("name") for c in hp.get("supportedCPUTypes", [])],
        "capabilities": sorted(c.get("name", "") for c in det.get("capabilities", [])),
    }
    apps = devicectl_json(["device", "info", "apps", "--device", DEVICE_UDID,
                           "--include-default-apps", "--include-removable-apps"])
    if apps:
        info["apps"] = sorted(({"name": a.get("name"), "bundleIdentifier": a.get("bundleIdentifier"),
                                "version": a.get("version"), "builtByDeveloper": a.get("builtByDeveloper"),
                                "removable": a.get("removable"), "defaultApp": a.get("defaultApp")}
                               for a in apps.get("apps", [])), key=lambda a: (a["name"] or "").lower())
    else:
        log("  ⚠ không đọc được danh sách app (iPhone đang khoá?) — mở khoá iPhone rồi chạy update để làm mới")
    return info


def save_profile(device: dict, profile: Path = PROFILE, apps_file: Path = APPS) -> dict:
    """Ghi hồ sơ iPhone (commit được) và danh sách app (riêng tư) ra hai file; trả về hồ sơ đầy đủ.

    iPhone khoá nên không đọc được app: giữ danh sách của lần trước.
    """
    device = dict(device)
    if device.get("apps"):
        device["apps_captured_at"] = device["captured_at"]
        apps_file.write_text(json.dumps({k: device[k] for k in ("apps_captured_at", "apps")},
                                        ensure_ascii=False, indent=2) + "\n")
    elif apps_file.exists():
        device.update(json.loads(apps_file.read_text()))
    public = {k: v for k, v in device.items() if k not in ("apps", "apps_captured_at")}
    profile.write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n")
    return device


def load_profile(profile: Path = PROFILE, apps_file: Path = APPS) -> dict | None:
    if not profile.exists():
        return None
    device = json.loads(profile.read_text())
    if apps_file.exists():
        device.update(json.loads(apps_file.read_text()))
    return device


def build_local_docs(device: dict | None, stats: dict):
    # 1) README repo: mỗi mục "## ..." là một section
    readme = (ROOT / "README.md").read_text()
    secs, cur = [], {"heading": "README", "level": 1, "text": ""}
    for line in readme.splitlines():
        m = re.match(r"^(#{2,3}) (.*)", line)
        if m:
            secs.append(cur)
            cur = {"heading": m.group(2), "level": len(m.group(1)), "text": ""}
        else:
            cur["text"] += line + "\n"
    secs.append(cur)
    save_doc(make_doc("local", "repo-readme", "README.md",
                      "IPhone-controller README — điều khiển iPhone qua WDA + mobile-mcp (khả năng, giới hạn)",
                      secs, breadcrumb="Repo"))

    # 2) Hồ sơ iPhone (giữ bản cũ nếu máy không kết nối)
    if device:
        device = save_profile({**device, "captured_at": now_iso()})
    elif device := load_profile():
        log(f"  iPhone không kết nối — dùng hồ sơ đã lưu ({device.get('captured_at')})")
    if device:
        s = [{"heading": "Device", "level": 2, "text": "\n".join(
            f"{k}: {v}" for k, v in device.items() if k not in ("apps", "capabilities") and v is not None)}]
        if device.get("capabilities"):
            s.append({"heading": "devicectl capabilities (what the Mac can do with this iPhone)", "level": 2,
                      "text": "\n".join("- " + c for c in device["capabilities"])})
        if device.get("apps"):
            def fmt(a):
                tags = [t for t, f in (("dev-signed", a.get("builtByDeveloper")), ("system", a.get("defaultApp"))) if f]
                return f"- {a['name']} — bundle id `{a['bundleIdentifier']}` v{a.get('version')}" + (f" ({', '.join(tags)})" if tags else "")
            apps = device["apps"]
            for i in range(0, len(apps), 40):
                s.append({"heading": f"Installed apps and bundle IDs ({i + 1}-{min(i + 40, len(apps))} of {len(apps)})",
                          "level": 2, "text": "\n".join(fmt(a) for a in apps[i:i + 40])})
        save_doc(make_doc("local", "device-profile", "knowledge/ios/device-profile.json",
                          f"This iPhone: {device.get('marketingName')} ({device.get('productType')}) iOS {device.get('osVersion')} build {device.get('osBuild')}",
                          s, version=device.get("osVersion") or "", breadcrumb="Local device",
                          published=(device.get("captured_at") or "")[:10]))

    # 3) Framework trong SDK Xcode (ghi rõ phiên bản SDK — có thể khác iOS trên máy)
    try:
        sdk = subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], capture_output=True, text=True, timeout=30).stdout.strip()
        ver = subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-version"], capture_output=True, text=True, timeout=30).stdout.strip()
        fws = sorted(p.name.removesuffix(".framework") for p in Path(sdk, "System/Library/Frameworks").glob("*.framework"))
        chunks = [fws[i:i + 80] for i in range(0, len(fws), 80)]
        save_doc(make_doc("local", "sdk-frameworks",
                          f"file://{sdk}/System/Library/Frameworks",
                          f"Xcode iPhoneOS SDK {ver} public frameworks ({len(fws)})",
                          [{"heading": f"Frameworks {i * 80 + 1}-{i * 80 + len(c)} (SDK {ver}, not necessarily the device iOS version)",
                            "level": 2, "text": ", ".join(c)} for i, c in enumerate(chunks)],
                          version=ver, breadcrumb="Local Xcode SDK"))
    except Exception as e:
        log(f"  bỏ qua SDK: {e}")
    stats["local"] = "ok"


# ───────────────────────────── phiên bản ─────────────────────────────
def latest_public_ios(model: str = DEVICE_MODEL):
    try:
        d = http_json(GDMF)
    except Exception as e:
        log(f"  không đọc được gdmf: {e}")
        return None
    best = None
    for a in d.get("PublicAssetSets", {}).get("iOS", []):
        if model in a.get("SupportedDevices", []):
            v = a["ProductVersion"]
            if best is None or vkey(v) > vkey(best["ProductVersion"]):
                best = a
    return best and {"version": best["ProductVersion"], "build": best.get("Build"), "posted": best.get("PostingDate")}


def vkey(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def read_manifest():
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}


# ───────────────────────────── build ─────────────────────────────
def clean_text(t: str) -> str:
    t = re.sub(r"(^|\n)-\s*\n+", r"\1- ", t)      # "-\nmục" → "- mục"
    return re.sub(r"\n{2,}", "\n", t).strip()


CHUNK_TARGET = {"security": 700, "local": 1400}
VER_HEAD = re.compile(r"^iOS (\d+(?:\.\d+)+)\b")


def chunk_sections(doc: dict, hard_factor=1.8):
    """Gộp section nhỏ / tách section lớn. Mỗi chunk: (heading-path, text, version).

    heading-path giữ tiêu đề cha (vd "Live Caller ID Lookup › Deprecations") để BM25 bắt được ngữ cảnh.
    Tiêu đề dạng "iOS 27.3" đặt version riêng cho các chunk bên dưới (trang About iOS Updates).
    """
    target = CHUNK_TARGET.get(doc["source"], 1800)
    hard = int(target * hard_factor)
    out = []
    stack = {}            # level → heading
    buf, buf_head, buf_ver = "", "", doc["version"]
    cur_ver = doc["version"]

    def flush():
        nonlocal buf
        if buf.strip():
            out.append((buf_head, buf.strip(), buf_ver))
        buf = ""

    for s in doc["sections"]:
        lvl, h, t = s["level"], s["heading"], clean_text(s["text"])
        if h and lvl:
            for k in [k for k in stack if k >= lvl]:
                del stack[k]
            if lvl > 1:
                stack[lvl] = h
            m = VER_HEAD.match(h)
            if m and lvl <= 3:
                cur_ver = m.group(1)
        path = " › ".join(stack[k] for k in sorted(stack))
        if not t:
            continue
        new_group = bool(h) and lvl == 2
        if buf and (len(buf) + len(t) > target or (new_group and len(buf) > target // 3) or cur_ver != buf_ver):
            flush()
        if not buf:
            buf_head, buf_ver = path, cur_ver
        elif h:
            buf += f"[{h}]\n"
        if len(t) > hard:
            for line in t.split("\n"):
                if buf and len(buf) + len(line) > target:
                    flush()
                    buf_head, buf_ver = path, cur_ver
                buf += line + "\n"
            continue
        buf += t + "\n"
    flush()
    return out


def build():
    if not RAW.exists():
        sys.exit("Chưa có cache thô. Chạy: python3 -I tools/ios_index.py update")
    tmp = DB.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    c = sqlite3.connect(tmp)
    c.executescript("""
      CREATE TABLE docs(doc_id TEXT PRIMARY KEY, source TEXT, url TEXT, title TEXT, breadcrumb TEXT,
                        version TEXT, published TEXT, fetched_at TEXT, changed_at TEXT, hash TEXT, raw TEXT);
      CREATE VIRTUAL TABLE chunks USING fts5(
        title, breadcrumb, heading, body,
        doc_id UNINDEXED, source UNINDEXED, url UNINDEXED, version UNINDEXED, seq UNINDEXED,
        tokenize = 'porter unicode61 remove_diacritics 2');
      CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    nd = nc = 0
    per_source = {}
    for d in all_docs():
        did = f"{d['source']}:{d['id']}"
        d["version"] = version_from_title(d.get("version", "")) or d.get("version", "")   # "iOS 27, 27" → "27"
        c.execute("INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (did, d["source"], d["url"], d["title"], d["breadcrumb"], d["version"], d.get("published", ""),
                   d["fetched_at"], d.get("changed_at", ""), d.get("hash", ""),
                   json.dumps(d["sections"], ensure_ascii=False)))
        nd += 1
        for i, (h, body, ver) in enumerate(chunk_sections(d)):
            c.execute("INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?,?)",
                      (d["title"], d["breadcrumb"], h, body, did, d["source"], d["url"], ver, i))
            nc += 1
        per_source[d["source"]] = per_source.get(d["source"], 0) + 1
    c.execute("INSERT INTO meta VALUES('built_at', ?)", (now_iso(),))
    c.commit()
    c.execute("INSERT INTO chunks(chunks) VALUES('optimize')")
    c.commit()
    c.close()
    os.replace(tmp, DB)
    log(f"Đã build {DB.relative_to(ROOT)}: {nd} tài liệu, {nc} đoạn — {per_source}")
    return {"docs": nd, "chunks": nc, "per_source": per_source}


# ───────────────────────────── tìm kiếm ─────────────────────────────
def load_aliases():
    try:
        return json.loads(ALIASES.read_text())
    except FileNotFoundError:
        return {}


STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are", "how", "what", "do", "i",
        "my", "can", "with", "does", "it", "be", "by", "at", "from", "this", "that", "iphone", "ios"}


def build_match(query: str):
    """Trả về (and_expr, or_expr) cho FTS5. Mở rộng cụm tiếng Việt bằng vi_aliases.json."""
    q = query.lower()
    extra = []
    for vi, en in sorted(load_aliases().items(), key=lambda kv: -len(kv[0])):
        if vi.lower() in q:
            extra.append(en)
            q = q.replace(vi.lower(), " ")
    terms = [t for t in re.findall(r"[\w.]+", q, flags=re.UNICODE) if t not in STOP and len(t) > 1]
    # bỏ từ tiếng Việt còn sót (có dấu) nếu đã có từ tiếng Anh từ alias
    ascii_terms = [t for t in terms if t.isascii()]
    if extra:
        terms = ascii_terms
    groups = []
    for t in terms:
        groups.append('"' + t.replace('"', '') + '"')
    for en in extra:
        # "A|B" = một trong các lựa chọn; mỗi lựa chọn nhiều từ là một cụm (phrase)
        alts = [" ".join(re.findall(r"\w+", a.lower())) for a in en.split("|")]
        alts = [a for a in alts if a]
        if alts:
            groups.append("(" + " OR ".join(f'"{a}"' for a in alts) + ")")
    if not groups:
        return None, None
    and_expr = " AND ".join(groups)
    flat = sorted({w for g in groups for w in re.findall(r'"([^"]+)"', g)})
    or_expr = " OR ".join(f'"{w}"' for w in flat)
    return and_expr, or_expr


def search(query, k=8, source=None, version=None):
    if not DB.exists():
        sys.exit("Chưa có chỉ mục. Chạy: python3 -I tools/ios_index.py update")
    c = sqlite3.connect(DB)
    and_expr, or_expr = build_match(query)
    if not and_expr:
        return []
    where, params = "", []
    if source:
        where += " AND source = ?"
        params.append(source)
    if version:
        where += " AND version LIKE ?"
        params.append(f"%{version}%")
    sql = f"""SELECT rowid, title, breadcrumb, heading, url, source, version, doc_id, seq,
                     snippet(chunks, 3, '«', '»', ' … ', 24) AS snip,
                     bm25(chunks, 6.0, 1.5, 3.0, 1.0) AS score, body
              FROM chunks WHERE chunks MATCH ? {where} ORDER BY score LIMIT ?"""
    rows, seen = [], set()
    for expr in (and_expr, or_expr):
        try:
            res = c.execute(sql, [expr, *params, k * 3]).fetchall()
        except sqlite3.OperationalError as e:
            log(f"  truy vấn FTS lỗi ({expr}): {e}")
            continue
        for r in res:
            if r[0] in seen:
                continue
            seen.add(r[0])
            rows.append(r)
        if len(rows) >= k:
            break
    # tối đa 2 đoạn mỗi tài liệu để kết quả đa dạng hơn
    out, per_doc = [], {}
    for r in rows:
        if per_doc.get(r[7], 0) >= 2:
            continue
        per_doc[r[7]] = per_doc.get(r[7], 0) + 1
        out.append({"chunk_id": r[0], "title": r[1], "breadcrumb": r[2], "heading": r[3], "url": r[4],
                    "source": r[5], "version": r[6], "doc_id": r[7], "snippet": re.sub(r"\s+", " ", r[9]),
                    "score": round(r[10], 3), "body": r[11]})
        if len(out) >= k:
            break
    return out


def show(ref: str):
    c = sqlite3.connect(DB)
    row = None
    if ref.isdigit():
        r = c.execute("SELECT doc_id FROM chunks WHERE rowid = ?", (int(ref),)).fetchone()
        ref = r[0] if r else ref
    row = c.execute("SELECT doc_id, source, url, title, breadcrumb, version, published, fetched_at, raw "
                    "FROM docs WHERE doc_id = ? OR url = ? OR url = ?", (ref, ref, norm_guide_url(ref))).fetchone()
    if not row:
        sys.exit(f"Không tìm thấy: {ref}")
    print(f"# {row[3]}\n{row[4]}\nnguồn: {row[1]} · iOS {row[5] or '?'} · xuất bản {row[6] or '?'} · tải {row[7]}\n{row[2]}\n")
    for s in json.loads(row[8]):
        if s["heading"]:
            print("#" * max(2, s["level"]) + " " + s["heading"])
        if s["text"]:
            print(clean_text(s["text"]) + "\n")


# ───────────────────────────── update / status ─────────────────────────────
def detect_version(arg_version):
    dev = device_info()
    if arg_version:
        return arg_version, dev, "tham số --version"
    if dev and dev.get("osVersion"):
        return dev["osVersion"], dev, "iPhone (devicectl)"
    m = read_manifest()
    if m.get("ios_version"):
        return m["ios_version"], None, "manifest (iPhone không kết nối)"
    sys.exit("Không xác định được phiên bản iOS: iPhone không kết nối và chưa có manifest. Dùng --version 27.3")


def update(args, build_after=True):
    old = read_manifest()
    version, dev, how = detect_version(args.version)
    major = version.split(".")[0]
    log(f"iOS mục tiêu: {version} (từ {how}); bản trước trong chỉ mục: {old.get('ios_version', '—')}")
    latest = latest_public_ios()
    if latest:
        log(f"Apple (gdmf) bản iOS công khai mới nhất cho {DEVICE_MODEL}: {latest['version']} ({latest['build']}, {latest['posted']})")
    stats: dict = {}
    failures = []
    for name, fn in (("release-notes", lambda: fetch_release_notes(major, stats)),
                     ("security", lambda: fetch_security(major, stats)),
                     ("updates", lambda: fetch_updates(major, stats))):
        try:
            fn()
        except Exception as e:
            failures.append(f"{name}: {e}")
            log(f"  ✗ {name}: {e}")
    if not args.skip_guide:
        try:
            by_version = bool(old.get("ios_version") and old["ios_version"] != version)
            fetch_guide(stats, refresh=args.refresh_guide or by_version, max_age_days=args.guide_max_age,
                        target="" if args.refresh_guide else version)
        except Exception as e:
            failures.append(f"guide: {e}")
            log(f"  ✗ guide: {e}")
    build_local_docs(dev, stats)
    if not build_after:
        return
    b = build()
    man = {
        "ios_version": version, "ios_build": (dev or {}).get("osBuild") or old.get("ios_build"),
        "version_source": how, "device_model": DEVICE_MODEL,
        "apple_latest": latest, "updated_at": now_iso(),
        "docs": b["docs"], "chunks": b["chunks"], "per_source": b["per_source"],
        "failures": failures,
    }
    MANIFEST.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n")
    # changelog
    changed = [d for d in stats.get("docs", []) if d[2] != "same"]
    lines = [f"\n## {man['updated_at'][:16]} — iOS {version}" + (f" (trước: {old.get('ios_version')})" if old.get("ios_version") and old.get("ios_version") != version else ""),
             f"- {b['docs']} tài liệu, {b['chunks']} đoạn: {b['per_source']}",
             f"- User Guide: mới {stats.get('g_new', 0)}, đổi {stats.get('g_changed', 0)}, giữ nguyên {stats.get('g_same', 0)}, dùng cache {stats.get('g_cached', 0)}, gỡ {stats.get('removed', 0)}" if not args.skip_guide else "- User Guide: bỏ qua (--skip-guide)"]
    if latest and vkey(latest["version"]) > vkey(version):
        lines.append(f"- ⚠ Apple đã có iOS {latest['version']} — iPhone đang {version}")
    for src, ttl, st in changed[:60]:
        lines.append(f"  - [{st}] {src}: {ttl}")
    if len(changed) > 60:
        lines.append(f"  - … và {len(changed) - 60} mục khác")
    if stats.get("guide_errors"):
        lines.append(f"- ⚠ {stats['guide_errors']} trang User Guide tải lỗi — chạy lại update để thử lại (trang đã có được giữ trong cache)")
    if failures:
        lines += [f"- ✗ lỗi: {f}" for f in failures]
    if not CHANGELOG.exists():
        CHANGELOG.write_text("# Lịch sử cập nhật chỉ mục iOS\n")
    with CHANGELOG.open("a") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    if failures:
        sys.exit(1)


def status():
    m = read_manifest()
    print(json.dumps(m, ensure_ascii=False, indent=2) if m else "Chưa có manifest.")
    if DB.exists():
        c = sqlite3.connect(DB)
        print("DB:", c.execute("SELECT count(*) FROM docs").fetchone()[0], "tài liệu,",
              c.execute("SELECT count(*) FROM chunks").fetchone()[0], "đoạn")
    dev = device_info()
    print("iPhone hiện tại:", f"iOS {dev['osVersion']} ({dev['osBuild']})" if dev else "không kết nối")
    if dev and m.get("ios_version") and dev["osVersion"] != m["ios_version"]:
        print(f"⚠ iPhone đang iOS {dev['osVersion']} nhưng chỉ mục là {m['ios_version']} → chạy update")


def main():
    ap = argparse.ArgumentParser(description="Chỉ mục tri thức iOS (FTS5/BM25)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("update", "fetch"):
        p = sub.add_parser(name)
        p.add_argument("--version", help="ép phiên bản iOS (mặc định đọc từ iPhone qua devicectl)")
        p.add_argument("--skip-guide", action="store_true", help="không tải iPhone User Guide (nhanh)")
        p.add_argument("--refresh-guide", action="store_true", help="tải lại toàn bộ User Guide")
        p.add_argument("--guide-max-age", type=float, default=None,
                       help="tải lại trang User Guide cũ hơn N ngày (mặc định: giữ cache, trừ khi đổi phiên bản iOS)")
    sub.add_parser("build")
    sub.add_parser("status")
    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("-k", type=int, default=8)
    p.add_argument("--source", choices=["release-notes", "security", "updates", "guide", "local"])
    p.add_argument("--version", help="lọc theo phiên bản, vd 27.3")
    p.add_argument("--full", action="store_true", help="in toàn văn đoạn")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("ref")
    a = ap.parse_args()

    if a.cmd == "update":
        update(a)
    elif a.cmd == "fetch":
        update(a, build_after=False)
    elif a.cmd == "build":
        build()
    elif a.cmd == "status":
        status()
    elif a.cmd == "show":
        show(a.ref)
    elif a.cmd == "search":
        res = search(a.query, a.k, a.source, a.version)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return
        if not res:
            print("Không có kết quả. Thử từ khoá tiếng Anh khác (tên tính năng/app/setting).")
        for i, r in enumerate(res, 1):
            print(f"[{i}] {r['title']}" + (f" — {r['heading']}" if r['heading'] and r['heading'] != r['title'] else ""))
            print(f"    {r['source']} · iOS {r['version'] or '?'} · chunk {r['chunk_id']} · {r['url']}")
            print(f"    {r['breadcrumb']}")
            print("    " + (r["body"].replace("\n", "\n    ") if a.full else r["snippet"]))
            print()


if __name__ == "__main__":
    main()
