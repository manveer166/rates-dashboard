"""The sidebar router: every page is listed once, and nothing puts Streamlit back into its old mode."""

from pathlib import Path

from dashboard.nav import ALL_PAGES, BY_URL, HOME, can_see, ADMIN, HIDDEN

DASH = Path(__file__).resolve().parents[1] / "dashboard"


def test_no_pages_folder():
    # A folder called "pages" next to Home.py makes Streamlit ignore dashboard/nav.py:
    # no sections, and Beta Signup / Subscribe / admin pages listed for everyone.
    assert not (DASH / "pages").exists(), "move page files into dashboard/views/"


def test_every_view_is_listed_and_every_listing_exists():
    on_disk = {f"views/{p.name}" for p in (DASH / "views").glob("*.py")}
    listed = {p.file for p in ALL_PAGES}
    assert on_disk - listed == set(), "add these to dashboard/nav.py"
    assert listed - on_disk == set(), "these nav entries have no file"


def test_urls_unique_and_unchanged_by_prefix():
    assert len(BY_URL) == len(ALL_PAGES)
    assert BY_URL["Yield_Curve"].file == "views/01_Yield_Curve.py"
    assert HOME.file == "views/00_Home.py"


def test_visibility():
    by_title = {p.title: p for p in ALL_PAGES}
    for title in ("Beta Signup", "Subscribe"):
        assert by_title[title].show == HIDDEN
        assert not can_see(by_title[title], admin=True)
    for title in ("Admin", "Tracker", "Users", "Beta Admin"):
        assert by_title[title].show == ADMIN
        assert can_see(by_title[title], admin=True)
        assert not can_see(by_title[title], admin=False)
    assert can_see(by_title["Yield Curve"], admin=False)
