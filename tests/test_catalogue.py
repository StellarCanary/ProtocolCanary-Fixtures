"""Tests for tools/catalogue/generate_html.py (F-005, issue #274)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.catalogue import generate_html
from tools.registry import generate as registry_generate


class TestCatalogueGenerator(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_registry = {
            "registryVersion": 1,
            "protocol": 28,
            "fixtures": [
                {
                    "id": "p28-rpc-sample",
                    "path": "rpc/sample.toml",
                    "surface": "rpc",
                    "category": "ledger",
                    "description": "Sample RPC fixture for tests",
                },
                {
                    "id": "p28-xdr-sample",
                    "path": "xdr/sample.toml",
                    "surface": "xdr",
                    "category": "encode",
                    "description": "Sample XDR fixture for tests",
                },
                {
                    "id": "p28-soroban-sample",
                    "path": "soroban/sample.toml",
                    "surface": "soroban",
                    "category": "smoke",
                    "description": "Sample Soroban fixture for tests",
                },
            ],
            "packDigest": "sha256:0000000000000000000000000000000000000000000000000000000000000000",
        }

    def test_generate_catalogue_html_structure(self) -> None:
        html = generate_html.generate_catalogue_html(self.sample_registry)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("Protocol Canary Fixture Catalogue", html)
        self.assertIn("RPC Surface", html)
        self.assertIn("XDR Surface", html)
        self.assertIn("SOROBAN Surface", html)

        # Check fixture IDs and details
        self.assertIn("p28-rpc-sample", html)
        self.assertIn("ledger", html)
        self.assertIn("Sample RPC fixture for tests", html)
        self.assertIn('<a href="../protocol-28/rpc/sample.toml">rpc/sample.toml</a>', html)

        self.assertIn("p28-xdr-sample", html)
        self.assertIn("p28-soroban-sample", html)

    def test_generate_catalogue_markdown_structure(self) -> None:
        md = generate_html.generate_catalogue_markdown(self.sample_registry)
        self.assertIn("# Protocol Canary Fixture Catalogue (Protocol 28)", md)
        self.assertIn("## RPC Surface", md)
        self.assertIn("## XDR Surface", md)
        self.assertIn("## SOROBAN Surface", md)
        self.assertIn("| `p28-rpc-sample` | ledger | Sample RPC fixture for tests | [rpc/sample.toml]", md)

    def test_empty_registry_handling(self) -> None:
        """Negative test: empty registries generate appropriate placeholder text without crash."""
        empty_reg = {
            "registryVersion": 1,
            "protocol": 29,
            "fixtures": [],
            "packDigest": "sha256:0000000000000000000000000000000000000000000000000000000000000000",
        }
        html = generate_html.generate_catalogue_html(empty_reg)
        self.assertIn("No fixtures registered in this catalogue", html)
        self.assertIn("No rpc fixtures found", html)
        self.assertIn("No xdr fixtures found", html)
        self.assertIn("No soroban fixtures found", html)

        md = generate_html.generate_catalogue_markdown(empty_reg)
        self.assertIn("No fixtures registered in this catalogue", md)

    def test_missing_description_and_fields_handling(self) -> None:
        """Negative test: missing description or other fields generate placeholders without crash."""
        partial_reg = {
            "registryVersion": 1,
            "protocol": 28,
            "fixtures": [
                {
                    "id": "p28-rpc-no-desc",
                    "surface": "rpc",
                    "category": "misc",
                    # description missing
                },
                {
                    "id": "p28-xdr-empty-desc",
                    "surface": "xdr",
                    "description": "",
                    # category missing
                },
                {
                    "id": None,
                    "surface": "soroban",
                    "description": None,
                    "category": None,
                    "path": None,
                },
            ],
        }
        html = generate_html.generate_catalogue_html(partial_reg)
        self.assertIn("No description provided", html)
        self.assertIn("uncategorized", html)
        self.assertIn("unnamed-fixture", html)
        self.assertIn("No file link", html)

    def test_other_surfaces_generation(self) -> None:
        """Fixtures on non-standard surfaces are grouped under Other Surfaces."""
        custom_reg = {
            "registryVersion": 1,
            "protocol": 28,
            "fixtures": [
                {
                    "id": "p28-custom-with-path",
                    "surface": "custom",
                    "category": "ext",
                    "description": "Custom surface fixture with path",
                    "path": "custom/test.toml",
                },
                {
                    "id": "p28-custom-no-path",
                    "surface": "custom",
                    "category": "ext",
                    "description": "Custom surface fixture without path",
                },
            ],
        }
        html = generate_html.generate_catalogue_html(custom_reg)
        self.assertIn("Other Surfaces", html)
        self.assertIn("p28-custom-with-path", html)
        self.assertIn("custom/test.toml", html)
        self.assertIn("p28-custom-no-path", html)
        self.assertIn("No file link", html)

    def test_load_registry_fallback_and_options(self) -> None:
        # Nonexistent path returns fallback empty registry
        nonexistent = Path("/nonexistent/registry.json")
        reg = generate_html.load_registry(nonexistent)
        self.assertEqual(reg.get("registryVersion"), 1)

    def test_main_cli_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "output.html"
            code = generate_html.main(["--output", str(out_path)])
            self.assertEqual(code, 0)
            self.assertTrue(out_path.exists())
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("<!DOCTYPE html>", content)
            self.assertIn("Protocol Canary Fixture Catalogue", content)

            # Test with explicit --registry argument
            sample_reg = Path(tmpdir) / "sample_reg.json"
            sample_reg.write_text(json.dumps(self.sample_registry), encoding="utf-8")
            out_path2 = Path(tmpdir) / "output2.html"
            code2 = generate_html.main(["--registry", str(sample_reg), "-o", str(out_path2)])
            self.assertEqual(code2, 0)
            self.assertTrue(out_path2.exists())

    def test_registered_protocol_packs_generate_consistent_catalogues(self) -> None:
        """All populated protocol packs have monotonic protocol numbers and non-empty metadata."""
        repo_root = Path(__file__).resolve().parents[1]
        packs = sorted(
            p for p in repo_root.glob("protocol-*")
            if p.is_dir() and any(p.rglob("*.toml"))
        )
        self.assertGreater(len(packs), 0)

        protocols: list[int] = []
        for pack in packs:
            registry = registry_generate.build_registry(
                registry_generate.scan_pack(pack),
                pack_name=pack.name,
            )
            protocol = registry["protocol"]
            protocols.append(protocol)
            self.assertGreater(len(registry["fixtures"]), 0, f"{pack.name} has no fixtures")

            for entry in registry["fixtures"]:
                self.assertTrue(entry["id"].strip(), f"empty id in {pack.name}")
                self.assertTrue(entry["surface"].strip(), f"empty surface in {entry['id']}")
                self.assertTrue(entry["category"].strip(), f"empty category in {entry['id']}")
                self.assertTrue(entry["description"].strip(), f"empty description in {entry['id']}")
                self.assertTrue(entry["path"].strip(), f"empty path in {entry['id']}")

            html = generate_html.generate_catalogue_html(registry)
            md = generate_html.generate_catalogue_markdown(registry)
            self.assertIn(f"Protocol {protocol}", html)
            self.assertIn(f"# Protocol Canary Fixture Catalogue (Protocol {protocol})", md)

        self.assertEqual(protocols, sorted(set(protocols)))
        self.assertEqual(protocols, list(range(protocols[0], protocols[0] + len(protocols))))

    def test_main_enforces_target_safety_and_writes_atomic_utf8_lf(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            reg_path = tmp / "registry.json"
            reg_bytes = json.dumps(self.sample_registry).encode("utf-8")
            reg_path.write_bytes(reg_bytes)

            # Refuses to overwrite the input registry file
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = generate_html.main(["--registry", str(reg_path), "--output", str(reg_path)])
            self.assertEqual(code, 1)
            self.assertIn("same file", stderr.getvalue())
            self.assertEqual(reg_path.read_bytes(), reg_bytes)

            # Refuses to write to an existing directory
            dir_out = tmp / "existing_dir"
            dir_out.mkdir()
            stderr_dir = io.StringIO()
            with contextlib.redirect_stderr(stderr_dir):
                code_dir = generate_html.main(["--registry", str(reg_path), "--output", str(dir_out)])
            self.assertEqual(code_dir, 1)
            self.assertIn("directory", stderr_dir.getvalue())

            # Normal write emits UTF-8 LF bytes via write_bytes_atomic
            out_path = tmp / "catalogue.html"
            with mock.patch.object(
                generate_html, "write_bytes_atomic", wraps=generate_html.write_bytes_atomic
            ) as spy:
                code_ok = generate_html.main(["--registry", str(reg_path), "--output", str(out_path)])
            self.assertEqual(code_ok, 0)
            spy.assert_called_once()
            raw = out_path.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            self.assertIn(b"<!DOCTYPE html>", raw)


if __name__ == "__main__":
    unittest.main()
