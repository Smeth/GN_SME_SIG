"""One-level company/brigade ordering, shared by preview and exports."""


def organized_labels(labels, parents):
    if not parents:
        return list(labels)
    known = set(labels)
    valid = {child: parent for child, parent in parents.items()
             if child in known and parent in known and child != parent and parent not in parents}
    return [item for label in labels if label not in valid
            for item in [label] + [child for child in labels if valid.get(child) == label]]
