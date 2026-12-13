import unittest

import tracker


class TrackerTests(unittest.TestCase):
    def test_sitemap(self):
        xml = ("<urlset><url><loc>https://a.test/news/x</loc>"
               "<lastmod>2026-01-02T03:04:05Z</lastmod></url>"
               "<url><loc>https://a.test/news/y</loc></url></urlset>")
        self.assertEqual(tracker.parse_sitemap(xml), [
            ("https://a.test/news/x", "2026-01-02"), ("https://a.test/news/y", None)])

    def test_only_english_announcements(self):
        self.assertTrue(tracker.is_announcement("https://claude.com/programs/campus"))
        self.assertFalse(tracker.is_announcement("https://claude.com/de/programs/campus"))
        self.assertFalse(tracker.is_announcement("https://claude.com/marketplace/plugins/x"))

    def test_post_filter(self):
        self.assertTrue(tracker.relevant_post("Claude credits for students"))
        self.assertFalse(tracker.relevant_post("Free credits for some other tool"))
        self.assertFalse(tracker.relevant_post("Free Claude via shared accounts"))

    def test_page_meta_keeps_apostrophes(self):
        page = '<title>T &amp; U</title><meta name="description" content="Anthropic\'s program">'
        self.assertEqual(tracker.page_meta(page), ("T & U", "Anthropic's program"))

    def test_change_detection(self):
        state = {}
        first = tracker.Item("s", "a", "https://a.test", digest="1")
        tracker.mark_changes([first], state)
        self.assertEqual(first.status, "")
        changed = tracker.Item("s", "a", "https://a.test", digest="2")
        added = tracker.Item("s", "b", "https://b.test")
        tracker.mark_changes([changed, added], state)
        self.assertEqual((changed.status, added.status), ("updated", "new"))

    def test_report_escapes_remote_text(self):
        items = [tracker.Item("s", "<script>x</script>", "https://a.test"),
                 tracker.Item("s", "bad link", "javascript:alert(1)")]
        report = tracker.render_report(items, [], "now")
        self.assertNotIn("<script>", report)
        self.assertNotIn("javascript:", report)


if __name__ == "__main__":
    unittest.main()
