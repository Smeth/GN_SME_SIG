"""Structure et construction de la barre latérale (navigation arborescente)."""



from __future__ import annotations



from dataclasses import dataclass



from PySide6.QtCore import Qt, QSize

from PySide6.QtGui import QColor, QFont, QIcon

from PySide6.QtWidgets import QStyle, QTreeWidget, QTreeWidgetItem

from sme_gend.ui.sidebar_icons import sidebar_icon



from sme_gend.ui.navigation_pages import (
    PAGE_COUNT,
    PAGE_CAREER_ALERTS,
    PAGE_ARCHIVES_CLOSURE,

    PAGE_BACKUP_RESTORE,


    PAGE_DASHBOARD,

    PAGE_DETACHES,

    PAGE_DETACHES_CONFIG,

    PAGE_DOC_GEN_LOG,

    PAGE_SENSITIVE_AUDIT,
    PAGE_ACTIVITY_AUDIT,

    PAGE_SME_DPF,

    PAGE_EDITION_SME,

    PAGE_FONCTIONS,

    PAGE_GAIN_PERTE,
    PAGE_DELETED_PERSONNEL,

    PAGE_GRADES,

    PAGE_LAYOUT_EDITOR,

    PAGE_LIMITE_AGE,

    PAGE_LISTE_GENERALE,

    PAGE_LISTE_PRESENTS,

    PAGE_MALADE_PUNIS,

    PAGE_STAGES,

    PAGE_MISSIONS,

    PAGE_DESERTION,

    PAGE_MISE_ROUTE,

    PAGE_CONGES,
    PAGE_DISTINCTIONS,
    PAGE_AVANCEMENT,

    PAGE_NUMERIQUE,

    PAGE_PADMIN,

    PAGE_SETTINGS,

    PAGE_SOIT_TRANSMIS,

    PAGE_STRUCTURES,

    PAGE_STRUCTURES_EFFECTIFS,

    PAGE_USERS_AUTH,

)



ROLE_STACK = Qt.ItemDataRole.UserRole

ROLE_LABEL = Qt.ItemDataRole.UserRole + 1

ROLE_KIND = Qt.ItemDataRole.UserRole + 2  # "leaf" | "folder"

ROLE_SUBMODULE = Qt.ItemDataRole.UserRole + 3  # section Avancement (0…5), sinon -1

ROLE_ICON_KEY = Qt.ItemDataRole.UserRole + 4  # clé sidebar_icons (pastille du groupe actif, menu flottant)



_KIND_LEAF = "leaf"

_KIND_FOLDER = "folder"





@dataclass(frozen=True, slots=True)

class NavLeaf:

    page_index: int

    label: str | None = None  # None = libellé register_page

    sub_index: int | None = None  # sous-écran (ex. sections Avancement)





@dataclass(frozen=True, slots=True)

class NavGroup:

    title: str

    icon: str  # clé de sidebar_icons

    items: tuple[NavLeaf, ...]

    expanded: bool = True





# Une icône distincte par page (index = navigation_pages), dessinée par sidebar_icons.
PAGE_ICON_KEYS: tuple[str, ...] = (
    "home",          # 0  DASHBOARD
    "list",          # 1  LISTE_GENERALE
    "building",      # 2  STRUCTURES_EFFECTIFS
    "layout",        # 3  LAYOUT_EDITOR
    "checklist",     # 4  LISTE_PRESENTS
    "plane",         # 5  DETACHES
    "sitemap",       # 6  STRUCTURES (codes)
    "stripes",       # 7  GRADES
    "briefcase",     # 8  FONCTIONS
    "sheet",         # 9  DETACHES_CONFIG
    "bars",          # 10 NUMERIQUE
    "archive",       # 11 ARCHIVES_CLOSURE
    "sliders",       # 12 SETTINGS
    "database",      # 13 BACKUP_RESTORE
    "updown",        # 14 GAIN_PERTE
    "medical",       # 15 MALADE_PUNIS
    "hourglass",     # 16 LIMITE_AGE
    "stamp",         # 17 SOIT_TRANSMIS
    "upload",        # 18 CSV_IMPORT
    "doc_clock",     # 19 DOC_GEN_LOG
    "edit",          # 20 EDITION_SME
    "tag",           # 21 PADMIN
    "users",         # 22 USERS_AUTH
    "calendar",      # 23 PILOTAGE_MOIS
    "shield",        # 24 SENSITIVE_AUDIT
    "doc",           # 25 SME_DPF
    "cap",           # 26 STAGES
    "pin",           # 27 MISSIONS
    "user_x",        # 28 DESERTION
    "sun",           # 29 CONGES
    "medal",         # 30 DISTINCTIONS
    "trend",         # 31 AVANCEMENT
    "trash",         # 32 DELETED_PERSONNEL
    "bell",          # 33 CAREER_ALERTS
    "pulse",         # 34 ACTIVITY_AUDIT
    "signpost",      # 35 MISE_ROUTE
)


def page_nav_icons(style: QStyle | None = None) -> list[QIcon]:
    """Une icône par index de page (aligné sur navigation_pages / register_page)."""
    del style  # icônes de l'application, plus les icônes système
    if len(PAGE_ICON_KEYS) != PAGE_COUNT:
        raise RuntimeError(
            f"page_nav_icons: {len(PAGE_ICON_KEYS)} icônes pour PAGE_COUNT={PAGE_COUNT}"
        )
    return [sidebar_icon(key) for key in PAGE_ICON_KEYS]


def default_nav_groups() -> tuple[NavGroup, ...]:
    """Navigation par activité métier (proposition C)."""
    return (
        NavGroup(
            "Consulter le personnel",
            "user_search",
            (
                NavLeaf(PAGE_CAREER_ALERTS),
                NavLeaf(PAGE_LISTE_GENERALE, "Liste générale"),
                NavLeaf(PAGE_STRUCTURES_EFFECTIFS, "Effectifs par structure"),
            ),
            expanded=True,
        ),
        NavGroup(
            "Production SME",
            "layers",
            (
                NavLeaf(PAGE_EDITION_SME, "Édition SME"),
                NavLeaf(PAGE_SME_DPF, "SME DPF"),
                NavLeaf(PAGE_LISTE_PRESENTS, "Liste des présents"),
                NavLeaf(PAGE_NUMERIQUE, "Situation numérique"),
                NavLeaf(PAGE_DETACHES, "Détachés"),
            ),
            expanded=True,
        ),
        NavGroup(
            "Suivi administratif et activités",
            "clipboard",
            (
                NavLeaf(PAGE_GAIN_PERTE, "Gains & pertes"),
                NavLeaf(PAGE_DELETED_PERSONNEL, "Fiches retirées de la liste"),
                NavLeaf(PAGE_MALADE_PUNIS, "Malades & punis"),
                NavLeaf(PAGE_MISSIONS, "Missions"),
                NavLeaf(PAGE_DESERTION, "Désertions"),
                NavLeaf(PAGE_MISE_ROUTE, "Instance de mise en route"),
                NavLeaf(PAGE_CONGES, "Congés"),
                NavLeaf(PAGE_STAGES, "Stages"),
            ),
        ),
        NavGroup(
            "Piloter le mois SME",
            "calendar_check",
            (
                NavLeaf(PAGE_ARCHIVES_CLOSURE, "Gestion des mois et archives"),
            ),
        ),
        NavGroup(
            "Avancement",
            "star",
            (NavLeaf(PAGE_AVANCEMENT, "Avancement au grade"),),
            expanded=True,
        ),
        NavGroup(
            "Attestations",
            "certificate",
            (
                NavLeaf(PAGE_LIMITE_AGE),
                NavLeaf(PAGE_SOIT_TRANSMIS),
            ),
        ),
        NavGroup(
            "Administration et outils",
            "gear",
            (
                NavLeaf(PAGE_LAYOUT_EDITOR, "Mise en page (présents)"),
                NavLeaf(PAGE_DETACHES_CONFIG, "Config. Excel détachés"),
                NavLeaf(PAGE_STRUCTURES, "Structures & subdivisions"),
                NavLeaf(PAGE_GRADES, "Grades"),
                NavLeaf(PAGE_FONCTIONS, "Fonctions"),
                NavLeaf(PAGE_PADMIN, "Positions administratives"),
                NavLeaf(PAGE_DISTINCTIONS, "Médailles & décorations"),
                NavLeaf(PAGE_USERS_AUTH, "Utilisateurs & droits"),
                NavLeaf(PAGE_DOC_GEN_LOG, "Historique documents"),
                NavLeaf(PAGE_ACTIVITY_AUDIT, "Journal d’activité global"),
                NavLeaf(PAGE_SENSITIVE_AUDIT, "Audit données sensibles"),
                NavLeaf(PAGE_SETTINGS, "Paramètres & données"),
                NavLeaf(PAGE_BACKUP_RESTORE, "Sauvegarde & restauration"),
            ),
            expanded=False,
        ),
    )





def build_sidebar_nav(

    tree: QTreeWidget,

    *,

    style: QStyle,

    nav_labels: list[str],

    page_icons: list[QIcon],

    page_to_item: dict[int, QTreeWidgetItem],

    avancement_nav_items: dict[int, QTreeWidgetItem] | None = None,

) -> None:

    """

    Remplit ``tree`` : tableau de bord puis groupes repliables.

    Remplit ``page_to_item`` pour chaque page.

    """

    tree.clear()

    page_to_item.clear()

    if avancement_nav_items is not None:
        avancement_nav_items.clear()



    def _label_for(leaf: NavLeaf) -> str:

        if leaf.label:

            return leaf.label

        return nav_labels[leaf.page_index]



    def _style_folder(item: QTreeWidgetItem) -> None:

        item.setData(0, ROLE_KIND, _KIND_FOLDER)

        f = QFont(item.font(0))

        f.setPointSize(max(9, f.pointSize() - 1))

        f.setWeight(QFont.Weight.DemiBold)

        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 102)

        item.setFont(0, f)

        item.setForeground(0, QColor("#b0bec5"))



    def add_leaf(

        parent: QTreeWidgetItem | None,

        label: str,

        stack_idx: int,

        sub_index: int | None = None,

    ) -> QTreeWidgetItem:

        if parent is None:

            it = QTreeWidgetItem(tree, [label])

        else:

            it = QTreeWidgetItem(parent, [label])

        it.setIcon(0, page_icons[stack_idx])

        if len(page_icons) == len(PAGE_ICON_KEYS):
            it.setData(0, ROLE_ICON_KEY, PAGE_ICON_KEYS[stack_idx])

        it.setData(0, ROLE_STACK, stack_idx)

        it.setData(0, ROLE_LABEL, label)

        it.setData(0, ROLE_KIND, _KIND_LEAF)

        it.setData(
            0,
            ROLE_SUBMODULE,
            sub_index if sub_index is not None else -1,
        )

        it.setToolTip(0, label)

        it.setTextAlignment(0, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter))

        page_to_item.setdefault(stack_idx, it)

        if avancement_nav_items is not None and sub_index is not None:
            avancement_nav_items[sub_index] = it

        return it



    def add_folder(title: str, folder_icon: QIcon, *, expanded: bool) -> QTreeWidgetItem:

        it = QTreeWidgetItem(tree, [title])

        it.setToolTip(0, title)

        it.setIcon(0, folder_icon)

        it.setData(0, ROLE_STACK, -1)

        it.setData(0, ROLE_LABEL, title)

        _style_folder(it)

        it.setExpanded(expanded)

        it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

        it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsSelectable)

        return it



    dash_label = nav_labels[PAGE_DASHBOARD]

    add_leaf(None, "Tableau de bord" if "Synthèse" in dash_label else dash_label, PAGE_DASHBOARD)



    for group in default_nav_groups():

        folder = add_folder(

            group.title,

            sidebar_icon(group.icon),

            expanded=group.expanded,

        )
        folder.setData(0, ROLE_ICON_KEY, group.icon)

        for leaf in group.items:

            add_leaf(
                folder,
                _label_for(leaf),
                leaf.page_index,
                leaf.sub_index,
            )



    install_sidebar_accordion(tree)
    tree.setCurrentItem(page_to_item[PAGE_DASHBOARD])


def install_sidebar_accordion(tree: QTreeWidget) -> None:
    """Keep one sibling group open and reveal the current page on navigation."""
    active = [None]

    def expanded(item):
        parent = item.parent() or tree.invisibleRootItem()
        for index in range(parent.childCount()):
            sibling = parent.child(index)
            if sibling is not item and sibling.childCount():
                sibling.setExpanded(False)
        # Folder clicks can clear Qt's selection without changing the page.
        # Restore its highlight without reopening a deliberately closed group.
        if active[0] is not None:
            active[0].setSelected(True)

    def selected(current, previous):
        if current is None or current.childCount():
            return
        previous = active[0]
        active[0] = current
        for item, bold in ((previous, False), (current, True)):
            if item is not None and not item.childCount():
                font = QFont(item.font(0))
                font.setBold(bold)
                item.setFont(0, font)
        parent = current.parent() if current is not None else None
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()

    tree.itemExpanded.connect(expanded)
    tree.currentItemChanged.connect(selected)
    tree.collapseAll()

