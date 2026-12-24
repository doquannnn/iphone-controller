#!/usr/bin/env -S python3 -I
"""Kiểm thử chỉ mục iOS: câu hỏi có đáp án biết trước → URL đúng phải nằm trong top-K.

Chạy:  python3 -I tests/test_ios_index.py        (cần đã chạy tools/ios_index.py update)
"""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ios_index as ix  # noqa: E402

RN273 = "ios-ipados-27_3-release-notes"
RN27 = "ios-ipados-27-release-notes"

# (truy vấn, đoạn URL mong đợi hoặc "title:<chữ thường>", top-K, bộ lọc nguồn)
CASES = [
    ("NEURLFilter user tiers deprecated", RN273, 3, None),
    ("Live Caller ID Lookup shard count power of two", RN273, 3, None),
    ("StoreKit 27.3 resolved issues", RN273, 3, None),
    ("canOpenURL deprecated", RN27, 3, None),
    ("CVE-2026-113919", "en-us/150141", 1, None),
    ("Always-On Processor privileged network position", "en-us/150141", 3, None),
    ("CVE-2026-114015", "en-us/150281", 1, None),
    ("MobileBackup SQLite database arbitrary code execution", "en-us/150281", 3, "security"),
    ("Vertical Tabs Adaptive Dark Mode Safari", "en-us/149076", 3, None),
    ("Health Age Longevity tab", "en-us/149076", 3, None),
    ("Stocks widget Home Screen", "iphd2f15d06e", 3, "guide"),
    ("iPhone models compatible with iOS 27", "iphe3fa5df43", 3, "guide"),
    ("take a screenshot", "iphc872c0115", 3, "guide"),
    ("Developer Mode WebDriverAgent signing 7 days", "README.md", 3, "local"),
    # Câu hỏi tiếng Việt qua bảng vi_aliases.json
    ("lỗ hổng Accessibility iOS 27.3", "en-us/150141", 3, "security"),
    ("tiện ích chứng khoán Stocks trên màn hình chính", "iphd2f15d06e", 3, "guide"),
    ("chế độ tập trung Focus", "title:focus", 5, "guide"),
]


class KnownAnswers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ix.DB.exists():
            raise unittest.SkipTest("Chưa có chỉ mục — chạy tools/ios_index.py update")
        c = sqlite3.connect(ix.DB)
        cls.sources = {r[0] for r in c.execute("SELECT DISTINCT source FROM docs")}

    def test_known_answers(self):
        for q, want, k, src in CASES:
            with self.subTest(q=q):
                if src and src not in self.sources:
                    self.skipTest(f"chưa có nguồn {src}")
                res = ix.search(q, k=k, source=src)
                urls = [r["url"] for r in res]
                if want.startswith("title:"):   # so khớp tiêu đề tài liệu
                    hit = any(want[6:] in r["title"].lower() for r in res)
                else:                           # so khớp URL (mã chủ đề User Guide là iphXXXXXXXX)
                    hit = any(want in u for u in urls)
                self.assertTrue(hit, f"{q!r}: không thấy {want!r} trong top-{k}: {[(r['title'], r['url']) for r in res]}")

    def test_version_filter(self):
        res = ix.search("Siri AI", k=10, version="27.3")
        self.assertTrue(res)
        self.assertTrue(all("27.3" in r["version"] for r in res), [r["version"] for r in res])

    def test_heading_path_keeps_parent(self):
        res = ix.search("Live Caller ID Lookup deprecations", k=3, source="release-notes")
        self.assertTrue(any("Live Caller ID Lookup" in r["heading"] for r in res), [r["heading"] for r in res])

    def test_all_sources_present(self):
        for s in ("release-notes", "security", "updates", "guide", "local"):
            self.assertIn(s, self.sources)

    def test_guide_size(self):
        n = sqlite3.connect(ix.DB).execute("SELECT count(*) FROM docs WHERE source='guide'").fetchone()[0]
        self.assertGreater(n, 900)

    def test_build_is_deterministic(self):
        c = sqlite3.connect(ix.DB)
        before = c.execute("SELECT count(*) FROM chunks").fetchone()[0]
        c.close()
        subprocess.run([sys.executable, "-I", str(ROOT / "tools/ios_index.py"), "build"], check=True, capture_output=True)
        after = sqlite3.connect(ix.DB).execute("SELECT count(*) FROM chunks").fetchone()[0]
        self.assertEqual(before, after)


class PrivateAppList(unittest.TestCase):
    """Repo công khai: danh sách app chỉ nằm ở device-apps.json (gitignore)."""

    def test_split_and_keep_when_locked(self):
        with tempfile.TemporaryDirectory() as d:
            prof, apps = Path(d, "p.json"), Path(d, "a.json")
            full = ix.save_profile({"osVersion": "1", "captured_at": "t1", "apps": [{"name": "X"}]}, prof, apps)
            self.assertEqual(full["apps"], [{"name": "X"}])
            self.assertEqual(json.loads(prof.read_text()), {"osVersion": "1", "captured_at": "t1"})
            # iPhone khoá: không đọc được app → giữ danh sách và thời điểm cũ
            locked = ix.save_profile({"osVersion": "2", "captured_at": "t2"}, prof, apps)
            self.assertEqual((locked["apps"], locked["apps_captured_at"]), ([{"name": "X"}], "t1"))
            self.assertNotIn("apps", json.loads(prof.read_text()))
            self.assertEqual(ix.load_profile(prof, apps), locked)

    def test_committed_profile_has_no_apps(self):
        self.assertNotIn("apps", json.loads(ix.PROFILE.read_text()))

    def test_app_list_is_gitignored(self):
        r = subprocess.run(["git", "check-ignore", "-q", str(ix.APPS)], cwd=ROOT)
        self.assertEqual(r.returncode, 0)


class DeviceConfig(unittest.TestCase):
    def test_reads_config_file(self):
        env = (ROOT / "config" / "device.env").read_text()
        self.assertIn(f"UDID={ix.device_config('UDID', 'NO_SUCH_ENV_VAR')}", env)
        self.assertIn(f"IOS_MODEL={ix.device_config('IOS_MODEL')}", env)


class QueryParsing(unittest.TestCase):
    def test_vi_alias(self):
        a, _ = ix.build_match("lỗ hổng Accessibility")
        self.assertIn('"vulnerability" OR "cve"', a)
        a, _ = ix.build_match("màn hình khoá")
        self.assertIn('"lock screen"', a)

    def test_quotes_are_safe(self):
        q = 'weird "quote" AND OR NEAR( * -'
        a, o = ix.build_match(q)
        self.assertTrue(a)
        if ix.DB.exists():
            ix.search(q)  # không ném lỗi cú pháp FTS


if __name__ == "__main__":
    unittest.main(verbosity=2)
