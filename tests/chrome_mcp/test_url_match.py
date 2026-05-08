"""Tests for URL matching used by chrome_mcp tab reuse.

Strategy C, codified:
  - scheme + hostname + port + normalized path must agree
  - hostname comparison is case-insensitive
  - trailing slashes on path are ignored
  - fragment is always ignored
  - query is "soft": if the model passed one, it must match exactly;
    if the model passed none, any query on the existing tab is OK

Why this matters: SPAs (Higgsfield, Linear, Notion, ChatGPT) push
state onto the URL after load. The naive `==` comparison would treat
a tab the SPA mutated to `?model=X` as a different page from the URL
the model originally passed without a query.
"""
from __future__ import annotations

from cdo.chrome_mcp.url_match import tabs_match


class TestSpaDrift:
    """The original Higgsfield bug: model passes URL with no query,
    SPA pushes `?model=...` onto the tab — must still match."""

    def test_passed_no_query_matches_tab_with_query(self):
        assert tabs_match(
            "https://higgsfield.ai/ai/image",
            "https://higgsfield.ai/ai/image?model=nano-banana-pro",
        ) is True

    def test_passed_no_query_matches_tab_with_multiple_params(self):
        assert tabs_match(
            "https://example.com/dashboard",
            "https://example.com/dashboard?tab=home&user=42",
        ) is True


class TestQuerySensitivity:
    """When the model explicitly passes a query, the query is binding."""

    def test_different_queries_do_not_match(self):
        assert tabs_match(
            "https://example.com/search?q=A",
            "https://example.com/search?q=B",
        ) is False

    def test_same_queries_match(self):
        assert tabs_match(
            "https://example.com/search?q=A",
            "https://example.com/search?q=A",
        ) is True

    def test_passed_with_query_does_not_match_tab_without_query(self):
        # The model asked for a specific state; a tab without that
        # query is not the right tab.
        assert tabs_match(
            "https://example.com/search?q=A",
            "https://example.com/search",
        ) is False


class TestPathNormalization:
    def test_trailing_slash_difference_matches(self):
        assert tabs_match(
            "https://example.com/foo",
            "https://example.com/foo/",
        ) is True

    def test_root_slash_matches_empty_path(self):
        assert tabs_match(
            "https://example.com/",
            "https://example.com",
        ) is True

    def test_different_paths_do_not_match(self):
        assert tabs_match(
            "https://example.com/foo",
            "https://example.com/bar",
        ) is False


class TestHostCaseInsensitive:
    def test_uppercase_host_matches_lowercase(self):
        assert tabs_match(
            "https://Example.COM/page",
            "https://example.com/page",
        ) is True


class TestFragmentIgnored:
    def test_different_fragments_match(self):
        assert tabs_match(
            "https://example.com/docs#intro",
            "https://example.com/docs#chapter-2",
        ) is True

    def test_fragment_only_on_passed_matches(self):
        assert tabs_match(
            "https://example.com/docs#intro",
            "https://example.com/docs",
        ) is True


class TestSchemeAndHost:
    def test_different_schemes_do_not_match(self):
        # http vs https are different security contexts.
        assert tabs_match(
            "http://example.com/page",
            "https://example.com/page",
        ) is False

    def test_different_hostnames_do_not_match(self):
        assert tabs_match(
            "https://a.com/page",
            "https://b.com/page",
        ) is False

    def test_different_explicit_ports_do_not_match(self):
        # Localhost dev workflows often run multiple services on
        # different ports; treating them as the same tab would be wrong.
        assert tabs_match(
            "http://localhost:3000/app",
            "http://localhost:8080/app",
        ) is False
