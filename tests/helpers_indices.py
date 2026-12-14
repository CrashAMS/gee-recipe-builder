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


def indice_inicial(ventana_o_form, sn="AFRI1600"):
    """La app arranca sin índice (pulido F1): los tests que asumían uno lo tildan con esto."""
    form = getattr(ventana_o_form, "form", ventana_o_form)
    if not form.indices_seleccionados():
        tildar(form, sn)
