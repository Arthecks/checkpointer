"""Brand assets and Windows packaging inputs. Offline, no build is run."""
import ast
from pathlib import Path
import re
import struct
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PNG = b"\x89PNG\r\n\x1a\n"


class Brand(unittest.TestCase):
    def test_svg_is_valid_and_self_contained(self):
        text = (ROOT / "brand/checkpointer-logo.svg").read_text(encoding="utf-8")
        root = ET.fromstring(text)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertNotIn("href", text)  # no external references
        self.assertEqual(len(re.findall(r"<mask ", text)), 1)

    def test_ico_has_all_windows_sizes_as_png(self):
        data = (ROOT / "brand/checkpointer.ico").read_bytes()
        _, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual(kind, 1)
        sizes = []
        for i in range(count):
            w, h, _, _, _, bits, size, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
            self.assertEqual(data[offset:offset + 8], PNG)
            self.assertLessEqual(offset + size, len(data))
            self.assertEqual(bits, 32)
            sizes.append(w or 256)
        self.assertEqual(sizes, [16, 24, 32, 48, 64, 128, 256])

    def test_window_icon_assets(self):
        assets = ROOT / "src/checkpointer_guard/desktop/assets"
        for size in (16, 32, 48, 256):
            data = (assets / f"app-icon-{size}.png").read_bytes()
            self.assertEqual(data[:8], PNG)
            self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))


class Packaging(unittest.TestCase):
    def build_constant(self, name):
        tree = ast.parse((ROOT / "packaging/windows/build.py").read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and node.targets[0].id == name:
                return ast.literal_eval(node.value)
        self.fail(name)

    def test_files_run_by_path_ship_as_source(self):
        source = self.build_constant("RUN_AS_SOURCE")
        found = set()
        for path in (ROOT / "src/checkpointer_guard").rglob("*.py"):
            for name in re.findall(r'with_name\("([\w.]+\.py)"\)', path.read_text(encoding="utf-8")):
                found.add(path.with_name(name).relative_to(ROOT / "src").as_posix())
        self.assertTrue(found)
        self.assertLessEqual(found, source)
        for rel in source:
            self.assertTrue((ROOT / "src" / rel).is_file(), rel)

    def test_launcher_stays_per_user(self):
        manifest = (ROOT / "packaging/windows/app.manifest").read_text(encoding="utf-8")
        self.assertIn('level="asInvoker"', manifest)
        launcher = (ROOT / "packaging/windows/Launcher.cs").read_text(encoding="utf-8")
        self.assertNotIn("LocalMachine", launcher)
        self.assertIn("Unsafe path in runtime payload", launcher)
        self.assertIn("-I -B", launcher)

    def test_runtime_is_isolated(self):
        build = (ROOT / "packaging/windows/build.py").read_text(encoding="utf-8")
        self.assertRegex(build, r'_pth"\)\.write_text\(f"\{PY\}\.zip\\n\.\\nlib\\n"')
