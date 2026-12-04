"""
tests/test_hsn_rating.py — Verifica que _scrape_detalle extrae correctamente
el store_rating cuando @type es una lista (nuevo formato HSN nov 2026).

Ejecutar con: python -m pytest tests/ -v
"""

import sys
import os
import json
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def _html_con_rating_lista(rating_value=4.7, review_count=21202):
    """HTML mínimo con @type como lista (formato nuevo de HSN desde nov 2026)."""
    ld = json.dumps({
        "@context": "https://schema.org",
        "@type": ["ProductGroup", "DietarySupplement"],
        "name": "EvoWhey Protein",
        "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": rating_value,
            "bestRating": 5,
            "reviewCount": review_count,
            "worstRating": 0,
        },
        "image": "https://cdn.hsn.es/evowhey.jpg",
    })
    return f'<html><head></head><body><script type="application/ld+json">{ld}</script></body></html>'


def _html_con_rating_product():
    """HTML mínimo con @type="Product" (formato antiguo, debe seguir funcionando)."""
    ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "EvoWhey Protein",
        "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": 4.5,
            "reviewCount": 500,
        },
        "image": "https://cdn.hsn.es/evowhey.jpg",
    })
    return f'<html><head></head><body><script type="application/ld+json">{ld}</script></body></html>'


def _html_con_rating_graph():
    """HTML mínimo con @graph (otro formato alternativo)."""
    ld = json.dumps({
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebPage", "name": "EvoWhey"},
            {
                "@type": "Product",
                "name": "EvoWhey Protein",
                "aggregateRating": {
                    "@type": "AggregateRating",
                    "ratingValue": 4.3,
                    "reviewCount": 300,
                },
            },
        ],
    })
    return f'<html><head></head><body><script type="application/ld+json">{ld}</script></body></html>'


def _scrape_detalle_con_html(html: str) -> dict:
    """Llama a _scrape_detalle redirigiendo la caché para que use el HTML dado."""
    from scrapers.hsn import _scrape_detalle
    url = "https://www.hsnstore.com/test-producto"
    with patch("scrapers.hsn.get_cached", return_value=html):
        with patch("scrapers.hsn.save_cache"):
            return _scrape_detalle(url, "EvoWhey Protein")


class TestHsnRatingExtraccion:

    def test_tipo_lista_extrae_rating(self):
        """@type como lista ["ProductGroup","DietarySupplement"] debe extraer rating."""
        result = _scrape_detalle_con_html(_html_con_rating_lista(4.7, 21202))
        assert result.get("store_rating") == 4.7
        assert result.get("store_rating_count") == 21202

    def test_tipo_product_sigue_funcionando(self):
        """@type="Product" (formato antiguo) debe seguir funcionando."""
        result = _scrape_detalle_con_html(_html_con_rating_product())
        assert result.get("store_rating") == 4.5
        assert result.get("store_rating_count") == 500

    def test_graph_extrae_rating(self):
        """@graph con nodo Product debe extraer el rating."""
        result = _scrape_detalle_con_html(_html_con_rating_graph())
        assert result.get("store_rating") == 4.3
        assert result.get("store_rating_count") == 300

    def test_sin_rating_devuelve_dict_sin_campo(self):
        """HTML sin aggregateRating no debe añadir el campo."""
        html = '<html><body><script type="application/ld+json">{"@type":"Product","name":"X"}</script></body></html>'
        result = _scrape_detalle_con_html(html)
        assert "store_rating_count" not in result

    def test_imagen_extraida_con_tipo_lista(self):
        """La imagen también se extrae cuando @type es lista."""
        result = _scrape_detalle_con_html(_html_con_rating_lista())
        assert result.get("imagen_url") == "https://cdn.hsn.es/evowhey.jpg"
