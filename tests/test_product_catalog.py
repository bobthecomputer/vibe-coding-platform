from __future__ import annotations

import unittest
from pathlib import Path

from grant_agent.product_catalog import ProductDescriptor, product_catalog_snapshot


REPO_ROOT = Path(__file__).resolve().parents[1]


class ProductCatalogTests(unittest.TestCase):
    def test_tool_with_user_surface_must_be_an_app(self) -> None:
        descriptor = ProductDescriptor(
            product_id="neyvia.pdf",
            name="PDF",
            kind="tool",
            audience="agent",
            summary="Invalid tool with a user surface.",
            operations=("pdf.open",),
            surfaces=("ui://pdf/viewer",),
            user_interactive=True,
        )

        with self.assertRaisesRegex(ValueError, "classified as an app"):
            descriptor.validate()

    def test_app_requires_independent_github_source(self) -> None:
        descriptor = ProductDescriptor(
            product_id="neyvia.pdf",
            name="PDF",
            kind="app",
            audience="shared",
            summary="Shared PDF app.",
            operations=("pdf.open",),
            surfaces=("ui://pdf/viewer",),
            source_url="https://example.test/pdf",
            user_interactive=True,
        )

        with self.assertRaisesRegex(ValueError, "GitHub source"):
            descriptor.validate()

    def test_snapshot_counts_real_native_managed_and_agent_products(self) -> None:
        snapshot = product_catalog_snapshot(REPO_ROOT)
        counts = snapshot["counts"]
        product_ids = {row["productId"] for row in snapshot["products"]}

        self.assertEqual(counts["nativeToolHandlers"], 22)
        self.assertEqual(counts["managedToolPackages"], 54)
        self.assertEqual(counts["managedToolPackagesCallable"], 18)
        self.assertEqual(counts["managedToolOperations"], 98)
        self.assertEqual(counts["manifestReadyManagedToolPackages"], 17)
        self.assertEqual(counts["manifestReadyManagedToolOperations"], 97)
        self.assertEqual(counts["executionReadyManagedToolPackages"], 0)
        self.assertEqual(counts["executionReadyManagedToolOperations"], 0)
        self.assertEqual(counts["declaredActionEndpoints"], 120)
        self.assertEqual(counts["agentReadyActionEndpoints"], 19)
        self.assertEqual(counts["tools"], 40)
        self.assertEqual(counts["agents"], 1)
        self.assertEqual(counts["products"], 41 + counts["apps"])
        self.assertIn("neyvia.agent", product_ids)
        self.assertTrue(
            all(
                "source_url" not in row
                and "agent_callable" not in row
                and "user_interactive" not in row
                for row in snapshot["products"]
            )
        )


if __name__ == "__main__":
    unittest.main()
