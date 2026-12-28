"""
tests/test_bajadas_bruscas.py — Regla 2 de verificar_anomalias_precio: en qué tiendas
una bajada >40 % tumba el build.

Ejecutar con: python -m pytest tests/ -v
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import build


def _hay_error(tienda, tmp_path, monkeypatch):
    """Whey de 700 g que pasa de 34,99 € a 20,99 € (caso real de Prozis, 25 dic 2026)."""
    historial = [{"producto_id": "whey-700g", "tienda": tienda, "precio": 34.99, "fecha": f"2026-12-{d}"}
                 for d in (14, 16, 18, 21)]
    (tmp_path / "price_history.json").write_text(json.dumps(historial))
    monkeypatch.setattr(build, "DATA_DIR", str(tmp_path))
    producto = {
        "id": "whey-700g", "categoria": "proteina-whey", "nombre_normalizado": "Whey 700g",
        "peso_kg": 0.7, "precio_min": 20.99, "precio_por_kg_min": 29.99,
        "precios": [{"tienda": tienda, "precio_eur": 20.99, "fecha": "2026-12-25"}],
    }
    return build.verificar_anomalias_precio([producto])


@pytest.mark.parametrize("tienda", ["Prozis", "MyProtein"])
def test_rebaja_solo_avisa(tienda, tmp_path, monkeypatch):
    assert _hay_error(tienda, tmp_path, monkeypatch) is False


@pytest.mark.parametrize("tienda", ["HSN", "Nutritienda", "Hivital"])
def test_en_el_resto_sigue_siendo_error(tienda, tmp_path, monkeypatch):
    assert _hay_error(tienda, tmp_path, monkeypatch) is True
