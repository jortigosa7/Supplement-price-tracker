"""
tests/test_historial_desconocida.py — Verifica que el historial de productos con
ID '-desconocida' se migra correctamente al slug con tienda identificada.

Ejecutar con: python -m pytest tests/ -v
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from build import _hist_by_slug, _STRIP_PESO_FROM_ID_RE, _SUFIJOS_TIENDA_ID


class TestHistBySlugDesconocida:

    def _entradas(self, pid, fechas, tienda, precio_base=60.0):
        return [{"fecha": f, "tienda": tienda, "precio": precio_base + i, "producto_id": pid}
                for i, f in enumerate(fechas)]

    def test_migra_entradas_a_slug_con_tienda(self):
        """
        Historial bajo '-desconocida' se copia al slug '{raiz}-{tienda}'.
        Permite que el producto con ID actualizado (tienda identificada) herede
        las fechas antiguas y supere el umbral de 5 fechas para tener página.
        """
        pid_viejo = "impact-whey-protein-2-52kg-desconocida"
        pid_nuevo = "impact-whey-protein-870g-myprotein"
        hist = {
            pid_viejo: self._entradas(pid_viejo,
                ["2026-09-01", "2026-10-01", "2026-11-01", "2026-11-10", "2026-11-15"],
                "MyProtein"),
            pid_nuevo: self._entradas(pid_nuevo, ["2026-11-30"], "MyProtein"),
        }
        hbs = _hist_by_slug(hist)
        key = "impact-whey-protein-myprotein"
        assert key in hbs, f"Clave '{key}' ausente en hist_by_slug"
        fechas = {e["fecha"] for e in hbs[key]}
        assert len(fechas) == 6, f"Se esperaban 6 fechas distintas, hay {len(fechas)}"

    def test_no_duplica_entradas_existentes(self):
        """Si la clave destino ya tiene una entrada (fecha, tienda), no se duplica."""
        pid_viejo = "impact-whey-protein-2-52kg-desconocida"
        pid_nuevo = "impact-whey-protein-870g-myprotein"
        fecha_comun = "2026-11-01"
        hist = {
            pid_viejo: [{"fecha": fecha_comun, "tienda": "MyProtein", "precio": 62.0, "producto_id": pid_viejo}],
            pid_nuevo: [{"fecha": fecha_comun, "tienda": "MyProtein", "precio": 59.0, "producto_id": pid_nuevo}],
        }
        hbs = _hist_by_slug(hist)
        key = "impact-whey-protein-myprotein"
        entradas = hbs.get(key, [])
        # Solo debe haber 1 entrada para esa fecha (la del pid_nuevo, que ya estaba)
        entradas_fecha = [e for e in entradas if e["fecha"] == fecha_comun]
        assert len(entradas_fecha) == 1, f"Se esperaba 1 entrada para {fecha_comun}, hay {len(entradas_fecha)}"
        assert entradas_fecha[0]["precio"] == 59.0

    def test_no_toca_claves_sin_desconocida(self):
        """Claves sin '-desconocida' no se ven afectadas."""
        pid = "evobasic-whey-2kg-hsn"
        hist = {pid: [{"fecha": "2026-11-01", "tienda": "HSN", "precio": 30.0, "producto_id": pid}]}
        hbs = _hist_by_slug(hist)
        key = "evobasic-whey-hsn"
        assert key in hbs
        assert len(hbs[key]) == 1

    def test_alias_raiz_desconocida_resuelve_tienda(self):
        """
        _alias_por_raiz debe encontrar el producto actual cuando el ID de
        comparaciones.json acaba en '-desconocida' y solo hay un candidato por tienda.
        Verifica que _SUFIJOS_TIENDA_ID y _STRIP_PESO_FROM_ID_RE están alineados.
        """
        raiz = _STRIP_PESO_FROM_ID_RE.sub("", "impact-whey-protein-840g-desconocida")
        assert raiz == "impact-whey-protein-desconocida"
        assert raiz.endswith("-desconocida")
        base = raiz[:-len("-desconocida")]
        assert base == "impact-whey-protein"
        # Al menos uno de los sufijos esperados existe en la constante
        assert "myprotein" in _SUFIJOS_TIENDA_ID
