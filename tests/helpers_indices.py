"""Helpers de test para elegir índices con el mecanismo real (lista con casillas)."""
from PySide6.QtCore import Qt


def item_lista(form, sn):
    lista = form.lista_indices
    for i in range(lista.count()):
        if lista.item(i).data(Qt.ItemDataRole.UserRole) == sn:
            return lista.item(i)
    return None


def tildar(form, sn, marcar=True):
    item_lista(form, sn).setCheckState(Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked)


def solo(form, sn):
    """Deja elegido únicamente `sn` (queda como principal). Requiere `sn` visible en la lista."""
    for s in form.indices_seleccionados():
        form._cambiar_seleccion(s, False)
    tildar(form, sn)
