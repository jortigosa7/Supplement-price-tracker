"""
scrapers/hsn.py — Scraper para HSN Store (hsnstore.com)

El grid de productos usa SSR (HTML estático del servidor). SpotlerSearch inyecta
el mismo grid vía XHR pero el HTML original ya contiene los form.product-item,
por lo que NO necesitamos Playwright para el listado.

Las páginas de detalle también se sirven en SSR: rating (JSON-LD), tabla nutricional
(div.nutritionalTable), servings (texto) y flavors (select anónimo) son extraíbles
con requests + BeautifulSoup.

Estrategia de caché:
  - Precio y peso: SIEMPRE petición fresca (no se cachean). Cada ejecución del
    scraper hace una petición por producto para obtener el precio actual.
  - Enriquecimiento (rating, nutrición, sabores): caché de 7 días.
    La petición fresca del paso anterior actualiza la caché, así que el
    enriquecimiento usa el HTML recién descargado sin petición adicional.
  → Peticiones por ejecución: ~7 (listados) + 1 por producto (detalle fresco)
"""

import datetime
import glob
import json
import os
import re
import time

import requests
from bs4 import BeautifulSoup

from .base import HEADERS, hacer_peticion, producto_base, seleccionar_mejor_formato
from .detail_cache import get_cached, save_cache

TIENDA   = "HSN"
BASE_URL = "https://www.hsnstore.com"
DELAY    = 2  # segundos entre peticiones
MAX_DIAS_CONSERVADO = 7  # igual que UMBRAL_DIAS_SCRAPE de checks.py
MIN_PRECIOS_CONFIRMADOS = 0.5  # por debajo se descarta el scrape entero

CATALOG_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "hsn_catalog.json")

CATEGORIAS = [
    # Proteínas — todas van a la misma categoría "Proteinas Whey" para que el
    # matching cross-tienda funcione. El subtipo se guarda en protein_subtype.
    {"nombre": "Proteinas Whey", "url": f"{BASE_URL}/nutricion-deportiva/proteinas/whey",               "protein_subtype": "whey"},
    {"nombre": "Proteinas Whey", "url": f"{BASE_URL}/nutricion-deportiva/proteinas/caseina",             "protein_subtype": "caseína"},
    {"nombre": "Proteinas Whey", "url": f"{BASE_URL}/nutricion-deportiva/proteinas/vegetales",           "protein_subtype": "vegetal"},
    {"nombre": "Proteinas Whey", "url": f"{BASE_URL}/nutricion-deportiva/proteinas/albumina-de-huevo",   "protein_subtype": "huevo"},
    {"nombre": "Proteinas Whey", "url": f"{BASE_URL}/nutricion-deportiva/proteinas/liberacion-secuencial", "protein_subtype": "secuencial"},
    {"nombre": "Proteinas Whey", "url": f"{BASE_URL}/nutricion-deportiva/proteinas/carne",               "protein_subtype": "carne"},
    # Otras categorías
    {"nombre": "Creatina",       "url": f"{BASE_URL}/nutricion-deportiva/creatina"},
    {"nombre": "BCAA",           "url": f"{BASE_URL}/nutricion-deportiva/aminoacidos/bcaa-s-ramificados"},
    {"nombre": "Pre-Entreno",    "url": f"{BASE_URL}/nutricion-deportiva/pre-entrenamiento"},
]


# Productos a excluir aunque aparezcan en las URLs de categoría.
# Criterio: no son proteínas en polvo para batidos (errores de categorización HSN).
NOMBRES_EXCLUIR = {
    "crema de arroz proteica",  # aparece en caseína pero es un carbohidrato
    "bicarbonato de sodio",
    "ácido málico",
    "claras de huevo",
    "cafeína natural",
}


def _cargar_catalogo_hsn() -> dict:
    """Carga el catálogo persistente de HSN. Devuelve {} si no existe."""
    try:
        with open(CATALOG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _guardar_catalogo_hsn(catalogo: dict) -> None:
    """Guarda el catálogo persistente."""
    os.makedirs(os.path.dirname(CATALOG_FILE), exist_ok=True)
    with open(CATALOG_FILE, "w", encoding="utf-8") as f:
        json.dump(catalogo, f, ensure_ascii=False, indent=2)


def _seed_catalogo_desde_datasets(catalogo: dict) -> None:
    """
    Puebla el catálogo desde la unión de datasets de los últimos 30 días.
    Para cada URL se guarda el nombre y la categoría más recientes (el dataset
    más reciente gana cuando la misma URL aparece en varios).
    protein_subtype queda a None (se rellena en ejecuciones siguientes).
    """
    datasets_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "datasets")
    archivos = sorted(glob.glob(os.path.join(datasets_dir, "suplementos_*.json")))
    if not archivos:
        print("  [catálogo HSN] No hay datasets para seed inicial")
        return

    hoy = datetime.date.today()
    hace_30 = hoy - datetime.timedelta(days=30)

    # Filtrar los datasets de los últimos 30 días (orden ascendente = más reciente último)
    archivos_periodo = []
    for arch in archivos:
        m = re.search(r"suplementos_(\d{4})(\d{2})(\d{2})\.json", os.path.basename(arch))
        if m:
            fecha = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if fecha >= hace_30:
                archivos_periodo.append(arch)
    if not archivos_periodo:
        archivos_periodo = archivos[-1:]  # fallback: solo el más reciente

    # Unión de URLs HSN; el dataset más reciente sobreescribe nombre/categoria
    vistos: dict = {}
    for arch in archivos_periodo:
        try:
            with open(arch, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"  [catálogo HSN] Error leyendo {os.path.basename(arch)}: {e}")
            continue
        for p in data:
            if p.get("tienda") != "HSN":
                continue
            url = p.get("url")
            if not url:
                continue
            vistos[url] = {
                "nombre":    p.get("nombre", ""),
                "categoria": p.get("categoria", ""),
            }

    hoy_str = hoy.isoformat()
    n = 0
    for url, meta in vistos.items():
        if url in catalogo:
            continue
        catalogo[url] = {
            "nombre":          meta["nombre"],
            "categoria":       meta["categoria"],
            "protein_subtype": None,
            "first_seen":      hoy_str,
        }
        n += 1
    print(f"  [catálogo HSN] {n} URLs añadidas desde {len(archivos_periodo)} datasets (30 días)")


def _excluido(nombre: str) -> bool:
    n = nombre.lower().strip()
    return any(excl in n for excl in NOMBRES_EXCLUIR)


# ── helpers ──────────────────────────────────────────────────────────────────

def _extraer_config_variantes(html: str) -> dict | None:
    """
    JSON de variantes de la ficha: initConfigurableOptions('ID', {...}).
    Desde el 23 dic 2026 HSN no pinta el <select> de formatos, y este JSON es el
    único sitio con peso, precio y stock de cada variante. None si no está.
    """
    for m in re.finditer(r"initConfigurableOptions\(\s*'[^']*'\s*,\s*(?=\{)", html):
        try:
            config, _ = json.JSONDecoder().raw_decode(html, m.end())
        except ValueError:
            continue
        if config.get("attributes") and config.get("optionPrices"):
            return config
    return None


def _lista(valor) -> list:
    """PHP serializa las listas con huecos como dict ({"1": "25571"}): normaliza a lista."""
    return list(valor.values()) if isinstance(valor, dict) else list(valor or [])


def _opciones_config(config: dict, codigo: str) -> list[dict]:
    """Opciones de un atributo ('content_weight', 'content_size', 'flavour'), sin packs."""
    for attr in _lista(config.get("attributes")):
        if attr.get("code") == codigo:
            return [o for o in _lista(attr.get("options")) if not o.get("isPack")]
    return []


def _ids_con_stock(config: dict) -> set[str] | None:
    """IDs de variante a la venta. None si la ficha no informa del stock."""
    if "salable" not in config:
        return None
    return {
        str(pid)
        for por_opcion in _lista(config["salable"])
        for ids in _lista(por_opcion)
        for pid in _lista(ids)
    }


def _precio_variante(config: dict, pid: str) -> float | None:
    precio = (config["optionPrices"].get(str(pid)) or {}).get("finalPrice", {}).get("amount")
    return round(float(precio), 2) if precio else None


def _formato_desde_config(config: dict) -> dict:
    """
    Elige el formato de la ficha. Devuelve {peso_kg, precio, agotado, servings}.

    Polvo: el formato de menor €/kg, aunque esté agotado, para que el ID del producto
    (que lleva el peso) no cambie con el stock. Su precio sí es el del sabor más barato
    con stock, si queda alguno: HSN cobra distinto por sabor (Evobasic 2 kg: 37,14 € la
    fresa agotada, 39,99 € el chocolate disponible).
    Cápsulas: el nombre no lleva formato, así que se elige el de menor precio por toma
    con stock y se devuelven sus tomas.
    """
    stock = _ids_con_stock(config)
    peso_opts = _opciones_config(config, "content_weight")
    size_opts = _opciones_config(config, "content_size")
    todos = {str(p) for o in peso_opts + size_opts for p in _lista(o.get("products"))}
    agotado = bool(todos) and stock is not None and not (todos & stock)
    res = {"peso_kg": None, "precio": None, "agotado": agotado, "servings": None}

    def precio_opcion(opcion):
        ids = [str(p) for p in _lista(opcion.get("products"))]
        con_stock = [p for p in ids if stock is None or p in stock]
        precios = [x for x in (_precio_variante(config, p) for p in (con_stock or ids)) if x]
        return min(precios) if precios else None

    if peso_opts:
        # Las muestras (monodosis) solo cuentan si no hay otra cosa
        formatos = []
        for opcion in [o for o in peso_opts if not o.get("isSample")] or peso_opts:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*(kg|g)\b", opcion.get("label", ""), re.I)
            precio = precio_opcion(opcion)
            if m and precio:
                peso = float(m.group(1).replace(",", "."))
                formatos.append((round(peso / 1000 if m.group(2).lower() == "g" else peso, 3), precio))
        mejor = seleccionar_mejor_formato(formatos)
        if mejor:
            res["peso_kg"], res["precio"] = mejor
        return res

    info = config.get("additionalInfo") or {}
    candidatos = []
    for pid in todos:
        extra = info.get(pid) if isinstance(info, dict) else None
        m = re.search(r"(\d+)", (extra or {}).get("servs") or "")
        precio = _precio_variante(config, pid)
        if m and precio and int(m.group(1)) > 0 and (agotado or stock is None or pid in stock):
            candidatos.append((precio / int(m.group(1)), precio, int(m.group(1))))
    if candidatos:
        _, res["precio"], res["servings"] = min(candidatos)
    return res


def _sabores_desde_config(config: dict) -> list[str]:
    return [o["label"].strip().lower() for o in _opciones_config(config, "flavour") if o.get("label")]


def conservar_dato_anterior(productos: list[dict], anteriores: list[dict]) -> int:
    """
    Sustituye por su último dato bueno los productos cuya ficha no se pudo leer.

    Sin ficha solo queda el precio del listado, que es el "Desde" del bote más pequeño;
    con el nombre anterior (que lleva el peso grande) sale un €/kg imposible. El dato
    anterior conserva su fecha_scraping real. Pasados MAX_DIAS_CONSERVADO días, el producto
    se quita: sigue en el catálogo y vuelve en cuanto la ficha se pueda leer.
    Modifica la lista y devuelve cuántos ha sustituido.
    """
    from limpieza import extraer_peso_kg

    previos = {p["url"]: p for p in anteriores
               if p.get("tienda") == TIENDA and p.get("url") and p.get("precio_eur")
               and extraer_peso_kg(p.get("nombre", ""))}
    limite = (datetime.date.today() - datetime.timedelta(days=MAX_DIAS_CONSERVADO)).isoformat()
    resultado = []
    n = 0
    for prod in productos:
        ficha_leida = not prod.pop("_ficha_sin_leer", False)
        previo = previos.get(prod.get("url"))
        if ficha_leida or not previo:
            resultado.append(prod)
        elif (previo.get("fecha_scraping") or "") >= limite:
            resultado.append({**previo, "precio": str(previo["precio_eur"])})
            n += 1
        else:
            print(f"  ⚠️  HSN: {previo['nombre']} lleva más de {MAX_DIAS_CONSERVADO} días sin poder leerse, se quita")
    productos[:] = resultado
    return n


def _extraer_todas_opciones_select(soup: BeautifulSoup) -> list[tuple[float, str]]:
    """
    Extrae TODAS las opciones con peso del primer select de variantes HSN.
    Devuelve lista de (peso_kg, option_id) en el orden en que aparecen.
    """
    for sel in soup.find_all("select"):
        opciones = []
        for opt in sel.find_all("option"):
            texto = opt.get_text(strip=True)
            if not texto:
                continue
            m = re.search(r"(\d+[\.,]?\d*)\s*(kg|g)\b", texto, re.IGNORECASE)
            if m:
                val = float(m.group(1).replace(",", "."))
                unit = m.group(2).lower()
                if unit == "g":
                    val /= 1000
                peso_kg = round(val, 3)
                option_id = opt.get("value", "")
                opciones.append((peso_kg, option_id))
        if opciones:
            return opciones
    return []


def _extraer_peso_y_opcion_desde_select(soup: BeautifulSoup) -> tuple[float | None, str | None]:
    """Primera opción con peso del select (alias de compatibilidad)."""
    opciones = _extraer_todas_opciones_select(soup)
    return opciones[0] if opciones else (None, None)


def _extraer_precio_opcion_detalle(html: str, option_id: str) -> float | None:
    """
    Extrae el finalPrice del JSON optionPrices de Magento 2 para una opción concreta.
    Patrón: "OPTION_ID":{"baseOldPrice":...,"finalPrice":{"amount":X}...}

    Busca primero dentro del bloque "optionPrices" para evitar falsos positivos
    cuando el mismo option_id aparece antes en otros bloques JSON (p.ej.
    initProductAnalysis con PDFs de certificados). Si no localiza el bloque,
    usa el HTML completo como fallback.
    """
    if not option_id:
        return None
    # Localizar el bloque optionPrices y buscar solo dentro de él
    op_start = html.find('"optionPrices"')
    if op_start != -1:
        search_html = html[op_start:]
    else:
        search_html = html
    idx = search_html.find(f'"{option_id}":')
    if idx == -1:
        return None
    snippet = search_html[idx: idx + 400]
    m = re.search(r'"finalPrice"\s*:\s*\{"amount"\s*:\s*([0-9.]+)', snippet)
    if m:
        return round(float(m.group(1)), 2)
    return None


# Mantener el nombre anterior como alias para no romper código que lo llame directamente
def _extraer_peso_kg_desde_select(soup: BeautifulSoup) -> float | None:
    peso, _ = _extraer_peso_y_opcion_desde_select(soup)
    return peso


def _extraer_sabores_desde_select(soup: BeautifulSoup, nombre_producto: str) -> list[str]:
    """
    Extrae los sabores del select de variantes de HSN.
    Cada opción tiene formato "NOMBRE_PRODUCTO Xkg SABOR".
    Elimina el prefijo de nombre+peso para obtener solo el sabor.
    """
    nombre_norm = re.sub(r"\s+", " ", nombre_producto.strip().lower())
    for sel in soup.find_all("select"):
        opts = [o.get_text(strip=True) for o in sel.find_all("option") if o.get_text(strip=True)]
        if not opts or len(opts) < 2:
            continue
        # Verificar que las opciones tienen unidades de peso (son las correctas)
        if not any(re.search(r"\d+\s*(kg|g)\b", o, re.I) for o in opts):
            continue
        sabores = []
        for opt in opts:
            # Extraer la parte después del peso: "NOMBRE 2Kg SABOR" → "SABOR"
            m = re.search(r"\d+[\.,]?\d*\s*(?:kg|g)\s+(.+)", opt, re.IGNORECASE)
            if m:
                sabor = m.group(1).strip()
                if sabor and sabor not in sabores:
                    sabores.append(sabor)
        if sabores:
            return sabores
    return []


def _scrape_detalle(url: str, nombre: str) -> dict:
    """
    Visita la página de detalle de un producto HSN (con caché de 7 días) y extrae:
    - store_rating, store_rating_count, store_rating_url  (JSON-LD Product)
    - servings_per_container  (texto "Servicios: X")
    - serving_size_g          (texto "Tamaño de la dosis: ... (Xg)")
    - protein_per_serving_g   (tabla nutritionalTable, fila Proteínas, col por_servicio)
    - flavors_available       (select anónimo con peso+sabor)
    - sweetener_free          (nombre del producto)
    - peso_kg                 (select anónimo)

    Los campos no encontrados se omiten del dict devuelto (permanecen null en build.py).
    """
    html = get_cached("hsn", url)
    if html is None:
        r = hacer_peticion(url)
        if not r or r.status_code != 200:
            return {}
        html = r.text
        save_cache("hsn", url, html)

    soup = BeautifulSoup(html, "html.parser")
    enrichment: dict = {}

    # ── Rating e imagen desde JSON-LD ──────────────────────────────────────
    # HSN usa @type="Product" (antes) o @type=["ProductGroup","DietarySupplement"]
    # (desde nov 2026). Aceptar cualquier nodo del JSON-LD que tenga aggregateRating.
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            # Normalizar: si es lista, aplanar; si tiene @graph, iterar sobre él
            nodes = []
            if isinstance(data, list):
                nodes = data
            elif isinstance(data, dict):
                nodes = data.get("@graph", [data])
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                if "aggregateRating" not in node:
                    continue
                agg = node.get("aggregateRating", {})
                rv = agg.get("ratingValue")
                rc = agg.get("reviewCount")
                if rv:
                    enrichment["store_rating"] = round(float(rv), 2)
                if rc:
                    enrichment["store_rating_count"] = int(rc)
                    enrichment["store_rating_url"] = url
                img = node.get("image")
                if img:
                    img_url = img if isinstance(img, str) else (img[0] if img else None)
                    if img_url and "hsn_highlight" not in img_url:
                        enrichment["imagen_url"] = img_url
                break  # primer nodo con aggregateRating es suficiente
            if "store_rating_count" in enrichment:
                break  # ya tenemos rating, no seguir buscando en más scripts
        except Exception:
            pass

    # ── Imagen desde og:image como fallback ────────────────────────────────
    if "imagen_url" not in enrichment:
        og_img = soup.find("meta", property="og:image")
        if og_img:
            img_url = og_img.get("content", "")
            if img_url and "hsn_highlight" not in img_url:
                enrichment["imagen_url"] = img_url

    # ── Servings per container ("Servicios: 40") ────────────────────────────
    m = re.search(r"Servicios:\s*(\d+)", html)
    if m:
        enrichment["servings_per_container"] = int(m.group(1))

    # ── Serving size ("Tamaño de la dosis: 2 dosificadores de 50ml (50g)") ──
    m = re.search(r"Tama[ñn]o de la dosis[^(]*\((\d+(?:[.,]\d+)?)g\)", html, re.IGNORECASE)
    if m:
        enrichment["serving_size_g"] = float(m.group(1).replace(",", "."))

    # ── Protein per serving desde div.nutritionalTable ──────────────────────
    # La página es ~2.4 MB, lo que hace que BS4 pierda texto en tablas internas.
    # Usamos regex directamente en el HTML crudo para mayor fiabilidad.
    # Estrategia: encontrar el nutritionalTable más cercano al texto "Servicios:"
    # (que identifica la sección del producto), luego extraer la fila Proteínas.
    serv_pos = html.find("Servicios:")
    if serv_pos == -1:
        serv_pos = 0
    nt_pos = html.find("nutritionalTable", max(0, serv_pos - 200))
    if nt_pos != -1:
        nt_section = html[nt_pos : nt_pos + 10000]
        # Patrón: "Proteínas" (label) → td con x-show=por_servicio → valor Xg
        m2 = re.search(
            r"Prote[íi]nas.*?por_servicio['\"].*?>\s*([\d,]+)\s*g\s*<",
            nt_section,
            re.DOTALL | re.IGNORECASE,
        )
        if m2:
            enrichment["protein_per_serving_g"] = float(m2.group(1).replace(",", "."))

    # ── Flavors desde select anónimo ────────────────────────────────────────
    config = _extraer_config_variantes(html)
    sabores = _sabores_desde_config(config) if config else _extraer_sabores_desde_select(soup, nombre)
    if sabores:
        enrichment["flavors_available"] = sabores

    # ── Sweetener-free: detectado desde el nombre del producto ──────────────
    # (más fiable que buscar texto en toda la página, que incluye nav/links)
    enrichment["sweetener_free"] = bool(
        re.search(r"sin edulcorantes", nombre, re.IGNORECASE)
    )

    return enrichment


def _es_agotado(html: str, opciones: list[tuple[float, str]]) -> bool:
    """
    Determina si un producto está agotado mirando isSalable por opción en el JSON.
    Solo devuelve True si TODAS las opciones no-pack tienen "isSalable":false.
    Si no se puede determinar (ninguna opción encontrada en el JSON), devuelve False.
    """
    if not opciones:
        return False

    total_no_pack = 0
    no_vendibles = 0

    for _peso_kg, option_id in opciones:
        if not option_id:
            continue
        needle = f'"id":"{option_id}"'
        idx = html.find(needle)
        if idx == -1:
            continue

        # Localizar la llave de apertura { de este objeto JSON
        start = html.rfind('{', max(0, idx - 5), idx)
        if start == -1:
            start = idx

        # Encontrar la llave de cierre } contando profundidad de llaves
        depth = 0
        end = min(len(html), start + 600)
        for i in range(start, end):
            c = html[i]
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        fragmento = html[start:end]

        if '"isPack":true' in fragmento:
            continue  # opciones de pack no cuentan
        total_no_pack += 1
        if '"isSalable":false' in fragmento:
            no_vendibles += 1

    if total_no_pack == 0:
        return False  # no se pudo determinar → no agotado por defecto
    return no_vendibles == total_no_pack


def _obtener_precio_peso_fresco(url: str) -> tuple[float | None, float | None, bool, int | None]:
    """
    Hace SIEMPRE una petición fresca a la ficha de detalle de HSN.
    Devuelve (peso_kg, precio_eur, agotado, tomas). tomas solo viene en cápsulas.
    Lee el JSON de variantes; el <select> queda como reserva por si HSN lo recupera.

    agotado=True cuando TODAS las opciones no-pack tienen isSalable:false.

    Actualiza la caché con el HTML descargado para que _scrape_detalle() lo
    reutilice sin petición adicional.

    Si ningún formato tiene precio confirmado en optionPrices, devuelve
    (peso del primer formato, None, agotado) y el €/kg quedará como None.
    """
    r = hacer_peticion(url)
    if not r or r.status_code != 200:
        return None, None, False, None
    html = r.text
    save_cache("hsn", url, html)

    config = _extraer_config_variantes(html)
    if config:
        f = _formato_desde_config(config)
        return f["peso_kg"], f["precio"], f["agotado"], f["servings"]

    soup = BeautifulSoup(html, "html.parser")
    opciones = _extraer_todas_opciones_select(soup)
    agotado = _es_agotado(html, opciones)
    if not opciones:
        return None, None, agotado, None

    # Buscar precio para cada opción y quedarse con la de mejor €/kg
    formatos_con_precio = []
    for peso_kg, option_id in opciones:
        precio = _extraer_precio_opcion_detalle(html, option_id)
        if precio:
            formatos_con_precio.append((peso_kg, precio))

    if not formatos_con_precio:
        # Sin precio confirmado para ningún formato: fallback al primer formato
        return opciones[0][0], None, agotado, None

    peso, precio = seleccionar_mejor_formato(formatos_con_precio)
    return peso, precio, agotado, None


def _talla_str(peso_kg: float) -> str:
    """0.5 → '500g',  1.0 → '1kg',  2.27 → '2.27kg'"""
    if peso_kg < 1:
        return f"{round(peso_kg * 1000)}g"
    return f"{peso_kg:g}kg"


# ── Scraper principal ─────────────────────────────────────────────────────────

def scrape(debug: bool = False) -> list[dict]:
    print(f"\n{'='*50}")
    print(f"  Scraping: {TIENDA}")
    print(f"{'='*50}")

    productos_raw: list[dict] = []

    # ── Paso 1: listados de categoría (requests + BeautifulSoup) ─────────────
    for cat in CATEGORIAS:
        print(f"\n  Categoria: {cat['nombre']}")
        url_actual = cat["url"]
        pagina = 1

        while url_actual:
            print(f"  Página {pagina}: {url_actual}")
            r = hacer_peticion(url_actual)
            if not r:
                print("  Sin respuesta, abortando esta categoría")
                break

            soup = BeautifulSoup(r.text, "html.parser")
            items = soup.select("form.product-item")

            if not items:
                print("  Sin productos en esta página")
                break

            nuevos = 0
            for item in items:
                link = item.select_one("a.product-item-link")
                if not link:
                    continue
                nombre = link.get_text(strip=True)
                url_prod = link.get("href", "")
                if not nombre or not url_prod:
                    continue
                if _excluido(nombre):
                    continue

                # Precio: HSN muestra precio especial en span.special-price .price
                precio_el = (
                    item.select_one("span.special-price .price")
                    or item.select_one('[data-price-type="finalPrice"] .price')
                    or item.select_one(".price-final_price .price")
                    or item.select_one("span.price")
                )
                precio = precio_el.get_text(strip=True) if precio_el else "N/A"

                # Imagen: primer <img> dentro del form (no usa clase fija)
                img = item.find("img")
                imagen_url = None
                if img:
                    src = img.get("data-src") or img.get("src") or ""
                    if src.startswith("http") and "hsn_highlight.svg" not in src:
                        imagen_url = src

                productos_raw.append({
                    "nombre":          nombre,
                    "precio":          precio,
                    "categoria":       cat["nombre"],
                    "url":             url_prod,
                    "imagen_url":      imagen_url,
                    "protein_subtype": cat.get("protein_subtype"),
                })
                nuevos += 1

            print(f"  +{nuevos} productos (acumulado: {len(productos_raw)})")

            if debug:
                break

            # Paginación: <a rel="next"> (Magento2 usa ?p=2)
            next_link = soup.select_one("a[rel='next']")
            url_actual = next_link.get("href") if next_link else None
            pagina += 1
            if url_actual:
                time.sleep(DELAY)

        time.sleep(DELAY)

    if debug:
        print(f"\n  [DEBUG] {len(productos_raw)} productos encontrados en listados")
        return []

    # ── Catálogo persistente: incluir productos conocidos aunque desaparezcan del listado ──
    catalogo = _cargar_catalogo_hsn()
    hoy = datetime.date.today().isoformat()

    if not catalogo:
        _seed_catalogo_desde_datasets(catalogo)

    # Registrar en el catálogo todas las URLs del listado actual
    urls_en_listado = {p["url"] for p in productos_raw}
    for p in productos_raw:
        if p["url"] not in catalogo:
            catalogo[p["url"]] = {
                "nombre":          p["nombre"],
                "categoria":       p["categoria"],
                "protein_subtype": p.get("protein_subtype"),
                "first_seen":      hoy,
            }

    # Para URLs del catálogo que no aparecen hoy en el listado: verificar si siguen vivas
    urls_a_retirar = []
    catalog_recuperados = 0
    for url_cat, meta in catalogo.items():
        if url_cat in urls_en_listado:
            continue
        time.sleep(DELAY)
        try:
            r = requests.get(url_cat, headers=HEADERS, timeout=15)
        except Exception as e:
            print(f"  [catálogo HSN] Error al verificar {url_cat}: {e}")
            continue
        if r.status_code == 404:
            print(f"  [catálogo HSN] 404 — eliminando: {meta.get('nombre', url_cat)[:60]}")
            urls_a_retirar.append(url_cat)
            continue
        # Redirección a URL distinta = producto descatalogado (redirige a categoría u otro)
        url_final = r.url.rstrip("/")
        if r.history and url_final != url_cat.rstrip("/"):
            print(f"  [catálogo HSN] Redirección → eliminando: {meta.get('nombre', url_cat)[:60]}")
            urls_a_retirar.append(url_cat)
            continue
        if r.status_code != 200:
            print(f"  [catálogo HSN] HTTP {r.status_code} — manteniendo en catálogo: {url_cat}")
            continue
        # 200 sin redirección: añadir a productos_raw para que el Paso 2 lo procese
        print(f"  [catálogo HSN] Recuperado: {meta.get('nombre', url_cat)[:60]}")
        productos_raw.append({
            "nombre":          meta["nombre"],
            "precio":          "N/A",
            "categoria":       meta["categoria"],
            "url":             url_cat,
            "imagen_url":      None,
            "protein_subtype": meta.get("protein_subtype"),
            "_from_catalog":   True,
        })
        catalog_recuperados += 1

    if catalog_recuperados:
        print(f"  Catálogo HSN: {catalog_recuperados} producto(s) recuperado(s) (no en listado hoy)")
    if urls_a_retirar:
        for url in urls_a_retirar:
            del catalogo[url]
        print(f"  Catálogo HSN: {len(urls_a_retirar)} URL(s) retirada(s) (404)")

    _guardar_catalogo_hsn(catalogo)

    # ── Paso 2: páginas de detalle (precio fresco + enriquecimiento cacheado) ──
    # _obtener_precio_peso_fresco() hace SIEMPRE una petición a HSN y guarda
    # el HTML en caché. _scrape_detalle() lee inmediatamente esa caché fresca.
    # → 1 petición de red por producto (nunca 0, nunca 2).
    print(f"\n  Obteniendo precios frescos y enriqueciendo {len(productos_raw)} productos...")
    productos: list[dict] = []
    stats = {"ok": 0, "sin_precio_opcion": 0, "errors": 0, "agotados": 0}

    for i, d in enumerate(productos_raw):
        peso_kg, precio_confirmado, agotado_hsn, tomas = _obtener_precio_peso_fresco(d["url"])
        if peso_kg is None and precio_confirmado is None and not agotado_hsn:
            stats["errors"] += 1
        elif precio_confirmado is None:
            stats["sin_precio_opcion"] += 1
        else:
            stats["ok"] += 1
        if agotado_hsn:
            stats["agotados"] += 1

        # Enriquecimiento desde la caché recién actualizada (sin petición extra)
        enrichment = _scrape_detalle(d["url"], d["nombre"])
        if tomas:
            enrichment["servings_per_container"] = tomas

        # Nombre: reflejar siempre el formato del que sale el precio.
        # Excepción: producto del catálogo + agotado → el nombre (con peso) viene
        # del catálogo y es correcto; no sobreescribir con el formato de la ficha.
        nombre_final = d["nombre"]
        if peso_kg and not (d.get("_from_catalog") and agotado_hsn):
            m_peso = re.search(r"(\d+[\.,]?\d*)\s*(kg|g)\b", nombre_final, re.I)
            if not m_peso:
                nombre_final = f"{nombre_final} {_talla_str(peso_kg)}"
            else:
                val = float(m_peso.group(1).replace(",", "."))
                unit = m_peso.group(2).lower()
                peso_en_nombre = val / 1000 if unit == "g" else val
                if abs(peso_en_nombre - peso_kg) > 0.001:
                    # El nombre lleva el peso de otro formato: reemplazar con el seleccionado
                    nombre_final = re.sub(
                        r"\s*\d+[\.,]?\d*\s*(?:kg|g)\b",
                        f" {_talla_str(peso_kg)}",
                        nombre_final,
                        count=1,
                        flags=re.IGNORECASE,
                    ).strip()

        # Precio: usar el de la opción concreta (confirmado) o el de lista como fallback
        precio_final = str(precio_confirmado) if precio_confirmado else d["precio"]

        listing_img = d.get("imagen_url")   # None si era hsn_highlight (ya filtrado)
        prod = producto_base(
            nombre_final,
            precio_final,
            "",           # marca: matching.py la extrae
            d["categoria"],
            TIENDA,
            d["url"],
            listing_img,
        )
        prod.update(enrichment)
        # La imagen del listado tiene prioridad sobre la del detalle cuando es válida
        if listing_img:
            prod["imagen_url"] = listing_img

        # Subtipo de proteína (solo para categorías de proteínas de HSN)
        if d.get("protein_subtype"):
            prod["protein_subtype"] = d["protein_subtype"]

        # Si el peso se conoce pero el precio no está confirmado para ese formato,
        # marcar para que matching.py no calcule €/kg con precio/peso inconsistentes.
        if peso_kg and not precio_confirmado:
            prod["_precio_sin_confirmar"] = True

        if agotado_hsn:
            prod["agotado"] = True

        if precio_confirmado is None and not agotado_hsn:
            prod["_ficha_sin_leer"] = True

        productos.append(prod)

        if (i + 1) % 10 == 0:
            print(f"  ... {i+1}/{len(productos_raw)} "
                  f"(ok:{stats['ok']} / sin_precio_opcion:{stats['sin_precio_opcion']} / err:{stats['errors']})")
        time.sleep(1)

    print(f"\n  Total HSN: {len(productos)} productos")
    print(f"  Detalle: {stats['ok']} precio confirmado, "
          f"{stats['agotados']} agotados, "
          f"{stats['sin_precio_opcion']} sin precio de opción (€/kg=None), "
          f"{stats['errors']} errores")

    # Lo normal es confirmar el precio de más del 80 %. Por debajo de la mitad, HSN ha
    # cambiado la ficha: mejor los precios del último scrape bueno (fallback de tienda en
    # scraper.py, con error en CHECK SCRAPE) que publicar los "Desde" del listado.
    if stats["ok"] < len(productos) * MIN_PRECIOS_CONFIRMADOS:
        print(f"  ❌ HSN: solo {stats['ok']} de {len(productos)} precios confirmados. "
              "Se descarta el scrape de hoy.")
        return []
    return productos
