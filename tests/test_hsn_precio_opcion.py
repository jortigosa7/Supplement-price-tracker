"""
tests/test_hsn_precio_opcion.py — Verifica que _extraer_precio_opcion_detalle
busca el finalPrice dentro del bloque optionPrices y no en apariciones previas
del option_id en otros bloques JSON (p.ej. initProductAnalysis).
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from scrapers.hsn import _extraer_precio_opcion_detalle


def _html_con_id_antes_en_analyses(option_id, precio_correcto):
    """
    HTML mínimo donde el option_id aparece primero en initProductAnalysis
    (sin finalPrice) y después en optionPrices (con finalPrice correcto).
    """
    return (
        f'<html><body>'
        f'<script>initProductAnalysis() {{ return {{ analyses: '
        f'{{"{option_id}":[{{"file":"https://cdn.example.com/cert-{option_id}.pdf"}}]}} }} }}</script>'
        f'<script>[{{"currencyFormat":"%s €","optionPrices":'
        f'{{"{option_id}":{{"baseOldPrice":{{"amount":99.0}},'
        f'"finalPrice":{{"amount":{precio_correcto}}}}}}}'
        f'}}]</script>'
        f'</body></html>'
    )


class TestExtraerPrecioOpcionDetalle:

    def test_id_en_analyses_antes_de_optionPrices(self):
        """El ID aparece antes en analyses (sin finalPrice) y después en optionPrices."""
        html = _html_con_id_antes_en_analyses("10122", 7.40)
        precio = _extraer_precio_opcion_detalle(html, "10122")
        assert precio == 7.40, f"Se esperaba 7.40, se obtuvo {precio}"

    def test_id_solo_en_optionPrices(self):
        """Comportamiento normal: el ID solo está en optionPrices."""
        html = (
            '<script>[{"optionPrices":{"16449":{"baseOldPrice":{"amount":37.0},'
            '"finalPrice":{"amount":13.90}}}}]</script>'
        )
        precio = _extraer_precio_opcion_detalle(html, "16449")
        assert precio == 13.90

    def test_sin_optionPrices_fallback_html_completo(self):
        """Sin bloque optionPrices usa el HTML completo como fallback."""
        html = (
            '<script>{"99999":{"baseOldPrice":{"amount":10.0},'
            '"finalPrice":{"amount":5.50}}}</script>'
        )
        precio = _extraer_precio_opcion_detalle(html, "99999")
        assert precio == 5.50

    def test_id_ausente_devuelve_none(self):
        html = '<script>[{"optionPrices":{"11111":{"finalPrice":{"amount":9.0}}}}]</script>'
        precio = _extraer_precio_opcion_detalle(html, "99999")
        assert precio is None

    def test_option_id_vacio_devuelve_none(self):
        assert _extraer_precio_opcion_detalle("<html></html>", "") is None
