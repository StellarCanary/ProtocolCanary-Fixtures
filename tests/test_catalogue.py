"""Tests for tools/catalogue/generate_html.py (F-005, issue #274)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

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

    def test_main_derives_default_link_prefix_from_registry_protocol(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            reg_29 = tmp / "reg29.json"
            reg_29.write_text(
                json.dumps(
                    {
                        "registryVersion": 1,
                        "protocol": 29,
                        "fixtures": [
                            {
                                "id": "p29-rpc-check",
                                "surface": "rpc",
                                "category": "ledger",
                                "description": "Check protocol 29",
                                "path": "rpc/p29-rpc-check.toml",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            out_29 = tmp / "out29.html"
            code = generate_html.main(["--registry", str(reg_29), "-o", str(out_29)])
            self.assertEqual(code, 0)
            self.assertIn("../protocol-29/rpc/p29-rpc-check.toml", out_29.read_text(encoding="utf-8"))

            # Explicit --link-prefix overrides derived default
            out_custom = tmp / "out_custom.html"
            code = generate_html.main(
                ["--registry", str(reg_29), "-o", str(out_custom), "--link-prefix", "/custom/"]
            )
            self.assertEqual(code, 0)
            self.assertIn("/custom/rpc/p29-rpc-check.toml", out_custom.read_text(encoding="utf-8"))

            # Missing or non-int protocol falls back to ../protocol-28/
            reg_bad = tmp / "reg_bad.json"
            reg_bad.write_text(
                json.dumps(
                    {
                        "registryVersion": 1,
                        "protocol": "not-an-int",
                        "fixtures": [
                            {
                                "id": "p28-rpc-fallback",
                                "surface": "rpc",
                                "category": "ledger",
                                "description": "Fallback check",
                                "path": "rpc/p28-rpc-fallback.toml",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            out_bad = tmp / "out_bad.html"
            code = generate_html.main(["--registry", str(reg_bad), "-o", str(out_bad)])
            self.assertEqual(code, 0)
            self.assertIn("../protocol-28/rpc/p28-rpc-fallback.toml", out_bad.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
