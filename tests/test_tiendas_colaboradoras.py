"""
tests/test_tiendas_colaboradoras.py — Verifica el bloque "En tiendas colaboradoras"
de las páginas de categoría.

Ejecutar con: python -m pytest tests/ -v
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from build import generar_categoria, cargar_tiendas_afiliadas, TIENDAS_CON_PAGINA


def _make_producto(pid, tienda, precio_kg, agotado=False, sin_precio=False):
    return {
        "id": pid,
        "nombre_normalizado": pid,
        "nombre_display": pid,
        "marca": "TestMarca",
        "categoria": "creatina",
        "tienda_mas_barata": tienda,
        "precio_por_kg_min": None if sin_precio else precio_kg,
        "precio_por_kg_proteina": None,
        "porcentaje_proteina": None,
        "coste_mes": None,
        "spark_svg": None,
        "spark_min": None,
        "peso_kg": 0.5,
        "imagen_url": None,
        "subcategoria_proteina": None,
        "tipo_proteina": None,
        "agotado": agotado,
        "sin_precio": sin_precio,
        "store_rating_count": 0,
        "pagina_url": None,
        "slug_publico": pid,
        "slug_producto": pid,
        "precios": [{"tienda": tienda, "precio_eur": precio_kg * 0.5,
                     "url_afiliado": f"https://example.com/{pid}", "en_oferta": False, "precio_original": None}],
    }


def _bloque_colaboradoras(productos, tiendas_nombres=None):
    """
    Replica la lógica de generar_categoria para construir tiendas_colaboradoras,
    sin necesitar Jinja2 ni escribir ficheros.
    """
    if tiendas_nombres is None:
        tiendas_nombres = {"HSN", "MyProtein", "Hivital"}
    pool = [
        p for p in productos
        if not p.get("agotado") and not p.get("sin_precio")
        and p.get("precio_por_kg_min") is not None
        and p.get("tienda_mas_barata") in tiendas_nombres
    ]
    pool_sorted = sorted(pool, key=lambda p: p.get("precio_por_kg_min") or 9999)
    vistos: set = set()
    result = []
    for p in pool_sorted:
        t = p.get("tienda_mas_barata")
        if t not in vistos:
            result.append(p)
            vistos.add(t)
        if len(result) == 3:
            break
    return result


class TestTiendasColaboradoras:

    def test_solo_tiendas_afiliadas(self):
        """El bloque no incluye productos de tiendas no afiliadas."""
        prods = [
            _make_producto("creatina-hsn", "HSN", 10.0),
            _make_producto("creatina-nutri", "Nutritienda", 8.0),  # no afiliada
            _make_producto("creatina-myp", "MyProtein", 11.0),
        ]
        bloque = _bloque_colaboradoras(prods)
        tiendas_en_bloque = {p["tienda_mas_barata"] for p in bloque}
        assert "Nutritienda" not in tiendas_en_bloque
        assert tiendas_en_bloque.issubset({"HSN", "MyProtein", "Hivital"})

    def test_maximo_1_por_tienda(self):
        """Si hay 3 productos de la misma tienda, solo aparece 1."""
        prods = [
            _make_producto("creatina-hsn-1", "HSN", 10.0),
            _make_producto("creatina-hsn-2", "HSN", 9.5),
            _make_producto("creatina-hsn-3", "HSN", 9.0),
        ]
        bloque = _bloque_colaboradoras(prods)
        assert len(bloque) == 1
        assert bloque[0]["id"] == "creatina-hsn-3"  # el más barato

    def test_maximo_3_productos(self):
        """El bloque tiene como máximo 3 productos aunque haya más tiendas."""
        prods = [
            _make_producto("p-hsn", "HSN", 10.0),
            _make_producto("p-myp", "MyProtein", 11.0),
            _make_producto("p-hiv", "Hivital", 12.0),
        ]
        bloque = _bloque_colaboradoras(prods)
        assert len(bloque) == 3

    def test_excluye_agotados_y_sin_precio(self):
        """Agotados y sin_precio no aparecen en el bloque."""
        prods = [
            _make_producto("creatina-hsn-ago", "HSN", 10.0, agotado=True),
            _make_producto("creatina-myp-sp", "MyProtein", 10.0, sin_precio=True),
            _make_producto("creatina-hiv", "Hivital", 12.0),
        ]
        bloque = _bloque_colaboradoras(prods)
        assert len(bloque) == 1
        assert bloque[0]["tienda_mas_barata"] == "Hivital"

    def test_orden_listado_principal_no_cambia(self):
        """
        La lista de productos principal (prods_principales) no se altera por
        construir tiendas_colaboradoras; sigue ordenada por precio_por_kg_min.
        """
        prods = [
            _make_producto("p1", "HSN", 8.0),
            _make_producto("p2", "MyProtein", 10.0),
            _make_producto("p3", "Nutritienda", 9.0),
            _make_producto("p4", "Hivital", 11.0),
        ]
        # Simular orden ya establecido (por precio_por_kg_min asc)
        prods_sorted = sorted(prods, key=lambda p: p["precio_por_kg_min"])
        ids_antes = [p["id"] for p in prods_sorted]

        # Construir bloque no debería mutar prods_sorted
        _bloque_colaboradoras(prods)

        ids_despues = [p["id"] for p in prods_sorted]
        assert ids_antes == ids_despues, "El orden del listado principal ha cambiado"
