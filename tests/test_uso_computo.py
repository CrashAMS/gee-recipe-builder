"""Contador aproximado de cómputo EE (F1 uso-computo). Sin red ni EE real; config en tmp_path."""
from datetime import datetime, timezone

import pytest

from app.gee import config, uso
from app.gee.exportador import interpretar_estado

TABLA = (" EECU\xb7s PeakMem Count  Description\n"
         "  0.022     12k    95  (plumbing)\n"
         "  0.001    6.8k    16  Algorithm Image.addBands\n"
         "   -       141k     2  Algorithm Collection.reduceColumns\n")


@pytest.fixture(autouse=True)
def _cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))


def test_sumar_eecu_tabla_real_y_robustez():
    assert uso.sumar_eecu(TABLA) == pytest.approx(0.023)
    assert uso.sumar_eecu("") == 0.0
    assert uso.sumar_eecu(None) == 0.0
    assert uso.sumar_eecu("Description\n 1.0 x\n") == 0.0  # sin columna EECU
    assert uso.sumar_eecu(" EECU\xb7s Count\n   -   2  algo\n  basura\n") == 0.0


def test_acumulado_por_proyecto_y_mes():
    uso._acumular("a", 10.0, 1)
    uso._acumular("a", 5.5, 2)
    uso._acumular("b", 1.0, 1)
    assert uso.uso_mes("a") == (15.5, 3)
    assert uso.uso_mes("b") == (1.0, 1)
    assert uso.uso_mes("c") == (0.0, 0)
    assert uso.uso_mes(None) == (0.0, 0)


def test_corte_de_mes_hora_pacifico():
    # 2026-03-01 05:00 UTC = 2026-02-28 21:00 en el Pacífico
    assert uso.mes_actual(datetime(2026, 3, 1, 5, 0, tzinfo=timezone.utc)) == "2026-02"
    assert uso.mes_actual(datetime(2026, 3, 1, 9, 0, tzinfo=timezone.utc)) == "2026-03"


def test_cambio_de_mes_no_mezcla(monkeypatch):
    monkeypatch.setattr(uso, "mes_actual", lambda ahora=None: "2026-01")
    uso._acumular("a", 100.0, 1)
    monkeypatch.setattr(uso, "mes_actual", lambda ahora=None: "2026-02")
    assert uso.uso_mes("a") == (0.0, 0)
    uso._acumular("a", 1.0, 1)
    assert uso.uso_mes("a") == (1.0, 1)


def test_tareas_dedupe_y_no_cuentan_consulta():
    assert uso.sumar_tarea("a", "T1", 3600.0) is True
    assert uso.sumar_tarea("a", "T1", 3600.0) is False
    assert uso.sumar_tarea("a", "T2", 1.0) is True
    assert uso.uso_mes("a") == (3601.0, 0)
    assert uso.sumar_tarea("a", "T3", None) is False
    assert uso.sumar_tarea("a", "T3", "no-num") is False


def test_archivo_corrupto_da_cero_y_se_recupera():
    uso._ruta().parent.mkdir(parents=True, exist_ok=True)
    uso._ruta().write_text("{no json", encoding="utf-8")
    assert uso.uso_mes("a") == (0.0, 0)
    uso._acumular("a", 2.0, 1)
    assert uso.uso_mes("a") == (2.0, 1)
    uso._ruta().write_text('{"a": [1, 2]}', encoding="utf-8")
    assert uso.uso_mes("a") == (0.0, 0)


def test_medir_acumula_y_no_propaga_errores_del_contador(monkeypatch):
    import ee
    config.guardar_project("p")
    monkeypatch.setattr(uso, "_lanzar", lambda project, ids: uso._procesar(project, ids))
    monkeypatch.setattr(uso, "_pedir_perfiles", lambda ids: TABLA)

    class FakeData:
        @staticmethod
        def profiling(hook):
            import contextlib

            @contextlib.contextmanager
            def cm():
                hook("ID1")
                yield
            return cm()
    monkeypatch.setattr(ee, "data", FakeData, raising=False)
    with uso.medir():
        pass
    assert uso.uso_mes("p")[1] == 1
    assert uso.uso_mes("p")[0] == pytest.approx(0.023)

    def boom(ids):
        raise RuntimeError("sin perfil")
    monkeypatch.setattr(uso, "_pedir_perfiles", boom)
    with uso.medir():
        pass  # no propaga
    assert uso.uso_mes("p")[1] == 1


def test_medir_deja_pasar_excepciones_del_cuerpo(monkeypatch):
    config.guardar_project("p")
    with pytest.raises(ValueError):
        with uso.medir():
            raise ValueError("del cálculo")


def test_medir_sin_proyecto_no_hace_nada():
    with uso.medir():
        pass
    assert uso.uso_mes("p") == (0.0, 0)


def test_progreso_export_trae_eecu_opcional():
    assert interpretar_estado({"state": "COMPLETED", "id": "x", "batch_eecu_usage_seconds": 12.5}).eecu_s == 12.5
    assert interpretar_estado({"state": "COMPLETED", "id": "x"}).eecu_s is None
    assert interpretar_estado({"state": "COMPLETED", "batch_eecu_usage_seconds": "raro"}).eecu_s is None


# ---- UI ----

def test_menu_muestra_uso_url_y_sin_proyecto(qtbot, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from app.ui.encabezado import Encabezado, texto_uso
    enc = Encabezado()
    qtbot.addWidget(enc)
    enc.actualizar()
    assert not enc.act_uso.isEnabled()
    assert not enc.act_uso.isVisible() and not enc.act_ver_uso.isVisible()
    config.guardar_project("mi-proyecto")
    uso._acumular("mi-proyecto", 3600.0 * 1.5, 4)
    enc.actualizar()
    assert enc.act_uso.text() == "Cómputo de este mes: ~1.50 h de 150 (aprox.)"
    assert "Community" in enc.act_uso.toolTip() and "mosaicos" not in enc.act_uso.toolTip()
    assert enc.act_uso in enc.menu_proyecto.actions()
    abiertas = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: abiertas.append(u.toString()) or True)
    enc.act_ver_uso.trigger()
    assert abiertas == ["https://console.cloud.google.com/iam-admin/quotas/list?service=earthengine.googleapis.com&project=mi-proyecto"]


def test_texto_uso_en_segundos_si_es_poco():
    from app.ui.encabezado import texto_uso
    assert texto_uso(12.0) == "Cómputo de este mes: ~12 s de 150 h (aprox.)"
    assert texto_uso(0.0) == "Cómputo de este mes: ~0 s de 150 h (aprox.)"


def test_sumar_eecu_acepta_sufijos_y_notacion_cientifica():
    from app.gee.uso import sumar_eecu
    texto = " EECU·s PeakMem Count  Description\n  1.5k  12k  95  a\n  2e-3  6.8k  16  b\n   -  141k  2  c\n"
    assert abs(sumar_eecu(texto) - 1500.002) < 1e-9


def test_medir_sincrono_deja_el_costo_en_la_medicion(monkeypatch):
    import contextlib
    import ee

    config.guardar_project("proj")

    @contextlib.contextmanager
    def perfilado(cb):
        cb("ID1")
        yield

    monkeypatch.setattr(ee.data, "profiling", perfilado, raising=False)
    monkeypatch.setattr(uso, "_pedir_perfiles", lambda ids: TABLA)
    with uso.medir(sincrono=True) as m:
        pass
    assert m.eecu_s == pytest.approx(0.023)
    assert uso.uso_mes("proj")[0] == pytest.approx(0.023)


def test_medir_sincrono_sin_proyecto_no_mide():
    with uso.medir(sincrono=True) as m:
        pass
    assert m.eecu_s is None
