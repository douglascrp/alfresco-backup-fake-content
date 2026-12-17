import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import alfresco_backup as ab  # noqa: E402


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cs = self.tmp / "contentstore"
        files = {
            "2024/1/1/a/b/pdf.bin": b"%PDF-big" + b"x" * 5000,
            "2024/1/1/a/b/docx.bin": b"PK" + b"y" * 5000,
            "2024/1/1/a/b/txt.bin": b"hello",
            "2024/1/1/a/b/orphan.bin": b"zzz",
            "2024/1/1/a/b/vid.bin": b"v" * 9000,
        }
        for rel, data in files.items():
            p = self.cs / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        self.mime = ab.build_mime_map([
            ("store://2024/1/1/a/b/pdf.bin", "application/pdf"),
            ("store://2024/1/1/a/b/docx.bin",
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("store://2024/1/1/a/b/txt.bin", "text/plain"),
            ("store://2024/1/1/a/b/vid.bin", "video/x-unknown"),
        ])
        self.cfg = ab.load_config(ROOT / "config.example.yaml")
        self.cfg["paths"]["contentstore"] = str(self.cs)
        ab.validate_rules(self.cfg)

    def run_copy(self, **kw):
        out = self.tmp / "out"
        out.mkdir(exist_ok=True)
        ab.copy_content(self.cfg, out, self.mime, **kw)
        return out / "contentstore"

    def test_rules_specificity(self):
        rs = ab.RuleSet(self.cfg["rules"])
        self.assertEqual(rs.lookup("image/jpeg").name, "min.jpg")
        self.assertEqual(rs.lookup("image/webp").name, "min.png")
        self.assertEqual(rs.lookup("Video/MP4; x=y").name, "min.mp4")
        self.assertIsNone(rs.lookup("text/plain"))

    def test_copy(self):
        out = self.run_copy()
        self.assertEqual((out / "2024/1/1/a/b/pdf.bin").read_bytes(), (ROOT / "dummies/min.pdf").read_bytes())
        self.assertTrue(zipfile.is_zipfile(out / "2024/1/1/a/b/docx.bin"))
        self.assertEqual((out / "2024/1/1/a/b/txt.bin").read_bytes(), b"hello")
        self.assertEqual((out / "2024/1/1/a/b/orphan.bin").read_bytes(), b"zzz")  # orphan copied
        self.assertEqual((out / "2024/1/1/a/b/vid.bin").read_bytes(), (ROOT / "dummies/min.mp4").read_bytes())

    def test_protected_never_replaced(self):
        # even an aggressive catch-all rule must not touch text/XML/JS/JSON
        self.cfg["rules"].append({"match": "*/*", "dummy": ROOT / "dummies/min.pdf"})
        pairs = {"t": "text/plain", "x": "text/xml", "ax": "application/xml", "j": "application/javascript",
                 "tj": "text/javascript", "s": "image/svg+xml", "ax2": "application/atom+xml",
                 "js": "application/json"}
        for k, m in pairs.items():
            rel = f"2024/2/2/c/d/{k}.bin"
            p = self.cs / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(f"<cfg {k}/>".encode())
            self.mime[rel] = m
        out = self.run_copy()
        for k in pairs:
            self.assertEqual((out / f"2024/2/2/c/d/{k}.bin").read_bytes(), f"<cfg {k}/>".encode())

    def test_orphans_skip(self):
        self.cfg["orphans"] = "skip"
        out = self.run_copy()
        self.assertFalse((out / "2024/1/1/a/b/orphan.bin").exists())

    def test_dry_run_writes_nothing(self):
        out = self.tmp / "out"
        ab.copy_content(self.cfg, out, self.mime, dry_run=True)
        self.assertFalse(out.exists())

    def test_link(self):
        out = self.run_copy(link=True)
        self.assertEqual((out / "2024/1/1/a/b/pdf.bin").read_bytes(), (ROOT / "dummies/min.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()
