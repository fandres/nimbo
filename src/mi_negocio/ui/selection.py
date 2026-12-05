"""Selection-dependent actions must not use Qt's stale current index."""

def selected_row(view):
    rows = {index.row() for index in view.selectionModel().selectedIndexes()}
    current = view.currentIndex().row()
    return current if current in rows else min(rows, default=-1)
