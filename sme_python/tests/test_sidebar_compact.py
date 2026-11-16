"""Barre latérale repliée : icônes distinctes, menu flottant nommé, groupe actif signalé."""
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFrame, QStackedWidget, QToolButton, QTreeWidget,
                               QVBoxLayout, QWidget)

from sme_gend.ui import navigation_pages as pages
from sme_gend.ui.shell_window import ShellWindow
from sme_gend.ui.sidebar_icons import glyph_keys, sidebar_icon
from sme_gend.ui.sidebar_navigation import (PAGE_ICON_KEYS, ROLE_ICON_KEY, build_sidebar_nav,
                                            default_nav_groups, page_nav_icons)


class _Host(QWidget):
    """Barre latérale minimale animée par les méthodes réelles de ShellWindow."""
    _set_sidebar_compact = ShellWindow._set_sidebar_compact
    _set_nav_compact_labels = ShellWindow._set_nav_compact_labels
    _walk_nav_items = ShellWindow._walk_nav_items
    _walk_item = ShellWindow._walk_item
    _refresh_nav_group_badges = ShellWindow._refresh_nav_group_badges
    _active_nav_group = ShellWindow._active_nav_group
    _keep_groups_closed_when_compact = ShellWindow._keep_groups_closed_when_compact
    _compact_group_menu = ShellWindow._compact_group_menu
    _center_compact_buttons = ShellWindow._center_compact_buttons
    _on_nav_item_clicked = ShellWindow._on_nav_item_clicked

    def __init__(self):
        super().__init__()
        app = QApplication.instance()
        self._sidebar_compact = False
        self.opened = []
        self._stack = QStackedWidget()
        for _ in range(pages.PAGE_COUNT):
            self._stack.addWidget(QWidget())
        self._page_to_item = {}
        self._nav = QTreeWidget()
        build_sidebar_nav(self._nav, style=app.style(), nav_labels=["Page"] * pages.PAGE_COUNT,
                          page_icons=page_nav_icons(app.style()), page_to_item=self._page_to_item)
        self._nav.itemExpanded.connect(self._keep_groups_closed_when_compact)
        self._header_stack = QStackedWidget()
        self._header_stack.addWidget(QWidget())
        self._header_stack.addWidget(QWidget())
        self._sidebar_frame = QFrame(self)
        self._side_lay = QVBoxLayout(self._sidebar_frame)
        self._side_lay.addWidget(self._nav)
        self._period_panel = QFrame()
        self._btn_close_month_compact = QToolButton()
        self._side_lay.addWidget(self._btn_close_month_compact)
        self._btn_search_sidebar = QToolButton()
        self._btn_logout_sidebar = QToolButton()
        self._footer_actions = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._footer_actions.addWidget(self._btn_logout_sidebar)
        self._footer_actions.addWidget(self._btn_search_sidebar)
        self._side_lay.addLayout(self._footer_actions)

    def _go_page(self, index):
        self.opened.append(index)
        self._stack.setCurrentIndex(index)
        self._nav.setCurrentItem(self._page_to_item[index])


def _same(a, b):
    return a.pixmap(26, 26).toImage() == b.pixmap(26, 26).toImage()


def _host():
    QApplication.instance() or QApplication([])
    return _Host()


def test_every_page_and_group_has_its_own_drawn_icon():
    assert len(PAGE_ICON_KEYS) == pages.PAGE_COUNT
    assert len(set(PAGE_ICON_KEYS)) == pages.PAGE_COUNT          # pas deux pages avec la même icône
    group_keys = [g.icon for g in default_nav_groups()]
    assert len(set(group_keys)) == len(group_keys)
    assert set(PAGE_ICON_KEYS) | set(group_keys) <= glyph_keys()
    QApplication.instance() or QApplication([])
    assert all(not icon.isNull() for icon in page_nav_icons())


def test_compact_group_click_lists_pages_by_name_and_opens_them():
    host = _host()
    host._set_sidebar_compact(True)
    folder = host._page_to_item[pages.PAGE_MALADE_PUNIS].parent()
    menu = host._compact_group_menu(folder)
    labels = [a.text() for a in menu.actions() if a.text()]
    assert labels[0] == "Suivi administratif et activités"
    assert "Malades & punis" in labels and "Missions" in labels
    next(a for a in menu.actions() if a.text() == "Missions").trigger()
    assert host.opened == [pages.PAGE_MISSIONS]
    host.close()


def test_compact_keeps_groups_closed_and_marks_the_active_group():
    host = _host()
    host._go_page(pages.PAGE_MALADE_PUNIS)
    host._set_sidebar_compact(True)
    folder = host._page_to_item[pages.PAGE_MALADE_PUNIS].parent()
    folder.setExpanded(True)
    assert not folder.isExpanded()                                # jamais d'icônes sans nom
    assert host._active_nav_group() is folder
    other = host._page_to_item[pages.PAGE_EDITION_SME].parent()
    assert _same(folder.icon(0), sidebar_icon("clipboard", active=True))
    assert _same(other.icon(0), sidebar_icon("layers"))
    host._set_sidebar_compact(False)
    assert folder.isExpanded()                                    # la page ouverte est retrouvée
    assert _same(folder.icon(0), sidebar_icon("clipboard"))
    assert folder.data(0, ROLE_ICON_KEY) == "clipboard"
    host.close()
