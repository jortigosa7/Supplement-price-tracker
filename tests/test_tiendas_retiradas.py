"""
tests/test_tiendas_retiradas.py — Una tienda de TIENDAS_RETIRADAS no vuelve a la web por
los fallbacks, y quitarla no tumba el build.

Ejecutar con: python -m pytest tests/ -v
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import checks
import scraper

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_el_dataset_anterior_no_la_recupera(tmp_path):
    fichero = tmp_path / "suplementos_20261228.json"
    fichero.write_text(json.dumps([
        {"tienda": "Prozis", "url": "p", "fecha_scraping": "2026-12-10"},
        {"tienda": "Hivital", "url": "h", "fecha_scraping": "2026-12-28"},
    ]))
    assert [p["tienda"] for p in scraper.cargar_datos_anteriores([str(fichero)])] == ["Hivital"]


def test_check_tienda_solo_perdona_a_las_retiradas():
    assert checks._check_por_tienda({"HSN": 80}, {"HSN": 80, "Prozis": 86}) == []
    assert len(checks._check_por_tienda({"HSN": 80}, {"HSN": 80, "MyProtein": 52})) == 1


def test_sitemap_descuenta_solo_los_pares_retirados_nuevos():
    antes = {"n_sitemap_indexable": 83}
    assert checks._check_metricas({"n_sitemap_indexable": 81, "n_pares_retirados": 2}, antes) == []
    # Una página más de la cuenta sigue siendo error
    assert len(checks._check_metricas({"n_sitemap_indexable": 80, "n_pares_retirados": 2}, antes)) == 1
    # Y en el build siguiente ya no hay margen
    antes = {"n_sitemap_indexable": 81, "n_pares_retirados": 2}
    assert len(checks._check_metricas({"n_sitemap_indexable": 79, "n_pares_retirados": 2}, antes)) == 1


def test_un_par_no_esta_activo_y_retirado_a_la_vez():
    with open(os.path.join(RAIZ, "data", "comparaciones.json"), encoding="utf-8") as f:
        comp = json.load(f)
    assert comp["total"] == len(comp["pares"])
    activos = {(p["id_a"], p["id_b"]) for p in comp["pares"]}
    assert not activos & {(p["id_a"], p["id_b"]) for p in comp["retirados"]}
