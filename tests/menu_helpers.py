def menu_actions(menu):
    """Index leaf actions, including those inside submenus."""
    result = {}
    for action in menu.actions():
        if action.menu():
            result.update(menu_actions(action.menu()))
        elif not action.isSeparator():
            result[action.text()] = action
    return result
