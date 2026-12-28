"""
scrapers/base.py — Utilidades compartidas por todos los scrapers
"""

import re
import time
import urllib.parse
import requests
from datetime import datetime

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}

TODAY = datetime.now().strftime("%Y-%m-%d")


def hacer_peticion(url: str, max_reintentos: int = 3, delay: int = 2) -> requests.Response | None:
    for intento in range(max_reintentos):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                return r
            if r.status_code == 429:
                print(f"   Rate limited, esperando 15s...")
                time.sleep(15)
            else:
                print(f"   HTTP {r.status_code} para {url}")
        except requests.exceptions.Timeout:
            print(f"   Timeout (intento {intento+1}/{max_reintentos})")
        except requests.exceptions.ConnectionError:
            print(f"   Error de conexion (intento {intento+1}/{max_reintentos})")
        except requests.exceptions.RequestException as e:
            print(f"   Error: {e}")
            return None
        if intento < max_reintentos - 1:
            time.sleep(delay)
    return None


def url_canonica(url: str) -> str:
    """URL de la ficha sin el envoltorio de Awin ni el parámetro ?variation= de MyProtein.

    Sirve para comparar URLs entre builds aunque el enlace final apunte a una
    variante concreta (sabor/formato) que puede cambiar de un día para otro.
    """
    if not url:
        return ""
    if "awin1.com" in url:
        m = re.search(r"[?&]ued=([^&]+)", url)
        if m:
            url = urllib.parse.unquote(m.group(1))
    return re.sub(r"[?&]variation=\d+$", "", url)


# Scrapes que se guardaron con precios erróneos: (tienda, fecha). No sirven como dato
# anterior de reserva ni como historial de precios.
#   HSN 2026-12-23 y 2026-12-25: HSN quitó el <select> de formatos y se guardó el precio
#   "Desde" (bote pequeño) con el peso del formato grande (Evobasic 2 kg a 12,30 €). El 25
#   se relanzó ya arreglado, pero con la misma fecha: ese día HSN no suma al historial.
SCRAPES_DESCARTADOS = {("HSN", "2026-12-23"), ("HSN", "2026-12-25")}


# Tiendas que ya no salen en la web. No se scrapean, y sus productos se quitan de los
# datasets ya guardados. Para recuperar una, sacarla de aquí (ver CLAUDE.md).
#   Prozis (dic 2026): sin afiliación, y su web bloquea el scraper a ratos, así que
#   se publicaban precios de hace semanas.
TIENDAS_RETIRADAS = {"Prozis"}


def scrape_descartado(tienda: str, fecha: str) -> bool:
    return (tienda, fecha) in SCRAPES_DESCARTADOS


def seleccionar_mejor_formato(formatos: list[tuple[float, float]]) -> tuple[float, float] | None:
    """
    De una lista de (peso_kg, precio_eur), devuelve el formato con menor €/kg.
    Ignora formatos con peso o precio <= 0.
    """
    validos = [(p, pr) for p, pr in formatos if p > 0 and pr > 0]
    if not validos:
        return None
    return min(validos, key=lambda v: v[1] / v[0])


def producto_base(nombre, precio_str, marca, categoria, tienda, url, imagen_url=None) -> dict:
    """Schema plano compartido por todos los scrapers."""
    return {
        "nombre":         nombre.strip(),
        "precio":         precio_str.strip() if precio_str else "N/A",
        "marca":          marca.strip() if marca else "",
        "categoria":      categoria,
        "tienda":         tienda,
        "url":            url,
        "imagen_url":     imagen_url or None,
        "fecha_scraping": TODAY,
    }
