"""Regression coverage for BOM-prefixed fixture source links."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.validate.check_source_links import extract_links_from_file


class SourceLinksBomTests(unittest.TestCase):
    def test_bom_preserves_header_and_source_reference_links(self) -> None:
        content = '# https://example.com/header\nsource_reference = "https://example.com/source"\n'
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.toml"
            for encoding in ("utf-8", "utf-8-sig"):
                with self.subTest(encoding=encoding):
                    path.write_bytes(content.encode(encoding))
                    self.assertEqual(extract_links_from_file(path), [
                        "https://example.com/header", "https://example.com/source"
                    ])
