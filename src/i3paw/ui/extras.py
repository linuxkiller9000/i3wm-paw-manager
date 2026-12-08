"""The wallpaper, appearance and assets pages, registered in one call.

Everything about these three pages lives here rather than in ``shell.py`` so the
shared file gains one call and nothing else. The shell asks this module three
questions and does not need to know what is behind them:

* ``add_pages(window)`` builds the sessions and the pages and puts them in the
  sidebar;
* ``plan_extras(window, others)`` turns what is staged into edits, and refuses to
  mix them with another tool's edits in one review, for the same reason polybar
  and dunst are applied on their own: each has its own reload and its own check;
* ``owner_for(window, edits)`` says which session applies a set of edits.
"""

from __future__ import annotations

from ..tools.gtk import GtkSession
from ..tools.wallpaper import WallpaperSession
from .appearance_page import AppearancePage
from .assets_page import AssetsPage
from .wallpaper_page import WallpaperPage


def add_pages(window) -> None:
    """Build the three pages and register them on the window."""
    window.gtk_session = GtkSession(guard=window.guard)
    window.wallpaper_session = WallpaperSession(guard=window.guard)
    window.wallpaper_page = WallpaperPage(
        window.wallpaper_session, getattr(window.session, "discovery", None)
    )
    window._add_page("Wallpaper", window.wallpaper_page)
    window.appearance_page = AppearancePage(window.gtk_session)
    window._add_page("Appearance", window.appearance_page)
    window.assets_page = AssetsPage(
        window.gtk_session.gate, gtk=window.gtk_session, wallpaper=window.wallpaper_session
    )
    window._add_page("Assets", window.assets_page)
    window.extra_pages = [window.wallpaper_page, window.appearance_page]
    window.extra_sessions = {
        window.wallpaper_page: window.wallpaper_session,
        window.appearance_page: window.gtk_session,
    }


def plan_extras(window, others) -> list:
    """The edits the extra pages have staged, or nothing.

    One page at a time, and on their own: the wallpaper session runs a setter and
    checks an X property, the GTK session checks what a daemon publishes, and
    neither can be rolled back by a transaction that also wrote the i3 config.
    """
    pages = getattr(window, "extra_pages", [])
    staged = [page for page in pages if page.is_staged()]
    if not staged:
        return []
    if len(staged) > 1:
        names = " and ".join(
            window.sidebar.item(window.pages.index(page)).text() for page in staged
        )
        raise ValueError(
            f"{names} both have staged changes and each has its own check. Apply one of them "
            "first."
        )
    if others:
        raise ValueError(
            f"the {window.sidebar.item(window.pages.index(staged[0])).text().lower()} change is "
            "applied and checked on its own. Apply it first, then the rest."
        )
    return staged[0].plan()


def owner_for(window, edits):
    """The session whose file these edits are, or None."""
    for page, session in getattr(window, "extra_sessions", {}).items():
        if edits and all(str(edit.path) == str(session.path) for edit in edits):
            return session
    return None
