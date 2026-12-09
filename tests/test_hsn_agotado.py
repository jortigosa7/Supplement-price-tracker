"""
tests/test_hsn_agotado.py — Verifica que _es_agotado detecta correctamente
el stock por opción, sin dispararse por packs o bloques externos.

Ejecutar con: python -m pytest tests/ -v
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from scrapers.hsn import _es_agotado


def _swatch_entry(option_id, is_pack=False, is_salable=True):
    pack_str = "true" if is_pack else "false"
    salable_str = "true" if is_salable else "false"
    return (
        f'{{"id":"{option_id}","label":"Opcion {option_id}",'
        f'"isPack":{pack_str},"isSalable":{salable_str},"position":0}}'
    )


class TestEsAgotado:

    def test_pack_no_salable_pero_sabor_normal_si(self):
        """
        Solo el Pack tiene isSalable:false; los sabores normales están disponibles.
        → no agotado.
        """
        # Opciones del select: 2 sabores normales + 1 pack
        opciones = [(2.0, "111"), (2.0, "112"), (2.0, "999")]
        # JSON: pack (999) no salable, sabores (111, 112) salables
        html = (
            _swatch_entry("111", is_pack=False, is_salable=True) + ","
            + _swatch_entry("112", is_pack=False, is_salable=True) + ","
            + _swatch_entry("999", is_pack=True, is_salable=False)
        )
        assert _es_agotado(html, opciones) is False

    def test_todas_opciones_no_salable(self):
        """
        Todos los sabores normales tienen isSalable:false → agotado.
        """
        opciones = [(2.0, "111"), (2.0, "112")]
        html = (
            _swatch_entry("111", is_pack=False, is_salable=False) + ","
            + _swatch_entry("112", is_pack=False, is_salable=False)
        )
        assert _es_agotado(html, opciones) is True

    def test_isalable_false_en_bloque_externo_no_cuenta(self):
        """
        'isSalable':false solo aparece en un bloque de producto recomendado,
        no en las opciones del producto actual → no agotado.
        """
        opciones = [(2.0, "111"), (2.0, "112")]
        # Las opciones propias son salables
        swatch_propio = (
            _swatch_entry("111", is_pack=False, is_salable=True) + ","
            + _swatch_entry("112", is_pack=False, is_salable=True)
        )
        # Bloque externo con otro option_id que tiene isSalable:false
        bloque_externo = '"id":"99999","isSalable":false'
        html = swatch_propio + "..." + bloque_externo
        assert _es_agotado(html, opciones) is False

    def test_sin_opciones_devuelve_false(self):
        """Sin opciones no se puede determinar → False."""
        assert _es_agotado('"isSalable":false', []) is False

    def test_mix_salable_no_salable_devuelve_false(self):
        """Un sabor disponible y otro no → no agotado (hay stock en algún sabor)."""
        opciones = [(2.0, "111"), (2.0, "112")]
        html = (
            _swatch_entry("111", is_pack=False, is_salable=True) + ","
            + _swatch_entry("112", is_pack=False, is_salable=False)
        )
        assert _es_agotado(html, opciones) is False
