"""
tests/test_hsn_variantes.py — Lectura del JSON de variantes de HSN (sin <select> desde
el 23 dic 2026) y protección contra publicar el precio "Desde" con el peso grande.

Ejecutar con: python -m pytest tests/ -v
"""

import datetime
import json
import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import build
import scraper
from scrapers import hsn


def _ficha(attributes, precios, salable, info=None):
    config = {
        "attributes": attributes,
        "optionPrices": {k: {"oldPrice": {"amount": v * 2}, "finalPrice": {"amount": v}}
                         for k, v in precios.items()},
        "salable": salable,
        "additionalInfo": {k: {"servs": f"Serv. / Racs.: {n}"} for k, n in (info or {}).items()},
    }
    return ("<html><script>const c = initConfigurableOptions(\n   '25491',\n   "
            + json.dumps(config) + ",\n {});</script>"
            "<script>function initConfigurableOptions(productId, optionConfig) {}</script></html>")


# Datos reales de la ficha de Evobasic (25 dic 2026)
EVOBASIC = _ficha(
    {"216": {"code": "content_weight", "options": [
        {"id": "6045", "label": "Monodosis (30g)", "products": ["26070", "26115", "26131"], "isSample": True},
        {"id": "1854", "label": "500g", "products": ["25529", "25571", "25600", "26368"], "isSample": False},
        {"id": "3486", "label": "2Kg", "products": ["25490", "25493", "25560", "26369"], "isSample": False},
        {"id": "26370", "label": "Pack (5x500g)", "products": ["25600"], "isPack": True, "isSalable": True}]},
     "218": {"code": "flavour", "options": [
         {"id": "4385", "label": "Capuchino Italiano", "products": ["25490"]},
         {"id": "1706", "label": "Chocolate", "products": ["25493"]}]}},
    {"25490": 39.985001, "25493": 39.985001, "25529": 11.418001, "25560": 37.136001,
     "25571": 10.274001, "25600": 11.418001, "26070": 1.65, "26115": 1.79, "26131": 1.79,
     "26368": 11.418001, "26369": 39.985001, "26370": 57.09},
    {"216": {"1854": ["25529"], "3486": ["25493"], "6045": ["26070", "26115", "26131"], "": ["26370"]}},
)


def _leer(html):
    r = MagicMock(status_code=200, text=html)
    with patch.object(hsn, "hacer_peticion", return_value=r), patch.object(hsn, "save_cache"):
        return hsn._obtener_precio_peso_fresco("https://www.hsnstore.com/x")


def _polvo(salable):
    return _ficha(
        {"216": {"code": "content_weight", "options": [
            {"id": "1", "label": "500g", "products": ["11"]},
            {"id": "2", "label": "1Kg", "products": ["12"]}]}},
        {"11": 28.05, "12": 53.37}, salable)


class TestFormato:

    def test_evobasic_2kg_con_el_sabor_en_stock(self):
        """2 kg a 39,99 € (chocolate); ni el 500 g ni la fresa agotada a 37,14 €."""
        assert _leer(EVOBASIC) == (2.0, 39.99, False, None)

    def test_formato_grande_agotado_no_cambia_el_peso(self):
        assert _leer(_polvo({"216": {"1": ["11"]}})) == (1.0, 53.37, False, None)

    def test_salable_como_dict_de_php(self):
        assert _leer(_polvo({"216": {"1": {"3": "11"}}}))[2] is False

    def test_todo_agotado(self):
        assert _leer(_polvo({"216": {}})) == (1.0, 53.37, True, None)
        assert _leer(_polvo([])) == (1.0, 53.37, True, None)

    def test_capsulas_precio_y_tomas_del_mismo_bote(self):
        """Evo 4:1:1 en tabletas: salía a 3,25 € (bote de 30) con 120 tomas."""
        html = _ficha(
            {"217": {"code": "content_size", "options": [
                {"id": "1", "label": "30 tabletas", "products": ["1"]},
                {"id": "2", "label": "120 tabletas", "products": ["2"]},
                {"id": "3", "label": "240 tabletas", "products": ["3"]}]}},
            {"1": 3.30, "2": 10.58, "3": 18.99},
            {"217": {"1": ["1"], "2": ["2"]}},
            {"1": 30, "2": 120, "3": 240})
        assert _leer(html) == (None, 10.58, False, 120)

    def test_sabores(self):
        config = hsn._extraer_config_variantes(EVOBASIC)
        assert hsn._sabores_desde_config(config) == ["capuchino italiano", "chocolate"]

    def test_ficha_sin_datos(self):
        assert _leer("<html>Desde 12,30 €</html>") == (None, None, False, None)


URL = "https://www.hsnstore.com/marcas/sport-series/evobasic-whey"
PREVIO = {"tienda": "HSN", "nombre": "Evobasic whey 2kg", "url": URL,
          "precio_eur": 35.09, "fecha_scraping": "2026-12-21"}


def _hace(dias):
    return (datetime.date.today() - datetime.timedelta(days=dias)).isoformat()


class TestSinFicha:

    def test_conserva_el_dato_anterior_con_su_fecha(self):
        productos = [{"nombre": "Evobasic whey", "precio": "12,30 €", "url": URL, "_ficha_sin_leer": True}]
        previo = {**PREVIO, "fecha_scraping": _hace(2)}
        assert hsn.conservar_dato_anterior(productos, [previo]) == 1
        assert productos[0]["precio"] == "35.09"
        assert productos[0]["fecha_scraping"] == _hace(2)

    def test_dato_demasiado_viejo_se_quita(self):
        productos = [{"nombre": "Evobasic whey", "precio": "12,30 €", "url": URL, "_ficha_sin_leer": True}]
        assert hsn.conservar_dato_anterior(productos, [{**PREVIO, "fecha_scraping": _hace(8)}]) == 0
        assert productos == []

    def test_no_toca_las_fichas_leidas(self):
        productos = [{"nombre": "Evobasic whey 2kg", "precio": "39.99", "url": URL}]
        assert hsn.conservar_dato_anterior(productos, [PREVIO]) == 0
        assert productos[0]["precio"] == "39.99"


class TestScrapeMasivoFallido:

    def test_sin_precios_confirmados_se_descarta_el_scrape(self):
        """El 23 dic 2026: listado correcto y 0 de 105 fichas legibles."""
        listado = ('<form class="product-item"><a class="product-item-link" href="' + URL + '">Evobasic whey</a>'
                   '<span class="price">12,30 €</span></form>')
        with patch.object(hsn, "hacer_peticion", return_value=MagicMock(status_code=200, text=listado)), \
                patch.object(hsn, "save_cache"), patch.object(hsn, "get_cached", return_value="<html></html>"), \
                patch.object(hsn, "_cargar_catalogo_hsn", return_value={URL: {"nombre": "Evobasic whey"}}), \
                patch.object(hsn, "_guardar_catalogo_hsn"), patch.object(hsn.time, "sleep"):
            assert hsn.scrape() == []


class TestScrapeDescartado:

    def test_datos_anteriores_saltan_el_scrape_malo(self, tmp_path):
        malo, bueno = tmp_path / "suplementos_20261223.json", tmp_path / "suplementos_20261221.json"
        mp = {"tienda": "MyProtein", "url": "m", "fecha_scraping": "2026-12-23"}
        malo.write_text(json.dumps([{**PREVIO, "precio_eur": 12.3, "fecha_scraping": "2026-12-23"}, mp]))
        bueno.write_text(json.dumps([PREVIO, {**mp, "fecha_scraping": "2026-12-21"}]))
        datos = scraper.cargar_datos_anteriores([str(malo), str(bueno)])
        assert sorted((p["tienda"], p["fecha_scraping"]) for p in datos) == [
            ("HSN", "2026-12-21"), ("MyProtein", "2026-12-23")]

    def test_historial_se_limpia(self, tmp_path, monkeypatch):
        monkeypatch.setattr(build, "DATA_DIR", str(tmp_path))
        entrada = {"producto_id": "evobeast", "tienda": "HSN", "precio": 26.95, "fecha": "2026-12-21"}
        (tmp_path / "price_history.json").write_text(json.dumps(
            [entrada, {**entrada, "precio": 16.18, "fecha": "2026-12-23"}]))
        _, historial = build.guardar_price_history([])
        assert historial == [entrada]


class TestFechaWeb:

    def test_prozis_no_arrastra_la_fecha(self):
        flat = [{"tienda": "HSN", "fecha_scraping": "2026-12-25"},
                {"tienda": "MyProtein", "fecha_scraping": "2026-12-23"},
                {"tienda": "Prozis", "fecha_scraping": "2026-12-21"},
                {"tienda": "Prozis", "fecha_scraping": "2026-12-10"}]
        fecha, desfasadas = build.fecha_web_y_desfasadas(flat, "2026-12-25")
        assert fecha == "2026-12-23"
        assert desfasadas == [{"tienda": "Prozis", "fecha": "10 de diciembre"}]
