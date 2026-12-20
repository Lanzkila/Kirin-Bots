from __future__ import annotations

import unittest

from core.publisher_policy import (
    classify_adult_url,
    classify_l4d2_url,
    extract_page_info,
    extract_urls,
    safe_http_url,
)


class PublisherUrlPolicyTests(unittest.TestCase):
    def test_http_url_normalization_and_unsafe_rejection(self):
        self.assertEqual(safe_http_url(" HTTPS://Example.COM/a?x=1#fragment "), "https://example.com/a?x=1#fragment")
        for value in (
            "javascript:alert(1)",
            "file:///etc/passwd",
            "https://user:pass@example.com/",
            "http://127.0.0.1/private",
            "https://[::1]/",
            "http://localhost/",
            "https://internal.test/",
        ):
            with self.subTest(value=value):
                self.assertIsNone(safe_http_url(value))

    def test_adult_and_l4d2_host_classification(self):
        self.assertEqual(classify_adult_url("https://www.hentainexus.com/reader/123"), "manga")
        self.assertEqual(classify_adult_url("https://sub.cosplaytele.com/gallery/1"), "cosplay")
        self.assertEqual(classify_adult_url("https://hentaimama.io/watch/1"), "anime")
        self.assertIsNone(classify_adult_url("https://example.com/watch/1"))
        self.assertEqual(
            classify_l4d2_url("https://steamcommunity.com/sharedfiles/filedetails/?id=12345"),
            "steam",
        )
        self.assertEqual(classify_l4d2_url("https://www.gamemaps.com/details/123"), "gamemaps")
        self.assertIsNone(classify_l4d2_url("https://steamcommunity.com/profiles/123"))
        self.assertIsNone(classify_l4d2_url("https://steamcommunity.com/sharedfiles/filedetails/"))

    def test_extract_urls_deduplicates_and_strips_punctuation(self):
        rows = extract_urls("See https://example.com/a). and https://example.com/a). https://example.org/b!")
        self.assertEqual(rows, ["https://example.com/a", "https://example.org/b"])
        self.assertEqual(extract_urls("https://example.com/one https://example.org/two", limit=1), ["https://example.com/one"])

    def test_extract_page_info_reads_open_graph_and_title_fallback(self):
        html = """
        <html><head><title>Fallback &amp; Title</title>
        <meta property="og:description" content="A &amp; B description">
        <meta property="og:image" content="/cover.jpg">
        </head></html>
        """
        result = extract_page_info(html, "https://hentainexus.com/reader/1")
        self.assertEqual(result["title"], "Fallback & Title")
        self.assertEqual(result["description"], "A & B description")
        self.assertEqual(result["image"], "https://hentainexus.com/cover.jpg")

    def test_extract_page_info_rejects_non_http_image(self):
        result = extract_page_info(
            '<meta property="og:title" content="Title"><meta property="og:image" content="javascript:alert(1)">',
            "https://example.com/page",
        )
        self.assertEqual(result["image"], "")


if __name__ == "__main__":
    unittest.main()
