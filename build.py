"""
build.py — Generador del sitio web estático para StackFit
======================================================================

Lee el dataset más reciente de datasets/, convierte al schema web,
y genera HTML estático en docs/ listo para publicar en GitHub Pages.

Uso:
    python build.py

Salida:
    data/products.json          (schema web multi-tienda)
    docs/index.html             (home)
    docs/proteina-whey/index.html
    docs/creatina/index.html
    docs/bcaa/index.html
    docs/pre-entreno/index.html
    docs/sitemap.xml
    docs/robots.txt
    docs/.nojekyll
"""

import base64
import json
import math
import os
import re
import subprocess
import sys
import glob
import html as html_mod
from datetime import datetime, timedelta
from itertools import combinations
from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup
from build_additions import compute_spark_data
from scrapers.base import TIENDAS_RETIRADAS, scrape_descartado, url_canonica
from checks import TIENDAS_SOLO_AVISO, run_all_checks
import black_friday as bf_mod
import minimos as minimos_mod
from precios_verificados import es_precio_verificado, producto_verificado

# Forzar UTF-8 en stdout (necesario en Windows con cp1252)
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

# ============================================================
# CONFIGURACIÓN — cambia SITE_URL cuando tengas dominio
# ============================================================

SITE_URL    = "https://stackfit.es"
SITE_NAME   = "StackFit"
DATASETS_DIR = "datasets"
DATA_DIR     = "data"
DOCS_DIR     = "docs"
TEMPLATES_DIR = "templates"
ENABLE_ALERTAS = False

# Páginas de producto con noindex y fuera del sitemap (dic 2026): Google rastreó
# las ~80 de noviembre y no indexó ninguna, y el 15 nov hundió todo el sitio.
# Se quitan del índice para que no pesen en la valoración del sitio. Para
# volver a indexarlas, poner a False.
PRODUCTO_NOINDEX = True

# Página /ofertas/ y canal de avisos de mínimos reales (ver minimos.py y avisos_telegram.py).
# TELEGRAM_CANAL_URL vacío = la web no enlaza a ningún canal. Formato: "https://t.me/nombre_del_canal".
OFERTAS_SLUG = "ofertas"

# Rutas de las páginas "tienda vs tienda" generadas en este build (sitemap y enlaces)
PAGINAS_VS_TIENDAS: list[str] = []

# Productos en mínimo real hoy; lo usa el aviso de ofertas que sale en todas las páginas
N_MINIMOS_HOY = 0

# Página /black-friday/ (black_friday.py): rebajas reales de hoy en tiendas afiliadas y
# si la página sigue abierta (hasta una semana después de Cyber Monday)
BF_SLUG = "black-friday"
N_REBAJAS_BF = 0
BF_ABIERTA = False

# Códigos de descuento de los programas de afiliación (data/codigos_descuento.json).
# Solo códigos dados por el programa (las condiciones de Awin prohíben otros) y con fecha
# de fin visible: enseñar un código caducado puede suponer la expulsión del programa.
CODIGOS_ACTIVOS: dict[str, dict] = {}
TELEGRAM_CANAL_URL = "https://t.me/stackfit"

# ============================================================
# CONFIGURACIÓN DE CATEGORÍAS
# ============================================================

CATEGORIA_CONFIG = {
    "Proteínas Whey": {
        "slug":     "proteina-whey",
        "display":  "Proteína Whey",
        "icono":    "🥛",
        "icon_svg": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4h12l-1.5 4H7.5L6 4z"/><path d="M7.5 8c0 0-.5 2-.5 5s.5 5 .5 5h9s.5-2 .5-5-.5-5-.5-5"/><path d="M9 13h6"/></svg>',
        "keywords":  "mejor precio proteína whey España, comprar whey barato, "
                     "proteína whey oferta España, whey protein precio",
        "h1":    "Mejor Precio Proteína Whey España",
        "seo_title_tpl": "Mejor proteína whey calidad-precio {anio}: comparador por €/kg",
        "h1_seo_tpl":    "Mejor proteína whey calidad-precio {anio}: comparador por €/kg",
        "intro": "Comparativa actualizada de proteínas whey (suero de leche) disponibles en tiendas españolas. "
                 "Ordenado por precio/kg para que siempre pagues lo justo, sin importar el tamaño del bote.",
        "guia_titulo": "Cómo elegir la mejor proteína whey por precio/kg",
        "guia_texto": (
            "La proteína whey o suero de leche es el suplemento más popular en el mundo del fitness: "
            "tiene un perfil de aminoácidos completo, se digiere rápido y es muy efectiva para la "
            "recuperación muscular. Pero en el mercado español hay decenas de marcas y formatos, y "
            "los precios varían enormemente.\n\n"
            "¿Concentrada, aislada o hidrolizada? La whey concentrada (WPC) tiene entre un 70-80% de "
            "proteína y es la más económica. La aislada (WPI) supera el 90% de proteína, tiene menos "
            "lactosa y grasa, y es mejor opción si tienes intolerancia a la lactosa. La hidrolizada es "
            "la más cara y se digiere más rápido, aunque las diferencias prácticas son mínimas para la "
            "mayoría de usuarios.\n\n"
            "Cómo leer el precio/kg: comparar por precio de bote es un error habitual. Un bote de 2 kg "
            "a 45 € puede parecer caro frente a uno de 1 kg a 20 €, pero al normalizarlo el primero "
            "sale a 22,50 €/kg y el segundo a 20 €/kg. Además, fíjate en los gramos de proteína por "
            "servicio: no es lo mismo 20 g que 25 g por cacito. Lo ideal es buscar mínimo 20 g de "
            "proteína por servicio y un precio inferior a 20 €/kg.\n\n"
            "¿Cuánto tomar? La evidencia científica sugiere entre 1,6 y 2,2 g de proteína por kilo de "
            "peso corporal al día. La whey es un complemento a tu dieta, no un sustituto. Un batido "
            "post-entreno de 25-30 g es suficiente para la mayoría.\n\n"
            "Qué evitar: productos con mucho azúcar añadido, aminoácidos spike (glicina o taurina "
            "inflando el contenido proteico), o marcas que no publican la composición completa por servicio."
        ),
        "como_comparamos": (
            "Actualizamos los precios varias veces por semana extrayendo datos directamente de las webs de "
            "HSN, MyProtein, Nutritienda e Hivital. Calculamos el precio por kilogramo para que "
            "puedas comparar botes de distintos tamaños de forma justa y encontrar siempre la mejor oferta."
        ),
        "faq": [
            {
                "q": "¿Es mejor la whey aislada que la concentrada?",
                "a": (
                    "Depende de tu objetivo. Si tienes intolerancia a la lactosa o buscas menos calorías, "
                    "la aislada es mejor opción. Para la mayoría, la concentrada ofrece mejor relación "
                    "calidad-precio."
                ),
            },
            {
                "q": "¿Puedo tomar whey si no hago ejercicio?",
                "a": (
                    "Sí, es simplemente proteína de alimento. Pero si no entrenas, mejor obtenerla de "
                    "fuentes naturales como huevos, pollo o legumbres."
                ),
            },
            {
                "q": "¿Cuánto tiempo dura un kilo de whey?",
                "a": "Con un servicio diario de 30 g, aproximadamente 33 días.",
            },
        ],
    },
    "Proteína Vegana": {
        "slug":        "proteina-vegana",
        "source_slug": "proteina-whey",   # productos vienen de proteina-whey filtrados por subcategoria
        "subcategoria": "vegana",
        "display":  "Proteína Vegana",
        "icono":    "🌱",
        "icon_svg": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 22c0 0 4-2 8-8s4-8 4-8"/><path d="M22 2s-4 2-8 8-4 8-4 8"/><path d="M12 12c0 0-2-4-2-8"/></svg>',
        "keywords":  "mejor precio proteína vegana España, proteína vegetal barata, "
                     "proteína guisante precio, proteína arroz España",
        "h1":    "Mejor Precio Proteína Vegana España",
        "seo_title_tpl": "Mejor proteína vegana {anio}: comparador por €/kg",
        "h1_seo_tpl":    "Mejor proteína vegana {anio}: comparador por €/kg",
        "intro": "Comparativa de proteínas vegetales disponibles en tiendas españolas. "
                 "Soja, guisante, arroz, cáñamo y mezclas veganas, ordenadas por €/kg.",
        "guia_titulo": "Cómo elegir proteína vegana: fuentes y precio por kg",
        "guia_texto": (
            "Las proteínas vegetales han mejorado mucho en los últimos años: perfiles de "
            "aminoácidos más completos, mejor palatabilidad y precios cada vez más competitivos. "
            "Pero no todas las fuentes son iguales.\n\n"
            "¿Soja, guisante o arroz? La proteína de soja es la más completa nutricionalmente "
            "(perfil de aminoácidos similar a la whey), pero puede dar problemas digestivos a "
            "algunas personas. La de guisante tiene un buen contenido en leucina y se tolera muy "
            "bien. La de arroz es más incompleta en aminoácidos (baja en lisina), por lo que "
            "es mejor combinarla con legumbres o guisante.\n\n"
            "Las mezclas veganas combinan varias fuentes para cubrir las deficiencias de cada una. "
            "Suelen costar un poco más, pero ofrecen un perfil más equilibrado.\n\n"
            "¿Es igual de efectiva que la whey? Para el aumento de masa muscular, la evidencia "
            "reciente muestra resultados similares cuando se igualan las dosis de leucina y proteína "
            "total. La clave está en tomar suficiente cantidad, no en la fuente.\n\n"
            "Cómo comparar por €/kg: las proteínas veganas suelen costar algo más que la whey "
            "concentrada por kilo, pero menos que la whey aislada. Compara siempre los gramos de "
            "proteína por servicio — algunas mezclas veganas tienen solo un 60-70% de proteína "
            "frente al 80-90% de la soja aislada."
        ),
        "como_comparamos": (
            "Comparamos proteínas veganas de soja, guisante, arroz, cáñamo y mezclas de HSN, "
            "MyProtein, Nutritienda e Hivital. Precio/kg actualizado varias veces por semana."
        ),
        "faq": [
            {
                "q": "¿La proteína vegana es igual de buena que la whey?",
                "a": (
                    "Para ganar músculo, sí, si se toma la dosis adecuada. La clave es consumir "
                    "suficiente leucina y proteína total al día. Las mezclas veganas (guisante + "
                    "arroz, por ejemplo) tienen un perfil de aminoácidos muy similar al de la whey."
                ),
            },
            {
                "q": "¿Qué fuente vegetal de proteína es mejor?",
                "a": (
                    "La soja aislada tiene el mejor perfil de aminoácidos de las proteínas veganas. "
                    "El guisante es buena alternativa si hay sensibilidad a la soja. Las mezclas "
                    "(guisante + arroz, o multi-fuente) cubren las deficiencias de cada fuente individual."
                ),
            },
            {
                "q": "¿Soja o guisante: cuál elegir?",
                "a": (
                    "Depende: si no tienes problema con la soja, la soja aislada ofrece mejor "
                    "perfil de aminoácidos y suele ser más barata. El guisante se digiere mejor "
                    "y no tiene fitoestrógenos, por lo que es la opción preferida de muchos "
                    "deportistas que quieren evitar la soja."
                ),
            },
        ],
    },
    "Creatina": {
        "slug":     "creatina",
        "display":  "Creatina",
        "icono":    "⚡",
        "icon_svg": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="7" y="3" width="10" height="18" rx="2"/><path d="M7 8h10"/><path d="M7 16h10"/><path d="M10 11.5h4"/></svg>',
        "keywords":  "mejor precio creatina España, comprar creatina barata, "
                     "creatina monohidrato oferta, creatina precio España",
        "h1":    "Mejor Precio Creatina España",
        "seo_title_tpl": "Mejor creatina calidad-precio {anio}: Creapure vs 200 mesh",
        "h1_seo_tpl":    "Mejor creatina calidad-precio {anio}: Creapure vs 200 mesh",
        "intro": "Comparativa de creatina en tiendas españolas. "
                 "La creatina monohidrato es el suplemento más estudiado — aquí encuentras la opción más económica.",
        "guia_titulo": "Cómo elegir creatina: guía de compra por precio/kg",
        "guia_texto": (
            "La creatina monohidrato es el suplemento con más evidencia científica detrás después de "
            "la cafeína. Aumenta la fuerza, mejora el rendimiento en ejercicios de alta intensidad y "
            "favorece la recuperación. Y lo mejor: es barata.\n\n"
            "¿Qué tipo de creatina comprar? Olvida el marketing: la creatina monohidrato es la forma "
            "más estudiada y efectiva. Las variantes como creatina HCL, Kre-Alkalyn o etil éster no "
            "han demostrado ser superiores en ningún estudio serio, y cuestan el doble o más.\n\n"
            "Cómo leer el precio/kg: la creatina monohidrato de calidad debería costar entre 15 € y "
            "30 €/kg. Si ves algo más caro sin justificación, estás pagando por marketing. Busca "
            "productos con sello Creapure si quieres garantía de pureza alemana, aunque encarece "
            "el precio.\n\n"
            "Protocolo de uso: no hace falta fase de carga. 3-5 g diarios son suficientes. Tómala "
            "siempre a la misma hora, preferiblemente con carbohidratos o proteína para mejorar la "
            "absorción. Los efectos se notan tras 2-4 semanas de uso continuado.\n\n"
            "Mitos frecuentes: la creatina no daña los riñones en personas sanas, no causa calvicie "
            "y no es un esteroide. Es uno de los suplementos más seguros y estudiados del mercado."
        ),
        "guia_extra_html": (
            "<h2 class=\"guide-title\">¿Creapure o creatina monohidrato normal?</h2>"
            "<p class=\"guide-text\">Creapure es simplemente creatina monohidrato fabricada en Alemania por AlzChem, con un nivel de pureza del 99,99% certificado. No es un tipo distinto de creatina, es el mismo compuesto con garantía de origen.</p>"
            "<p class=\"guide-text\">¿Vale la pena pagar más? Depende del precio. En stackfit puedes comparar en tiempo real lo que cuesta cada opción: si la diferencia es menos de 5-8 €/kg, Creapure es una buena elección. Si la diferencia supera los 10-15 €/kg, el monohidrato genérico de calidad funciona igual de bien.</p>"
            "<p class=\"guide-text\">Lo que sí tiene sentido evitar son marcas sin certificación de terceros ni información de origen. Ahí sí puede haber diferencias reales de pureza.</p>"
        ),
        "como_comparamos": (
            "Comparamos precios de creatina monohidrato, Creapure y otras formas en HSN, MyProtein, "
            "Nutritienda e Hivital. El precio/kg es especialmente útil aquí porque los formatos varían "
            "mucho: desde sobres de 300 g hasta botes de 1 kg o más."
        ),
        "faq": [
            {
                "q": "¿Hay que hacer fase de carga con creatina?",
                "a": (
                    "No es necesaria. Con 3-5 g diarios llegas al mismo nivel en 3-4 semanas. La carga "
                    "(20 g/día durante 5 días) solo acelera la saturación inicial."
                ),
            },
            {
                "q": "¿Cuándo es mejor tomar la creatina?",
                "a": "El momento importa poco. Lo relevante es la consistencia diaria.",
            },
            {
                "q": "¿La creatina micronizada es mejor que la normal?",
                "a": "Se disuelve mejor en agua, pero el efecto en rendimiento es idéntico a la monohidrato estándar.",
            },
        ],
    },
    "BCAA": {
        "slug":     "bcaa",
        "display":  "BCAA",
        "icono":    "💊",
        "icon_svg": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="9" width="18" height="6" rx="3"/><line x1="12" y1="9" x2="12" y2="15"/></svg>',
        "keywords":  "mejor precio BCAA España, comprar BCAA barato, "
                     "aminoácidos ramificados precio, BCAA oferta España",
        "h1":    "Mejor Precio BCAA España",
        "seo_title_tpl": "Mejores BCAA del mercado {anio}: ranking calidad-precio",
        "h1_seo_tpl":    "Mejores BCAA del mercado {anio}: ranking calidad-precio",
        "intro": "Comparativa de BCAA (aminoácidos ramificados) disponibles en tiendas españolas. "
                 "Ordenado por precio/kg, comparando tanto polvo como cápsulas.",
        "guia_titulo": "Guía de compra de BCAA: cuándo valen la pena y cómo comparar por €/kg",
        "guia_texto": (
            "Los BCAA (aminoácidos de cadena ramificada: leucina, isoleucina y valina) son quizás el "
            "suplemento más sobrevendido del mercado fitness. Antes de comprarlos, conviene entender "
            "cuándo tienen sentido y cuándo no.\n\n"
            "¿Los necesitas realmente? Si ya consumes suficiente proteína al día (1,6-2,2 g/kg), "
            "probablemente no. La whey ya contiene BCAA en abundancia. Los BCAA tienen más sentido "
            "si entrenas en ayunas, sigues una dieta vegana con proteína limitada, o buscas reducir "
            "el catabolismo en déficit calórico severo.\n\n"
            "Ratio 2:1:1 vs 4:1:1 vs 8:1:1: el ratio indica la proporción de leucina respecto a "
            "isoleucina y valina. La leucina es el aminoácido más anabólico, pero subir el ratio no "
            "siempre mejora resultados. El 2:1:1 es el más estudiado y el más equilibrado.\n\n"
            "Precio/kg y dosis: una dosis típica son 5-10 g por toma. Al comparar por €/kg, productos "
            "similares pueden variar entre 20 € y 60 €/kg. No tiene sentido pagar el triple por el "
            "mismo compuesto. Mira la cantidad de leucina por servicio: busca al menos 2,5 g.\n\n"
            "Sabores y formatos: los BCAA en polvo con sabor son cómodos para tomar durante el "
            "entrenamiento. Los sin sabor son más versátiles pero algunos tienen un gusto amargo pronunciado."
        ),
        "como_comparamos": (
            "Comparamos BCAA en polvo y cápsulas de distintas ratios (2:1:1, 4:1:1, 8:1:1) en HSN, MyProtein, "
            "Nutritienda e Hivital. El precio/kg permite comparar formatos muy distintos de forma justa."
        ),
        "faq": [
            {
                "q": "¿BCAA o proteína whey, cuál es mejor?",
                "a": (
                    "Si tienes que elegir uno, elige whey. Tiene mejor perfil completo de aminoácidos "
                    "y mayor evidencia de resultados."
                ),
            },
            {
                "q": "¿Se pueden tomar los BCAA con el estómago vacío?",
                "a": (
                    "Sí, de hecho ese es uno de sus usos principales: antes del entreno en ayunas para "
                    "reducir el catabolismo muscular."
                ),
            },
            {
                "q": "¿Los BCAA tienen calorías?",
                "a": (
                    "Sí, aproximadamente 4 kcal/g, igual que cualquier proteína. No son un suplemento "
                    "libre de calorías."
                ),
            },
        ],
    },
    "Pre-Entreno": {
        "slug":     "pre-entreno",
        "display":  "Pre-Entreno",
        "icono":    "🔥",
        "icon_svg": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2L4.5 13.5H11L10 22L19.5 10.5H13L13 2z"/></svg>',
        "keywords":  "mejor precio pre-entreno España, comprar pre-workout barato, "
                     "pre-entreno oferta España, mejor pre-workout precio",
        "h1":    "Mejor Precio Pre-Entreno España",
        "seo_title_tpl": "Mejores pre-entrenos {anio}: ranking calidad-precio",
        "h1_seo_tpl":    "Mejores pre-entrenos {anio}: ranking calidad-precio",
        "intro": "Comparativa de pre-entrenos disponibles en tiendas españolas. "
                 "Ordenado por precio/kg para que compares con criterio.",
        "guia_titulo": "Cómo elegir un pre-entreno: ingredientes que funcionan y precio real por toma",
        "guia_texto": (
            "Los pre-entrenos son la categoría más heterogénea del mercado de suplementos. Pueden "
            "contener desde cafeína y beta-alanina hasta nootrópicos, adaptógenos o estimulantes de "
            "dudosa legalidad. Saber leer una etiqueta es clave antes de comprar.\n\n"
            "Ingredientes que funcionan de verdad: cafeína (150-300 mg por dosis), beta-alanina "
            "(3,2 g), citrulina malato (6-8 g), creatina monohidrato (3-5 g) y arginina. Estos son "
            "los compuestos con evidencia sólida para mejorar rendimiento, fuerza y resistencia.\n\n"
            "Red flags en la etiqueta: proprietary blends (mezclas propietarias sin desglosar "
            "cantidades), dosis de cafeína superiores a 400 mg, ingredientes como DMAA o DMHA "
            "(ilegales en Europa), o listas de 30 ingredientes sin especificar cuánto hay de cada uno.\n\n"
            "Cómo comparar por precio/kg: los pre-entrenos varían mucho en dosis por servicio (de "
            "8 g a 25 g). Un producto a 40 €/kg con 20 g por servicio te da 50 tomas. Otro a 30 €/kg "
            "con 10 g por servicio te da 100 tomas pero con la mitad de activos. Fíjate siempre en el "
            "precio por toma y los miligramos de ingredientes activos.\n\n"
            "Tolerancia y ciclado: la cafeína genera tolerancia rápidamente. Si usas pre-entreno a "
            "diario, cada 6-8 semanas conviene hacer una pausa de 1-2 semanas para resetear la "
            "sensibilidad. Evita tomarlo después de las 17:00 si eres sensible a la cafeína."
        ),
        "como_comparamos": (
            "Comparamos pre-entrenos de HSN, MyProtein y Nutritienda ordenados por precio/kg. "
            "Ten en cuenta que los pre-entrenos varían mucho en composición: compara ingredientes y dosis "
            "además del precio para tomar la mejor decisión."
        ),
        "faq": [
            {
                "q": "¿El hormigueo que produce la beta-alanina es normal?",
                "a": (
                    "Sí, es una parestesia inofensiva. Se reduce tomando la dosis con comida o "
                    "dividiendo la toma en dos veces."
                ),
            },
            {
                "q": "¿Puedo tomar pre-entreno todos los días?",
                "a": (
                    "No es recomendable por la tolerancia a la cafeína. Mejor reservarlo para sesiones "
                    "exigentes y hacer pausas periódicas."
                ),
            },
            {
                "q": "¿Son seguros los pre-entrenos?",
                "a": (
                    "Los que tienen ingredientes bien dosificados y etiquetado transparente, sí. "
                    "Evita marcas sin información clara de composición o con estimulantes no declarados."
                ),
            },
        ],
    },
}

# Categorías que no están en el config se mapean al slug más cercano
CATEGORIA_FALLBACK_SLUG = "otros"

# Mapa slug Nutritienda → nombre de marca legible
NUTRITIENDA_SLUG_MARCA = {
    "fire-nutrition":           "Fire Nutrition",
    "beverly-nutrition":        "Beverly Nutrition",
    "amix-nutrition":           "Amix Nutrition",
    "amix-performance":         "Amix",
    "amix-pro":                 "Amix Pro",
    "bulk":                     "Bulk",
    "big":                      "Big",
    "mega-plus":                "Mega Plus",
    "dedicated-nutrition":      "Dedicated Nutrition",
    "dmi-innovative-nutrition": "DMI Innovative Nutrition",
    "biotech-usa":              "BioTechUSA",
    "biotechusa":               "BioTechUSA",
    "life-pro-nutrition":       "Life Pro Nutrition",
    "crown-sport-nutrition":    "Crown Sport Nutrition",
    "perfect-sports":           "Perfect Sports",
    # Marcas detectadas con descripción errónea como marca
    "best-protein":             "Best Protein",
    "amazin-foods":             "Amazin' Foods",
    "battery-nutrition":        "Battery Nutrition",
    "peak":                     "Peak",
    "nocco":                    "Nocco",
    "purasana":                 "Purasana",
    "muscletech":               "MuscleTech",
    "starlabs-nutrition":       "Starlabs Nutrition",
    "yamamoto-nutrition":       "Yamamoto Nutrition",
    "finisher":                 "Finisher",
    "cellucor":                 "Cellucor",
}


_HSN_AFFID             = "JORTIGOSA"
AWIN_AFFID             = "2845182"
AWIN_MID_MYPROTEIN     = "10603"

def _hsn_affiliate_link(url: str) -> str:
    raw = f"product||||{_HSN_AFFID}||{url}"
    encoded = base64.b64encode(raw.encode()).decode()
    return f"https://www.hsnstore.com/affiliate/click/index?linkid={encoded}"


def aplicar_afiliados_hsn(productos_web: list[dict]) -> list[dict]:
    """Convierte los url_afiliado de HSN al formato de link de afiliado (en memoria)."""
    convertidos = 0
    for p in productos_web:
        for pr in p.get("precios", []):
            if pr.get("tienda", "").lower() == "hsn":
                url = pr.get("url_afiliado", "")
                if url and "affiliate/click" not in url:
                    pr["url_afiliado"] = _hsn_affiliate_link(url)
                    convertidos += 1
    print(f"   → {convertidos} links HSN convertidos a afiliado (ID: {_HSN_AFFID})")
    return productos_web


def aplicar_afiliados_awin(productos_web: list[dict]) -> list[dict]:
    """
    Convierte los url_afiliado de tiendas Awin (MyProtein por ahora) al formato
    cread.php. No toca HSN ni Hivital (ya tienen su propio formato de afiliado).
    """
    import urllib.parse as _up
    TIENDAS_AWIN = {
        "myprotein": AWIN_MID_MYPROTEIN,
    }
    convertidos = 0
    for p in productos_web:
        for pr in p.get("precios", []):
            # url_variante solo sirve para el destino del enlace; no se publica
            url_variante = pr.pop("url_variante", None)
            tienda_key = pr.get("tienda", "").lower()
            mid = TIENDAS_AWIN.get(tienda_key)
            if not mid:
                continue
            url = pr.get("url_afiliado", "")
            if not url or "awin1.com" in url:
                continue
            # Enlazar la variante exacta (sabor + formato) del precio que mostramos:
            # la ficha base abre la variante por defecto de MyProtein, con otro precio.
            if (isinstance(url_variante, str)
                    and url_canonica(url_variante) == url_canonica(url)):
                url = url_variante
            pr["url_afiliado"] = (
                f"https://www.awin1.com/cread.php"
                f"?awinmid={mid}&awinaffid={AWIN_AFFID}"
                f"&ued={_up.quote(url, safe='')}"
            )
            convertidos += 1
    print(f"   → {convertidos} links MyProtein convertidos a afiliado Awin (MID: {AWIN_MID_MYPROTEIN})")
    return productos_web


def corregir_marcas(productos_web: list[dict]) -> list[dict]:
    """
    Corrige la marca 'Desconocida' y unifica variantes incorrectas.
    Se aplica tras el matching para que cada build produzca datos limpios.
    """
    def _marca_desde_urls(urls):
        for url in urls:
            if "nutritienda.com" in url:
                parts = url.rstrip("/").split("/")
                if len(parts) >= 5 and parts[4] not in ("es", "www", ""):
                    slug = parts[4]
                    return NUTRITIENDA_SLUG_MARCA.get(slug, slug.replace("-", " ").title())
        for url in urls:
            if "myprotein." in url:
                return "MyProtein"
        for url in urls:
            if "hsnstore.com" in url:
                return "HSN"
        for url in urls:
            if "prozis.com" in url:
                return "Prozis"
        return None

    # Unificar variantes conocidas y corregir pseudomarcas (descripción scrapeada como marca)
    NORMALIZACIONES = {
        "Nutrend": "NUTREND",
        # Nutritienda: descripción del producto usada como marca
        "Ramificados":                   "Best Protein",
        "Aminoácidos":                   "Amazin' Foods",
        "Aminoácidos ramificados":        "Amazin' Foods",
        "Glutamina + BCAAs":             "226ers",
        "Rendimiento Deportivo":         "Battery Nutrition",
        "Arginina Alfa-cetoglutarato":   "Peak",
        "Rico en BCAA y cafeína":        "Nocco",
        "Calidad Premium":               "Battery Nutrition",
        "Proteína Premium":              "Cellucor",
        "Whey Premium":                  "Purasana",
        "Orgánica":                      "Purasana",
        "Proteína Aislada Premium":      "MuscleTech",
        "¡Ultra pura!":                  "Starlabs Nutrition",
        "¡Eficacia y rendimiento!":      "Amazin' Foods",
        "¡Fórmula pre-entrenamiento!":   "Amix Pro",
        "¡Creatina monohidrato Creapure!": "KeepGoing",
        "¡Entrenamientos intensos!":     "BioTechUSA",
        "¡Energía para tomar directamente!": "Amix Pro",
        "¡Reforzado con creatina!":      "BigMan",
        "¡Recuperación garantizada!":    "KeepGoing",
        "Proteína sin gluten":           "BioTechUSA",
        "Proteína":                      "Yamamoto Nutrition",
        "Proteína Refrescante":          "BioTechUSA",
        "Proteína de suero enriquecida": "Finisher",
    }

    for p in productos_web:
        marca = p.get("marca", "")
        if marca in NORMALIZACIONES:
            p["marca"] = NORMALIZACIONES[marca]
        # Taglines con ! que no estén en el mapa → resolver por URL (fallback genérico)
        elif "!" in p.get("marca", ""):
            urls = [pr.get("url_afiliado", "") for pr in p.get("precios", [])]
            nueva = _marca_desde_urls(urls)
            if nueva:
                p["marca"] = nueva
        if p.get("marca") == "Desconocida":
            urls = [pr.get("url_afiliado", "") for pr in p.get("precios", [])]
            nueva = _marca_desde_urls(urls)
            if nueva:
                p["marca"] = nueva

    # Normalización final de capitalización para marcas conocidas
    # (ej. 'Myprotein' → 'MyProtein', 'Keepgoing' → 'KeepGoing')
    from matching import normalizar_marca_final
    for p in productos_web:
        p["marca"] = normalizar_marca_final(p.get("marca", ""))

    return productos_web


# ============================================================
# PASO 1b: Pre-filtro del dataset plano
# ============================================================

# Regex compartidos — se compilan una vez al importar
_RE_GAINER_FLAT     = re.compile(r'\b(gainer|gain)\b', re.I)
_RE_PRE_FLAT        = re.compile(r'\bpre[-\s]?entr|\bpre[-\s]?work|\bpreworkout\b', re.I)
_RE_UNIT_TYPE_FLAT  = re.compile(
    r'\b(c[aá]ps?|vcaps?|tabs?|comprimidos?|tabletas?|ch\.tabs?|'
    r'gummies?|gominolas?|sticks?|sobres?|viales?|shots?)\b',
    re.I,
)
_RE_UNIT_COUNT_FLAT = re.compile(
    r'\b(\d+)\s*(c[aá]ps?|vcaps?|tabs?|comprimidos?|tabletas?|ch\.tabs?|'
    r'gummies?|gominolas?|sticks?|sobres?|viales?|shots?|servings?|dosis)\b',
    re.I,
)


def _norm_cat_flat(cat: str) -> str:
    c = cat.lower()
    if 'prot' in c:    return 'proteina-whey'
    if 'creat' in c:   return 'creatina'
    if 'bcaa' in c:    return 'bcaa'
    if 'pre' in c:     return 'pre-entreno'
    return c


def _regla_exclusion_flat(nombre: str, cat_norm: str, precio_eur) -> str | None:
    """Devuelve la razón de exclusión o None si el producto pasa."""
    n = nombre.lower()

    if re.search(r'\bsample\b|\(muestra\)|\bmuestra\b', n):
        return 'muestra'
    # Geles: siempre fuera. MyProtein vende el gel suelto (2,55 €) o en caja (14,99 €) con
    # el mismo nombre "50g", así que el €/kg sale ×6 (dic 2026: build rojo por SPARK_MIN).
    if re.search(r'\bgel\b', n):
        return 'gel'
    if precio_eur and precio_eur < 3.0 and re.search(r'\bshot\b|\bsachet\b', n):
        return 'monodosis_barata'
    if re.search(r'\bpack\b|\bbundle\b|\bcombo\b|\bregalo\b', n):
        return 'pack'
    if re.search(r'\blí?quid[ao]\b', n):
        return 'liquido'
    if _RE_GAINER_FLAT.search(n):
        return 'gainer'
    if re.search(r'\bdextrosa\b|\bmaltodextrina\b|\bciclodextrina\b|\bamilopectina\b|\bvitargo\b|\bisomaltulos|\bpalatnos|\bcarbohidrato|\bdextrina\b|\bevodextrin\b', n):
        return 'carbohidratos'
    if re.search(r'\bbicarbonato\b', n):
        return 'bicarbonato'
    if re.search(r'\bácido málico\b|\bacido malico\b|\bmalic acid\b', n):
        return 'acido_malico'
    # Alimentos: excluir aunque lleven pre-workout en el nombre
    if re.search(r'\bmug cake\b|\bcake\b|\bpancake\b|\btortitas?\b|\bgalletas?\b|\bbarritas?\b', n):
        return 'alimento'
    # Quemagrasas: siempre fuera
    if re.search(r'\bcutting complex\b', n):
        return 'cutting_complex'

    # Electrolitos como producto principal (no como aditivo de proteína/creatina)
    if re.search(r'\belectro', n):
        m_electro = re.search(r'\belectro', n)
        m_main    = re.search(r'\bcreatina\b|\bprote[íi]na?\b|\bwhey\b|\bbcaa\b', n)
        if not m_main or m_main.start() > m_electro.start():
            return 'electrolito'

    # Exclusiones específicas por categoría
    if cat_norm == 'proteina-whey':
        if re.search(r'\bcol[áa]geno\b|\bcollagen\b', n):
            # Conservar si el colágeno es un añadido a un producto primariamente de whey/suero
            if not re.search(r'\bwhey\b|\bsuero\b|\bprote[íi]na de leche\b', n):
                return 'colageno'
        if re.search(r'\bcrema de arroz\b', n):                  return 'crema_arroz'
        if re.search(r'\bsmoothe?i?\b', n):                      return 'smoothie'
        if re.search(r'\biced coffee\b', n):                     return 'iced_coffee'
        if re.search(r'\bsustituti[bv]', n):                     return 'sustitutivo'
    if cat_norm == 'pre-entreno':
        if re.search(r'\bl-?carnitina\b|\bcarnitina\b', n):      return 'carnitina'
        if re.search(r'glutamina', n) and not re.search(r'\bbcaa\b|\baminoácid', n):
            return 'glutamina'
        if re.search(r'\bhmb\b', n):                             return 'hmb'
        if re.search(r'\bthermopure\b', n):                      return 'thermopure'
        if re.search(r'\bteanina\b', n):                         return 'teanina'
        if re.search(r'\btirosina\b', n):                        return 'tirosina'
        if re.search(r'\bornitina\b', n):                        return 'ornitina'

    return None


def _fmt_tipo_label(raw: str) -> str:
    r = raw.lower()
    if any(t in r for t in ('cap', 'cáp', 'vcap')):   return 'cápsulas'
    if any(t in r for t in ('comprimido', 'tablet')):  return 'comprimidos'
    if any(t in r for t in ('gumm', 'gominola')):      return 'gummies'
    if 'stick' in r:                                   return 'sticks'
    if 'vial' in r:                                    return 'viales'
    if 'shot' in r:                                    return 'shots'
    if 'sobre' in r:                                   return 'sobres'
    return 'unidades'


def filtrar_productos_flat(productos: list[dict]) -> tuple[list[dict], dict]:
    """
    Pre-filtra el dataset plano ANTES del matching.
    Aplica exclusiones, recategorizaciones y detecta productos de formato-unidades.

    Retorna:
    - lista filtrada de productos (puede tener peso_kg recalculado o categoría cambiada)
    - formato_unidades_by_url: dict url → {precio_por_unidad, n_unidades, fmt_tipo}
      para usar en precios[] después de convertir_a_schema_web()
      fmt_tipo='dosis' → label "€/dosis · N dosis" (count de ficha)
      fmt_tipo=otro    → label "€/ud. · N <tipo>" (count del nombre)
    """
    # Cargar nombres normalizados de productos protegidos (comparaciones.json + products.json)
    _nombres_prot: set[str] = set()
    try:
        _data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        _ids_prot: set[str] = set()
        with open(os.path.join(_data_dir, "comparaciones.json"), encoding='utf-8') as _f:
            for _par in json.load(_f).get('pares', []):
                _ids_prot.add(_par['id_a'])
                _ids_prot.add(_par['id_b'])
        with open(os.path.join(_data_dir, "products.json"), encoding='utf-8') as _f:
            for _p in json.load(_f).get('products', []):
                if _p['id'] in _ids_prot:
                    _nombres_prot.add(_p['nombre_normalizado'].lower())
    except Exception:
        pass

    def _es_protegido(nombre: str) -> str | None:
        n_lower = nombre.lower()
        for nn in _nombres_prot:
            if n_lower == nn or n_lower.startswith(nn[:40]) or nn.startswith(n_lower[:40]):
                return nn
        return None

    filtrados: list[dict] = []
    formato_unidades_by_url: dict = {}
    excl_por_tienda: dict = {}
    recategorizados = 0

    for prod in productos:
        nombre   = prod.get('nombre', '')
        precio   = prod.get('precio_eur')
        peso_kg  = prod.get('peso_kg')
        tienda   = prod.get('tienda', '?')
        cat_orig = prod.get('categoria', '')
        url      = prod.get('url', '')

        cat_norm = _norm_cat_flat(cat_orig)

        # 1. Recategorización: proteina-whey con pre-workout en nombre → Pre-Entreno
        #    Excepto alimentos, que se excluyen en el paso siguiente
        cat_efectiva = cat_norm
        if cat_norm == 'proteina-whey' and _RE_PRE_FLAT.search(nombre):
            if not re.search(
                r'\bmug cake\b|\bcake\b|\bpancake\b|\btortitas?\b|\bgalletas?\b|\bbarritas?\b',
                nombre, re.I
            ):
                cat_efectiva = 'pre-entreno'
                recategorizados += 1

        # 2. Exclusiones directas
        regla = _regla_exclusion_flat(nombre, cat_efectiva, precio)
        if regla:
            prot = _es_protegido(nombre)
            if prot:
                print(f"  ⚠️  [PROTEGIDO] ignorando '{regla}' | {tienda} | {nombre[:60]}")
            else:
                excl_por_tienda[tienda] = excl_por_tienda.get(tienda, 0) + 1
                continue

        # 3. Sin peso_kg y sin keyword de unidades en nombre → resolver peso o formato_dosis
        peso_efectivo = peso_kg
        if (not peso_kg or peso_kg == 0) and not _RE_UNIT_TYPE_FLAT.search(nombre):
            spc = prod.get('servings_per_container')
            ssg = prod.get('serving_size_g')
            spc_val = int(spc) if (spc and isinstance(spc, (int, float)) and spc > 0) else 0
            ssg_val = float(ssg) if (ssg and isinstance(ssg, (int, float)) and ssg > 0) else 0.0

            if spc_val > 0 and ssg_val > 0:
                # Polvo: intentar calcular peso desde servings × serving_size_g
                peso_calc = spc_val * ssg_val / 1000
                if peso_calc >= 0.1:
                    prod = dict(prod)
                    prod['peso_kg'] = peso_calc
                    peso_efectivo = peso_calc
                else:
                    # Peso calculado demasiado pequeño → monodosis, excluir
                    prot = _es_protegido(nombre)
                    if prot:
                        print(f"  ⚠️  [PROTEGIDO] ignorando 'monodosis_calc' | {tienda} | {nombre[:60]}")
                    else:
                        excl_por_tienda[tienda] = excl_por_tienda.get(tienda, 0) + 1
                        continue
            elif spc_val > 0:
                # spc existe pero no ssg → cápsulas/tabs/polvo HSN sin peso declarado
                # Tratar como formato_unidades: "€/dosis · N dosis"
                prot = _es_protegido(nombre)
                if prot:
                    print(f"  ⚠️  [PROTEGIDO] ignorando formato_dosis | {tienda} | {nombre[:60]}")
                elif precio:
                    formato_unidades_by_url[url] = {
                        'precio_por_unidad': round(float(precio) / spc_val, 4),
                        'n_unidades':        spc_val,
                        'fmt_tipo':          'dosis',
                    }
                filtrados.append(prod)
                continue
            else:
                # Sin spc → polvo sin peso calculable, excluir
                prot = _es_protegido(nombre)
                if prot:
                    print(f"  ⚠️  [PROTEGIDO] ignorando 'polvo_sin_peso' | {tienda} | {nombre[:60]}")
                else:
                    excl_por_tienda[tienda] = excl_por_tienda.get(tienda, 0) + 1
                    continue

        # 4. Formato-unidades: caps/tabs/gummies/sticks/viales/sobres en nombre
        m_count = _RE_UNIT_COUNT_FLAT.search(nombre)
        if m_count:
            # Count explícito en nombre → "€/ud. · N <tipo>"
            n_ud  = int(m_count.group(1))
            ftype = _fmt_tipo_label(m_count.group(2))
            prot  = _es_protegido(nombre)
            if prot:
                print(f"  ⚠️  [PROTEGIDO] ignorando formato_unidades | {tienda} | {nombre[:60]}")
            elif precio:
                formato_unidades_by_url[url] = {
                    'precio_por_unidad': round(float(precio) / n_ud, 4),
                    'n_unidades':        n_ud,
                    'fmt_tipo':          ftype,
                }
        elif _RE_UNIT_TYPE_FLAT.search(nombre):
            # Keyword en nombre pero sin count → intentar servings_per_container → "€/dosis"
            spc = prod.get('servings_per_container')
            if spc and isinstance(spc, (int, float)) and int(spc) > 0:
                n_ud = int(spc)
                prot = _es_protegido(nombre)
                if prot:
                    print(f"  ⚠️  [PROTEGIDO] ignorando formato_dosis | {tienda} | {nombre[:60]}")
                elif precio:
                    formato_unidades_by_url[url] = {
                        'precio_por_unidad': round(float(precio) / n_ud, 4),
                        'n_unidades':        n_ud,
                        'fmt_tipo':          'dosis',
                    }
            else:
                # Sin count en nombre ni en spc → excluir
                prot = _es_protegido(nombre)
                if prot:
                    print(f"  ⚠️  [PROTEGIDO] ignorando 'unidades_sin_count' | {tienda} | {nombre[:60]}")
                else:
                    excl_por_tienda[tienda] = excl_por_tienda.get(tienda, 0) + 1
                    continue

        # Actualizar categoría si cambió (copia para no mutar)
        if cat_efectiva != cat_norm:
            prod = dict(prod)
            prod['categoria'] = 'Pre-Entreno'

        filtrados.append(prod)

    total_excl = sum(excl_por_tienda.values())
    print(f"\n  [filtrar_productos_flat] Excluidos: {total_excl} "
          f"({dict(sorted(excl_por_tienda.items()))})")
    print(f"  [filtrar_productos_flat] Recategorizados → Pre-Entreno: {recategorizados}")
    print(f"  [filtrar_productos_flat] Con €/dosis o €/ud: {len(formato_unidades_by_url)}")
    print(f"  [filtrar_productos_flat] Pasan al matching: {len(filtrados)}")

    return filtrados, formato_unidades_by_url


# ============================================================
# PASO 1: Cargar dataset existente
# ============================================================

def cargar_dataset_mas_reciente() -> list[dict]:
    """
    Carga el JSON más reciente de la carpeta datasets/ que tenga datos
    válidos de múltiples tiendas.

    Un dataset se considera parcial (y se descarta) si:
    - Tiene menos de 150 productos, O
    - Solo contiene productos de una única tienda

    Esto evita que un scraping fallido (donde solo MyProtein o solo una
    tienda funcionó) sobreescriba los datos de todas las tiendas.
    """
    patron = os.path.join(DATASETS_DIR, "suplementos_*.json")
    ficheros = sorted(glob.glob(patron), reverse=True)

    if not ficheros:
        raise FileNotFoundError(
            f"No se encontró ningún fichero JSON en '{DATASETS_DIR}/'. "
            "Ejecuta primero python scraper.py"
        )

    for fichero in ficheros:
        with open(fichero, encoding="utf-8") as f:
            data = json.load(f)

        tiendas = {p.get("tienda") for p in data if p.get("tienda")}
        n_productos = len(data)

        if n_productos < 150 or len(tiendas) < 2:
            print(f"⚠️  Ignorando dataset parcial: {fichero} "
                  f"({n_productos} productos, tiendas: {tiendas})")
            continue

        # Check de antigüedad del dataset
        import re as _re
        _m = _re.search(r'suplementos_(\d{8})\.json', fichero)
        if _m:
            from datetime import date as _date
            _fecha_ds = _date(int(_m.group(1)[:4]), int(_m.group(1)[4:6]), int(_m.group(1)[6:8]))
            _dias = (_date.today() - _fecha_ds).days
            if _dias > 3 and "--allow-stale" not in sys.argv:
                raise SystemExit(
                    f"⛔ Dataset de hace {_dias} días ({_fecha_ds}). "
                    "Pasa --allow-stale para forzar el build con datos antiguos."
                )
        print(f"📂 Cargando dataset: {fichero}")
        print(f"   → {n_productos} productos cargados ({len(tiendas)} tiendas)")
        return data, fichero

    raise FileNotFoundError(
        "Todos los datasets son parciales (< 150 productos o solo 1 tienda). "
        "Ejecuta python scraper.py con los scrapers funcionando correctamente."
    )


# ============================================================
# PASO 2: Convertir al schema web (multi-tienda)
# ============================================================

def slugify(texto: str) -> str:
    """Convierte texto a slug URL-friendly."""
    texto = texto.lower().strip()
    reemplazos = {"á":"a","é":"e","í":"i","ó":"o","ú":"u","ñ":"n","ü":"u"}
    for origen, destino in reemplazos.items():
        texto = texto.replace(origen, destino)
    texto = re.sub(r"[^a-z0-9]+", "-", texto)
    texto = texto.strip("-")
    return texto


_ENRICHMENT_FIELDS = [
    "protein_per_serving_g", "serving_size_g", "servings_per_container",
    "sweetener_free", "vegan", "flavors_available",
    "store_rating", "store_rating_count", "store_rating_url",
    "protein_subtype",  # whey | caseína | vegetal | huevo | secuencial | carne
]


def convertir_a_schema_web(productos_flat: list[dict]) -> list[dict]:
    """
    Convierte el dataset plano al schema web con precios[] por tienda.
    Usa matching.py para agrupar productos del mismo tipo entre tiendas.
    """
    from matching import agrupar_productos

    # Lookup de enriquecimiento por URL: {url → {campo → valor}}
    # Permite que build.py use los campos extraídos en los scrapers sin modificar
    # agrupar_productos(). El primer valor no-nulo de cualquier tienda gana.
    enrichment_by_url: dict[str, dict] = {}
    for p in productos_flat:
        url = p.get("url", "")
        if not url:
            continue
        entry: dict = {}
        for field in _ENRICHMENT_FIELDS:
            val = p.get(field)
            if val is not None and val != [] and val != "":
                entry[field] = val
        if entry:
            enrichment_by_url[url] = entry

    # El dataset plano ya tiene precio_eur y peso_kg (viene de limpiar_dataset).
    # agrupar_productos espera el campo "precio" en texto; le pasamos precio_eur
    # como string para que limpiar_precio() lo procese sin pérdida.
    productos_para_matching = []
    for p in productos_flat:
        productos_para_matching.append({
            "nombre":        p.get("nombre", ""),
            "precio":        str(p.get("precio_eur", "N/A")),
            "marca":         p.get("marca", ""),
            "categoria":     p.get("categoria", ""),
            "tienda":        p.get("tienda", ""),
            "url":           p.get("url", "#"),
            "fecha_scraping": p.get("fecha_scraping", ""),
            # peso ya calculado — lo pasamos para no recalcular
            "peso_kg":       p.get("peso_kg"),
            "imagen_url":    p.get("imagen_url"),
            "_precio_sin_confirmar": p.get("_precio_sin_confirmar", False),
            "_precio_fresco": p.get("_precio_fresco", None),
            "agotado":       p.get("agotado", False),
            "sin_precio":    p.get("sin_precio", False),
            "url_variante":  p.get("url_variante"),
        })

    grupos = agrupar_productos(productos_para_matching)

    def _first_enrich(precios: list[dict], field: str):
        """Primer valor no-nulo/non-NaN del campo entre las entradas de precio del grupo."""
        import math
        for pr in precios:
            url = pr.get("url_afiliado", "")
            val = enrichment_by_url.get(url, {}).get(field)
            if val is None:
                continue
            # Filtrar NaN floats que pandas puede dejar en los records
            if isinstance(val, float) and math.isnan(val):
                continue
            return val
        return None

    # Enriquecer con slug de categoría y categoria_display
    productos_web = []
    for g in grupos:
        cat_raw    = g["categoria"]
        cat_config = CATEGORIA_CONFIG.get(cat_raw, {})
        # Si la categoría ya está en slug form (e.g. "Proteinas Whey"), buscar por display también
        if not cat_config:
            for cfg_key, cfg_val in CATEGORIA_CONFIG.items():
                if cfg_val.get("slug") == cat_raw or slugify(cfg_key) == slugify(cat_raw):
                    cat_config = cfg_val
                    break

        cat_slug    = cat_config.get("slug", slugify(cat_raw))
        cat_display = cat_config.get("display", cat_raw)

        _pt = _tipo_proteina(g) if cat_slug == "proteina-whey" else None
        productos_web.append({
            "id":                  f"{slugify(g['nombre_normalizado'])}-{slugify(g['marca'])}"[:80],
            "nombre_normalizado":  g["nombre_normalizado"],
            "categoria":           cat_slug,
            "categoria_display":   cat_display,
            "marca":               g["marca"],
            "peso_kg":             g["peso_kg"],
            "precio_por_kg_min":   (
                None
                if any(kw in g.get("nombre_normalizado", "").lower() for kw in KEYWORDS_PACK)
                else g.get("precio_por_kg_min")
            ),
            "precio_min":          g.get("precio_min"),
            "tienda_mas_barata":   g.get("tienda_mas_barata"),
            "imagen_url":          g.get("imagen_url"),
            "precios":             g["precios"],
            # Tipo de proteína inferido por keywords del nombre
            "protein_type":             _pt if _pt and _pt != "Otra" else None,
            # Campos de enriquecimiento: primer valor no-nulo entre las tiendas del grupo
            "protein_per_serving_g":    _first_enrich(g["precios"], "protein_per_serving_g"),
            "serving_size_g":           _first_enrich(g["precios"], "serving_size_g"),
            "servings_per_container":   _first_enrich(g["precios"], "servings_per_container"),
            "sweetener_free":           _first_enrich(g["precios"], "sweetener_free"),
            "vegan":                    _first_enrich(g["precios"], "vegan"),
            "flavors_available":        _first_enrich(g["precios"], "flavors_available") or [],
            "store_rating":             _first_enrich(g["precios"], "store_rating"),
            "store_rating_count":       _first_enrich(g["precios"], "store_rating_count"),
            "store_rating_url":         _first_enrich(g["precios"], "store_rating_url"),
            # Subtipo de proteína: viene del scraper HSN; null para otras categorías
            "protein_subtype":          _first_enrich(g["precios"], "protein_subtype"),
        })

    # Marcar como agotado los productos donde todas las entradas son OOS
    # Marcar como sin_precio los productos donde todas las entradas son sin_precio
    for p in productos_web:
        if all(pr.get("agotado", False) for pr in p["precios"]):
            p["agotado"] = True
            p["precio_por_kg_min"] = None  # no mostrar en rankings activos
        if p["precios"] and all(pr.get("sin_precio", False) for pr in p["precios"]):
            p["sin_precio"] = True

    # Ordenar por categoria slug + precio_por_kg
    productos_web.sort(key=lambda p: (
        p["categoria"],
        p["precio_por_kg_min"] if p["precio_por_kg_min"] is not None else 9999
    ))

    # Corregir marcas (Desconocida → tienda/slug, unificar variantes)
    productos_web = corregir_marcas(productos_web)

    # Añadir slug_publico (sin 'desconocida', sin cortes a mitad de palabra)
    # Se hace DESPUÉS de corregir_marcas para usar la marca definitiva
    slugs_usados: set[str] = set()
    for p in productos_web:
        slug = generar_slug_publico(p["nombre_normalizado"], p.get("marca", ""))
        # Resolver colisiones añadiendo sufijo numérico
        if slug in slugs_usados:
            i = 2
            while f"{slug}-{i}" in slugs_usados:
                i += 1
            slug = f"{slug}-{i}"
        slugs_usados.add(slug)
        p["slug_publico"] = slug
        p["slug_producto"] = slug_sin_peso(slug, p.get("peso_kg"))
        p["nombre_display"] = limpiar_nombre_display(p["nombre_normalizado"])

    # Desambiguar colisiones de nombre_display (mismo nombre → añade marca entre paréntesis)
    _display_map: dict[str, list] = {}
    for p in productos_web:
        _display_map.setdefault(p["nombre_display"], []).append(p)
    for _nd, _group in _display_map.items():
        if len(_group) > 1:
            for p in _group:
                p["nombre_display"] = f"{_nd} ({p.get('marca', '')})"

    # Check dosis: si servings × serving_size se aleja >30% del peso real, anular dosis
    for p in productos_web:
        sc = p.get("servings_per_container")
        ss = p.get("serving_size_g")
        peso = p.get("peso_kg")
        if sc and ss and peso and peso > 0:
            esperado_kg = sc * ss / 1000
            if abs(esperado_kg - peso) / peso > 0.30:
                p["servings_per_container"] = None
                p["serving_size_g"] = None

    # ── Campos derivados ────────────────────────────────────────────────────
    _RE_CREATINA_EXCLUIR = re.compile(
        r"\b(cápsula|capsulas|caps|comprimido|tableta|masticable|gummies|gummy"
        r"|carbs|colágeno|bcaa|malato|hcl|kre.alkalyn|complex|matrix"
        r"|power mix|mezcla|cellbest)\b"
        r"|\+",
        re.IGNORECASE,
    )

    n_pct_prot = 0
    n_coste_mes = 0

    for p in productos_web:
        cat = p.get("categoria", "")

        # subcategoria_proteina (solo proteina-whey)
        if cat == "proteina-whey":
            p["subcategoria_proteina"] = _subcategoria_proteina(
                p.get("nombre_display", ""),
                p.get("nombre_normalizado", ""),
                p.get("protein_subtype"),
                p.get("id", ""),
                p.get("slug_publico", ""),
            )

        # porcentaje_proteina y precio_por_kg_proteina
        prot_g = p.get("protein_per_serving_g")
        serv_g = p.get("serving_size_g")
        kg_min = p.get("precio_por_kg_min")
        p["porcentaje_proteina"] = None
        p["precio_por_kg_proteina"] = None
        if prot_g and serv_g and serv_g > 0:
            ratio = float(prot_g) / float(serv_g)
            if 0.30 <= ratio <= 1.0:
                p["porcentaje_proteina"] = round(ratio, 3)
                if kg_min:
                    p["precio_por_kg_proteina"] = round(float(kg_min) / ratio, 2)
                    n_pct_prot += 1

        # coste_mes: solo creatina monohidrato en polvo (5 g/día × 30 días = 150 g)
        p["coste_mes"] = None
        if cat == "creatina" and kg_min:
            nombre_lower = (p.get("nombre_display") or p.get("nombre_normalizado", "")).lower()
            if not _RE_CREATINA_EXCLUIR.search(nombre_lower):
                p["coste_mes"] = round(float(kg_min) * 0.150, 2)
                n_coste_mes += 1

    print(f"   → {n_pct_prot} productos con €/kg de proteína; {n_coste_mes} creatinas con coste/mes")

    return productos_web


def guardar_products_json(productos_web: list[dict], grupos_multitienda: int | None = None):
    """Guarda data/products.json."""
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "products.json")

    output = {
        "last_updated": datetime.now().strftime("%Y-%m-%d"),
        "site": SITE_NAME,
        "total": len(productos_web),
        "grupos_multitienda": grupos_multitienda,
        "products": productos_web,
    }

    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"💾 Guardado: {path} ({len(productos_web)} productos)")
    return path


def verificar_grupos_multitienda(productos_web: list[dict]) -> tuple[int, bool]:
    """
    Comprueba que el número de grupos con precios en más de una tienda no haya
    caído más de un 40% respecto al build anterior. Si cae, marca el build para
    fallar al final (pero no interrumpe la generación de HTML).
    Devuelve (count_actual, ok) donde ok=False indica que el check falló.
    """
    actual = sum(1 for p in productos_web if len(p.get("precios", [])) > 1)

    # Leer el count anterior desde products.json (antes de sobreescribirlo)
    products_path = os.path.join(DATA_DIR, "products.json")
    anterior = None
    if os.path.exists(products_path):
        with open(products_path, encoding="utf-8") as f:
            data = json.load(f)
        anterior = data.get("grupos_multitienda")

    if anterior is not None:
        caida = round((1 - actual / anterior) * 100) if anterior > 0 else 0
        if anterior >= 5 and caida > 40:
            print(f"\n{'='*60}")
            print(f"CAIDA DE GRUPOS MULTI-TIENDA — el build saldrá con error al final")
            print(f"{'='*60}")
            print(f"  Anterior: {anterior}  Actual: {actual}  Caída: {caida}%")
            print("  El matching cross-tienda puede estar roto.")
            print(f"{'='*60}")
            return actual, False
        if actual < anterior:
            print(f"  ⚠️  AVISO grupos multi-tienda: {actual} (anterior: {anterior}, caída: {caida}%) — base pequeña, solo aviso")
        else:
            print(f"Grupos multi-tienda: {actual} (anterior: {anterior})")
    else:
        print(f"Grupos multi-tienda: {actual} (primera ejecución — sin referencia anterior)")

    return actual, True


def guardar_price_history(productos_web: list[dict]):
    """Añade los precios del scraping actual a data/price_history.json.

    Cada entrada tiene: producto_id, fecha, precio, tienda.
    Si el archivo ya existe, se conservan las entradas anteriores.
    No se duplican entradas con el mismo (producto_id, fecha, tienda).
    """
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "price_history.json")

    # Cargar historial existente
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            historial = json.load(f)
    else:
        historial = []

    # Quitar scrapes con precios erróneos (scrapers/base.py::SCRAPES_DESCARTADOS): dejarían
    # mínimos falsos durante 90 días en /ofertas/, Telegram y los sparklines
    _n_antes = len(historial)
    historial = [e for e in historial if not scrape_descartado(e["tienda"], e["fecha"])]
    if len(historial) < _n_antes:
        print(f"Historial: {_n_antes - len(historial)} entradas de scrapes descartados eliminadas")

    # Índice de entradas ya existentes para evitar duplicados
    existentes = {
        (e["producto_id"], e["fecha"], e["tienda"])
        for e in historial
    }

    # Último precio registrado por (producto_id, tienda) para el guard de caída brusca
    ultimo_precio: dict[tuple, float] = {}
    for e in historial:
        k = (e["producto_id"], e["tienda"])
        # Nos quedamos con la entrada más reciente (historial está en orden de inserción)
        ultimo_precio[k] = e["precio"]

    nuevas = 0
    purgadas = 0
    anomalias_precio = 0
    for producto in productos_web:
        producto_id = producto["id"]
        for precio_info in producto.get("precios", []):
            if precio_info.get("_precio_sin_confirmar", False) or precio_info.get("sin_precio", False):
                # Precio sin confirmar o sin_precio (variante no identificable) → no añadir al historial.
                # Además purgar entradas anteriores para no contaminar el sparkline.
                antes = len(historial)
                historial = [
                    e for e in historial
                    if not (e["producto_id"] == producto_id
                            and e["tienda"] == precio_info["tienda"])
                ]
                purgadas += antes - len(historial)
                # Reconstruir índice y último precio tras la purga
                existentes = {
                    (e["producto_id"], e["fecha"], e["tienda"])
                    for e in historial
                }
                ultimo_precio = {(e["producto_id"], e["tienda"]): e["precio"] for e in historial}
                continue

            if precio_info.get("agotado"):
                continue  # precio de agotado = último conocido, no publicar en historial

            if scrape_descartado(precio_info["tienda"], precio_info["fecha"]):
                continue

            nuevo_precio = precio_info["precio_eur"]
            k = (producto_id, precio_info["tienda"])
            prev = ultimo_precio.get(k)
            if (prev is not None and prev > 0 and nuevo_precio < prev * 0.5
                    and not es_precio_verificado(producto_id, precio_info["tienda"], nuevo_precio)):
                # Caída >50% respecto al último registrado → probablemente variante equivocada
                print(
                    f"[history-guard] SKIP {producto_id} | {precio_info['tienda']} | "
                    f"{prev:.2f} → {nuevo_precio:.2f} ({nuevo_precio/prev:.0%}) "
                    f"el {precio_info['fecha']}"
                )
                anomalias_precio += 1
                continue

            clave = (producto_id, precio_info["fecha"], precio_info["tienda"])
            if clave not in existentes:
                historial.append({
                    "producto_id": producto_id,
                    "fecha":       precio_info["fecha"],
                    "precio":      nuevo_precio,
                    "tienda":      precio_info["tienda"],
                })
                existentes.add(clave)
                ultimo_precio[k] = nuevo_precio
                nuevas += 1

    with open(path, "w", encoding="utf-8") as f:
        json.dump(historial, f, ensure_ascii=False, indent=2)

    msg = f"Historial: {path} ({nuevas} entradas nuevas"
    if purgadas:
        msg += f", {purgadas} entradas purgadas por precio no confirmado"
    if anomalias_precio:
        msg += f", {anomalias_precio} entradas bloqueadas por caída >50%"
    msg += f", {len(historial)} total)"
    print(msg)
    return path, historial


def _check_agotados_30d(productos_web: list[dict], historial: list[dict]) -> None:
    """Avisa en el log si un producto agotado lleva más de 30 días sin precio fresco."""
    hoy = datetime.today().date()
    # Índice: producto_id → max fecha en historial
    ultima_fecha: dict[str, str] = {}
    for e in historial:
        pid = e.get("producto_id", "")
        f = e.get("fecha", "")
        if f > ultima_fecha.get(pid, ""):
            ultima_fecha[pid] = f
    for p in productos_web:
        if not p.get("agotado"):
            continue
        pid = p["id"]
        uf = ultima_fecha.get(pid)
        if not uf:
            continue
        try:
            dias = (hoy - datetime.fromisoformat(uf).date()).days
        except Exception:
            continue
        if dias > 30:
            print(
                f"  [agotado-30d] {pid} lleva {dias} días agotado "
                f"(último precio: {uf}) — considera redirigir o eliminar"
            )


# ============================================================
# PASO 3: Generar HTML con Jinja2
# ============================================================

def cargar_codigos_descuento(hoy: str) -> dict[str, dict]:
    """{tienda: código} con los códigos vigentes hoy (valido_desde <= hoy <= valido_hasta)."""
    path = os.path.join(DATA_DIR, "codigos_descuento.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        codigos = json.load(f)
    activos = {}
    for c in codigos:
        if not (c.get("valido_desde", "") <= hoy <= c.get("valido_hasta", "")):
            continue
        fin = datetime.strptime(c["valido_hasta"], "%Y-%m-%d")
        activos[c["tienda"]] = {**c, "hasta_fmt": f"{fin.day} de {MESES_ES[fin.month - 1]} de {fin.year}"}
    return activos


def _html_codigo(tienda: str) -> Markup:
    """Línea con el código de descuento de la tienda (o nada si no hay ninguno vigente)."""
    c = CODIGOS_ACTIVOS.get(tienda)
    if not c:
        return Markup("")
    return Markup(
        '<div class="cod-desc" data-hasta="{hasta}">{desc} con el código '
        '<button type="button" class="cod-copiar" data-codigo="{codigo}" '
        'aria-label="Copiar el código {codigo}">{codigo}</button> '
        '<span class="cod-hasta">hasta el {hasta_fmt}</span></div>'
    ).format(hasta=c["valido_hasta"], desc=c["descripcion"], codigo=c["codigo"],
             hasta_fmt=c["hasta_fmt"])


def setup_jinja():
    """Configura el entorno Jinja2."""
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=True,
    )

    def _fmtd(val):
        """Formatea número con coma decimal para texto visible: 39.99 → '39,99'."""
        if val is None:
            return "—"
        return f"{val:.2f}".replace('.', ',')

    def _fmtg(val):
        """Formatea gramos: entero si sin decimales, 1 decimal con coma si los hay.
        Devuelve vacío para None o 0 (dato ausente/inválido)."""
        if not val:
            return ""
        return str(int(val)) if val == int(val) else f"{val:.1f}".replace('.', ',')

    env.filters['fmtd'] = _fmtd
    env.filters['fmtg'] = _fmtg
    env.globals['codigo_tienda'] = _html_codigo
    return env


def _es_temporada_black_friday(fecha_iso: str) -> bool:
    """Del 14 de noviembre al 1 de diciembre (Black Friday + Cyber Monday)."""
    try:
        f = datetime.strptime(fecha_iso, "%Y-%m-%d")
    except (TypeError, ValueError):
        return False
    return (f.month == 11 and f.day >= 14) or (f.month == 12 and f.day == 1)


def fecha_web_y_desfasadas(productos_flat: list[dict], hoy: str) -> tuple[str, list[dict]]:
    """
    Fecha de precios que enseña la web y tiendas que van con datos más viejos.

    La fecha es la de la tienda peor actualizada, sin contar TIENDAS_SOLO_AVISO: con Prozis
    caído, toda la web (y el lastmod del sitemap) decía "10 de diciembre" aunque el resto
    fuera del día. Las tiendas que quedan por detrás se avisan aparte, con su fecha.
    """
    ultimo: dict[str, str] = {}
    mas_viejo: dict[str, str] = {}
    for p in productos_flat:
        tienda, fecha = p.get("tienda"), p.get("fecha_scraping")
        if tienda and fecha:
            ultimo[tienda] = max(fecha, ultimo.get(tienda, fecha))
            mas_viejo[tienda] = min(fecha, mas_viejo.get(tienda, fecha))
    principales = [f for t, f in ultimo.items() if t not in TIENDAS_SOLO_AVISO]
    fecha_web = min(principales or ultimo.values(), default=hoy)
    desfasadas = [
        {"tienda": t, "fecha": _fecha_larga_es(mas_viejo[t])}
        for t in sorted(mas_viejo)
        if t in TIENDAS_SOLO_AVISO and mas_viejo[t] < fecha_web
    ]
    return fecha_web, desfasadas


# Tiendas con precios más viejos que la fecha de la web (se rellena en main)
TIENDAS_DESFASADAS: list[dict] = []


def contexto_base(last_updated: str) -> dict:
    """Contexto común a todas las páginas."""
    from datetime import date as _date
    try:
        lu = datetime.strptime(last_updated, "%Y-%m-%d").date()
        dias = (_date.today() - lu).days
    except Exception:
        dias = 0
    return {
        "site_url":         SITE_URL,
        "site_name":        SITE_NAME,
        "last_updated":     last_updated,
        "fecha_datos":      _fecha_corta_es(last_updated),       # "14 sep"
        "fecha_datos_larga": _fecha_larga_es(last_updated),      # "14 de septiembre"
        "dias_desde_datos": dias,
        "datos_obsoletos":  dias > 10,
        "tiendas_desfasadas": TIENDAS_DESFASADAS,
        "active_slug":      None,
        "current_year":     last_updated[:4],
        "ofertas_slug":     OFERTAS_SLUG,
        "telegram_canal_url": TELEGRAM_CANAL_URL,
        "n_minimos_hoy":    N_MINIMOS_HOY,
        "bf_slug":          BF_SLUG,
        "n_rebajas_bf":     N_REBAJAS_BF,
        "bf_abierta":       BF_ABIERTA,
        "es_black_friday":  _es_temporada_black_friday(last_updated),
        "paginas_vs_tiendas": PAGINAS_VS_TIENDAS,
    }


def generar_home(env, productos_web: list[dict], last_updated: str, comparaciones_populares: list | None = None, tiendas_cfg: list | None = None):
    """Genera docs/index.html."""
    template = env.get_template("home.html")

    # Estadísticas para el hero
    tiendas = set()
    for p in productos_web:
        for pr in p["precios"]:
            tiendas.add(pr["tienda"])

    # Datos de categorías para las tarjetas
    categories = []
    for cat_raw, cfg in CATEGORIA_CONFIG.items():
        source_slug      = cfg.get("source_slug", cfg["slug"])
        subcategoria_flt = cfg.get("subcategoria")
        prods_cat = [p for p in productos_web if p["categoria"] == source_slug]
        if subcategoria_flt:
            prods_cat = [p for p in prods_cat if p.get("subcategoria_proteina") == subcategoria_flt]
        elif cfg["slug"] == "proteina-whey":
            # proteina-whey muestra solo whey (no vegana, no otra)
            prods_cat = [p for p in prods_cat if p.get("subcategoria_proteina") == "whey"]
        if not prods_cat:
            continue
        # Usar solo productos principales (excluye muestras, mal-categorizado, etc.)
        # para que el precio mínimo mostrado sea representativo
        prods_main = [p for p in prods_cat if not _excluir_producto(p)]
        precios_kg = [p["precio_por_kg_min"] for p in prods_main if p["precio_por_kg_min"]]
        categories.append({
            **cfg,
            "count":      len(prods_main),
            "precio_min": min(precios_kg) if precios_kg else 0,
        })

    # Top 50 por precio/kg (paginados en home con JS)
    con_precio_kg = [p for p in productos_web if p["precio_por_kg_min"] is not None]
    # Excluir muestras/sachets del ranking home igual que en categorías
    con_precio_kg = [p for p in con_precio_kg if not _excluir_producto(p)]
    top_deals_raw = sorted(con_precio_kg, key=lambda p: p["precio_por_kg_min"])[:50]
    # Añadir img_src a cada top deal
    top_deals = []
    for p in top_deals_raw:
        p = dict(p)
        p["img_src"] = _img_local(p["id"], p["categoria"], p.get("imagen_url"))
        top_deals.append(p)

    # Número de marcas distintas en el catálogo
    num_marcas = len({p.get("marca", "") for p in con_precio_kg if p.get("marca")})

    # Índice de búsqueda: todos los productos con €/kg para el buscador client-side
    all_search = []
    for p in sorted(con_precio_kg, key=lambda x: x["precio_por_kg_min"]):
        all_search.append({
            "nombre":             p.get("nombre_display") or p["nombre_normalizado"],
            "marca":              p.get("marca", ""),
            "cat":                p["categoria"],
            "cat_display":        p["categoria_display"],
            "peso_kg":            p.get("peso_kg"),
            "precio_kg":          p["precio_por_kg_min"],
            "precio_kg_proteina": p.get("precio_por_kg_proteina"),
            "tiendas": [
                {
                    "tienda":           pr["tienda"],
                    "precio":           pr["precio_eur"],
                    "url":              pr["url_afiliado"],
                    "oferta":           pr["en_oferta"],
                    "precio_original":  pr.get("precio_original"),
                }
                for pr in sorted(p["precios"], key=lambda x: x["precio_eur"])
            ],
        })

    # Productos destacados por tienda para la sección de portada
    tiendas_destacadas = []
    for tienda in (tiendas_cfg or []):
        destacados_raw = seleccionar_destacados(tienda, productos_web, n=6)
        destacados = []
        for p in destacados_raw:
            p = dict(p)
            p["img_src"] = _img_local(p["id"], p["categoria"], p.get("imagen_url"))
            destacados.append(p)
        tiendas_destacadas.append({
            "cfg":       tienda,
            "productos": destacados,
        })

    ctx = {
        **contexto_base(last_updated),
        "total_productos":      len(productos_web),
        "total_tiendas":        len(tiendas),
        "tiendas_lista":        sorted(tiendas),
        "categories":           categories,
        "top_deals":            top_deals,
        "num_marcas":            num_marcas,
        "all_products_json":    json.dumps(all_search, ensure_ascii=False),
        "comparaciones_populares": comparaciones_populares or [],
        "tiendas_destacadas":   tiendas_destacadas,
        "enable_alertas":       ENABLE_ALERTAS,
    }

    html = template.render(**ctx)
    path = os.path.join(DOCS_DIR, "index.html")
    os.makedirs(DOCS_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}")


KEYWORDS_EXCLUIR = [
    "bicarbonato", "maltodextrina", "dextrosa",
    "muestra", "sample", "sachet", "monodosis",
]

# Productos que son packs/bundles: tienen precio pero no €/kg comparable
KEYWORDS_PACK = [
    "pack", "bundle", "combo", "regalo", "batidora", "shaker", "kit",
]

_PREPOSICIONES_ES = frozenset({
    'de', 'del', 'la', 'el', 'y', 'e', 'o', 'para', 'sin', 'con',
    'en', 'a', 'por', 'las', 'los', 'un', 'una', 'al', 'lo', 'que',
    'pero', 'ni', 'u',
})

_SIGLAS_CAPS = frozenset({
    'BCAA', 'BCAAS', 'CFM', 'HSN', 'ISO', 'MCT', 'ATP', 'EAA',
    'HMB', 'ZMA', 'GDA', 'ALA', 'CLA', 'HCL', 'HPLC', 'NOS',
    'DMAA', 'DMHA', 'THE', 'RPM', 'AAK', 'AAKG',
})


_UNIDADES = frozenset({'g', 'kg', 'ml', 'ud', 'G', 'Kg', 'KG', 'Ml', 'ML'})

# Tokens del sufijo (tras |▸→) que indican variante real del producto, no ruido
_VARIANTES_SUFIJO = frozenset({
    'isolate', 'aislado', 'aislada', 'cfm',
    'hydro', 'hidrolizado', 'hidrolizada',
    'clear', 'vegan', 'vegano', 'vegana', 'vegetal',
    'oats', 'avena',
    'micronizada', 'micronized', 'micronizado',
    'monodosis', 'sobres',
    'electrolitos', 'glutamina',
})


def _extraer_variante_sufijo(sufijo_raw: str, base: str) -> str:
    """Extrae del sufijo (tras |▸→) solo tokens que indican variante del producto.
    Descarta ruido: tienda, eslóganes, marca repetida, conteo de servicios.
    """
    sufijo = re.sub(r'[|▸→]', ' ', sufijo_raw).strip()
    base_lower = base.lower()
    chunks = []
    captured = ''

    # "Sin edulcorantes", "Sin azúcar", etc.
    for m in re.finditer(r'\bsin\s+\w+', sufijo, re.IGNORECASE):
        phrase = m.group()
        if phrase.lower() not in base_lower:
            chunks.append(phrase)
            captured += ' ' + phrase.lower()

    # "Creatina + Electrolitos", "Creatina + Glutamina", etc.
    for m in re.finditer(
        r'\b(?:creatina|electrolitos|glutamina)\s*\+\s*(?:l-)?(?:creatina|electrolitos|glutamina|cafeína)\b',
        sufijo, re.IGNORECASE
    ):
        phrase = m.group().strip()
        if phrase.lower() not in base_lower:
            chunks.append(phrase)
            captured += ' ' + phrase.lower()

    # "+ Creatina" / "+ Electrolitos" sueltos
    for m in re.finditer(
        r'\+\s*(?:l-)?(?:creatina|electrolitos|glutamina|cafeína)\b',
        sufijo, re.IGNORECASE
    ):
        phrase = m.group().strip()
        if phrase.lower() not in base_lower and phrase.lower() not in captured:
            chunks.append(phrase)
            captured += ' ' + phrase.lower()

    # "Sobres monodosis [Xg]" — indica formato especial
    m = re.search(
        r'\bsobres?\s+monodosis(?:\s+\d+[\.,]?\d*\s*(?:g|kg|ml))?\b',
        sufijo, re.IGNORECASE
    )
    if m:
        phrase = m.group().strip()
        chunks.append(phrase)
        captured += ' ' + phrase.lower()

    # Tokens variante sueltos (min 4 chars para evitar ruido de siglas cortas)
    for word in re.findall(r'\b[A-Za-záéíóúüñÁÉÍÓÚÜÑ]{4,}\b', sufijo):
        w_lower = word.lower()
        if w_lower in _VARIANTES_SUFIJO and w_lower not in captured and w_lower not in base_lower:
            chunks.append(word)
            captured += ' ' + w_lower

    # Peso/volumen (g, kg, ml) si el nombre base no lo tiene ya
    if not re.search(r'\b\d+[\.,]?\d*\s*(?:g|kg|ml)\b', base, re.IGNORECASE):
        peso_m = re.search(r'\b(\d+[\.,]?\d*\s*(?:g|kg|ml))\b', sufijo, re.IGNORECASE)
        if peso_m:
            chunks.append(peso_m.group(1).strip())

    # Formato de conteo (caps, tabs, packs, ud) si el nombre base no lo tiene
    if not re.search(r'\b\d+\s*(?:caps?|vcaps?|tabs?|packs?|ud)\b', base, re.IGNORECASE):
        fmt_m = re.search(r'\b(\d+\s*(?:caps?|vcaps?|tabs?|packs?|ud))\b', sufijo, re.IGNORECASE)
        if fmt_m:
            chunks.append(fmt_m.group(1).strip())

    return ' '.join(chunks).strip()


def limpiar_nombre_display(nombre: str) -> str:
    """
    Devuelve un nombre limpio para mostrar al usuario.
    No cambia nombre_normalizado (base de IDs y slugs).
    """
    # 1. Extraer variante del sufijo antes de cortarlo
    _sep_m = re.search(r'[|▸→](.*)', nombre, re.DOTALL)
    variante_extra = _extraer_variante_sufijo(_sep_m.group(1), nombre[:_sep_m.start()]) if _sep_m else ''

    # 2. Cortar sufijo (todo lo que sigue a | ▸ →)
    nombre = re.sub(r'\s*[|▸→].*$', '', nombre, flags=re.DOTALL).strip()

    # 3. Quitar sufijo de conteo pegado en el nombre base (ej. "120caps" al final)
    nombre = re.sub(r'\s+\d+(?:tabs|caps|vcaps|packs|ud)\s*$', '', nombre, flags=re.IGNORECASE)

    # 4. Añadir variante extraída si no estaba ya en el nombre base
    if variante_extra:
        n_lower = re.sub(r'\s+', '', nombre.lower())
        v_lower = re.sub(r'\s+', '', variante_extra.lower())
        if v_lower not in n_lower:
            nombre = nombre + ' ' + variante_extra

    # 5. Quitar peso duplicado al final: "200g 200g" → "200g"
    nombre = re.sub(
        r'(\b\d+[\.,]?\d*\s*(?:kg|g|ml)\b)(\s+\1)+',
        r'\1', nombre, flags=re.IGNORECASE
    )

    # 6. Espacio entre número y unidad: "1,5Kg" → "1,5 kg", "300g" → "300 g"
    nombre = re.sub(r'(\d)(kg|g|ml)\b', r'\1 \2', nombre, flags=re.IGNORECASE)
    # Normalizar mayúsculas de unidades
    nombre = re.sub(r'\b[Kk][Gg]\b', 'kg', nombre)
    nombre = re.sub(r'\b[Mm][Ll]\b', 'ml', nombre)
    nombre = re.sub(r'\bG\b', 'g', nombre)
    # Punto decimal → coma cuando el número va seguido de unidad: "1.2 kg" → "1,2 kg"
    # No toca números de versión (Evolate 2.0) porque no van seguidos de unidad
    nombre = re.sub(
        r'(\b\d+)\.(\d+)(\s*(?:kg|g|ml)\b)',
        lambda m: m.group(1) + ',' + m.group(2) + m.group(3),
        nombre, flags=re.IGNORECASE
    )

    # 7. Capitalización española solo si hay palabras TODO-MAYÚSCULAS (excluyendo siglas y unidades)
    words = nombre.split()
    has_allcaps = any(
        w.isupper() and len(w) > 3 and w not in _SIGLAS_CAPS and w.isalpha()
        for w in words
    )
    if has_allcaps:
        new_words = []
        for i, w in enumerate(words):
            w_lower = w.lower()
            is_unit = w_lower in ('g', 'kg', 'ml')
            # Palabras TODO-MAYÚSCULAS: preposiciones/conjunciones cortas (Y, E, O, A, ...)
            if w.isupper() and w.isalpha() and i > 0 and w_lower in _PREPOSICIONES_ES:
                new_words.append(w_lower)
            # Palabras TODO-MAYÚSCULAS largas (no sigla, no unidad)
            elif w.isupper() and len(w) > 3 and w not in _SIGLAS_CAPS and w.isalpha():
                new_words.append(w.capitalize())
            # Palabras con guión (ej. "pre-entreno", "PRE-WORKOUT"): capitalizar cada parte
            elif '-' in w and (not w[0].isupper() or w.replace('-', '').isupper()):
                partes = w.split('-')
                partes_cap = [
                    p.capitalize() if p and p.lower() not in _PREPOSICIONES_ES else p.lower()
                    for p in partes
                ]
                new_words.append('-'.join(partes_cap))
            # Palabras minúsculas que no son preposición ni unidad: capitalizar
            elif (not w[0].isupper() and i > 0 and w.isalpha()
                    and w_lower not in _PREPOSICIONES_ES and not is_unit):
                new_words.append(w.capitalize())
            else:
                new_words.append(w)
        nombre = ' '.join(new_words)

    # 8. Normalizar espacios múltiples
    nombre = re.sub(r'\s+', ' ', nombre).strip()

    return nombre

# ── Clasificación whey / vegana / otra ─────────────────────────────────────
# Prioridad: whey > vegana > otra > fallback whey

_WHEY_KW = re.compile(
    r"\b(whey|suero|isolate|isolac|isolada|aislada de suero|wpc|wpi"
    r"|hidrolizado de suero|evowhey|evolate|evobasic|evoexcel|evohydro"
    r"|impact whey|gold standard|iso|hydro|hydrolyzed|wheycore|cfm|protein.90)\b"
    r"|suero de leche",
    re.IGNORECASE,
)

_VEGANA_KW = re.compile(
    r"\b(soja|soy|guisante|pea|arroz|rice|vegan|vegetal|cáñamo|hemp"
    r"|garbanzo|calabaza|vegana|vegano|plant)\b",
    re.IGNORECASE,
)

_OTRA_KW = re.compile(
    r"\b(caseína|caseina|caseinato|casein|huevo|egg|albúmina|albumina"
    r"|claras|carne|beef|colágeno|colageno|collagen"
    r"|porridge|capuchino|latte|mocachino"
    r"|recuperador|recovery|sustituto|smoothie)\b"
    r"|aislado de proteína de leche|aislado de proteina de leche"
    r"|todo.en.uno|café proteico",
    re.IGNORECASE,
)

# Keywords de "otra" con prioridad sobre vegana (porridge, batidos, etc.)
# Evita que "Porridge de Arroz" vaya a vegana por "arroz"
_OTRA_FORCE_KW = re.compile(
    r"\b(porridge|capuchino|latte|mocachino|recuperador|recovery|sustituto|smoothie)\b"
    r"|todo.en.uno|café proteico",
    re.IGNORECASE,
)

# Dict de excepciones manuales: id_producto → subcategoria_proteina
# Para corregir clasificaciones automáticas incorrectas
_SUBCATEGORIA_EXCEPCIONES: dict[str, str] = {
    # Productos donde el clasificador automático falla (hydro/iso en nombre vegano)
    "evoclear-hydro-vegan-500g-desconocida": "vegana",
    "evoclear-hydro-vegan-hsn": "vegana",
}


def _subcategoria_proteina(nombre_display: str, nombre_norm: str, protein_subtype, prod_id: str, slug_pub: str = "") -> str:
    """
    Clasifica un producto de proteina-whey en:
    - "whey": suero, isolate, WPC, WPI, etc.
    - "vegana": soja, guisante, arroz, cáñamo, mezclas vegetales, etc.
    - "otra": caseína, huevo, carne, colágeno, etc.

    Si el ID o slug_publico está en _SUBCATEGORIA_EXCEPCIONES, usa esa clasificación.
    Si no encaja, cae en "whey" con aviso.
    """
    if prod_id in _SUBCATEGORIA_EXCEPCIONES:
        return _SUBCATEGORIA_EXCEPCIONES[prod_id]
    if slug_pub and slug_pub in _SUBCATEGORIA_EXCEPCIONES:
        return _SUBCATEGORIA_EXCEPCIONES[slug_pub]

    nombre = (nombre_display or nombre_norm or "").lower()
    subtype = (protein_subtype or "").lower()

    # 0. Caseína: prioridad explícita (hidrolizado de caseína → otra, no whey)
    if re.search(r"\b(caseína|caseina|caseinato|casein)\b", nombre, re.IGNORECASE):
        return "otra"

    # 1. Prioridad: whey
    if _WHEY_KW.search(nombre):
        return "whey"

    # 2. Por subtype explícito whey
    if subtype == "whey":
        return "whey"

    # 3a. Fuerza "otra" antes que vegana (porridge, batidos, recuperadores…)
    if _OTRA_FORCE_KW.search(nombre):
        return "otra"

    # 3b. Vegana: keywords en nombre o subtype vegetal
    if _VEGANA_KW.search(nombre) or subtype == "vegetal":
        return "vegana"

    # 4. Otra: huevo, carne, colágeno, etc., o subtypes conocidos
    if _OTRA_KW.search(nombre) or subtype in ("caseína", "caseina", "huevo", "carne", "secuencial"):
        return "otra"

    # 5. Fallback: whey con aviso
    print(f"  ⚠️  subcategoria_proteina sin clasificar → 'whey': {nombre_display or nombre_norm!r}")
    return "whey"


# Keywords que deben ir a "Otros productos" según la categoría
# (productos mal clasificados que distorsionan el ranking)
KEYWORDS_EXCLUIR_POR_CATEGORIA = {
    "proteina-whey": [
        "sustitut",          # cubre "sustituto" Y "sustitutivo" (ambas formas)
        "crema de arroz",
        "colágeno marino", "colageno", "collagen",
        "meal replacement",
        "arroz en polvo",
        "claras de huevo",   # producto líquido con alta proporción de agua; €/kg bajo estructural
    ],
    "pre-entreno": [
        "mug cake",          # mezcla de repostería, no es pre-workout
        "bebida energetica", "energy drink",
        "isomaltulosa", "palatinosa", "palatinose",  # carbohidrato a granel
        "aceite mct",        # grasa, no pre-workout
    ],
}


def _excluir_producto(p: dict) -> bool:
    """Devuelve True si el producto debe ir a 'Otros productos'."""
    if p.get("agotado") or p.get("sin_precio"):
        return True
    if p.get("id") in IDS_PRECIO_IMPOSIBLE:
        return True
    precio_kg = p.get("precio_por_kg_min")
    if not precio_kg or precio_kg == 0:
        return True
    # Excluir muestras/sachets por peso < 150 g (distorsionan el €/kg)
    peso = p.get("peso_kg")
    if peso and peso < 0.15:
        return True
    nombre_lower = p.get("nombre_normalizado", "").lower()
    if any(kw in nombre_lower for kw in KEYWORDS_EXCLUIR):
        return True
    # Exclusiones específicas por categoría
    cat = p.get("categoria", "")
    cat_kws = KEYWORDS_EXCLUIR_POR_CATEGORIA.get(cat, [])
    return any(kw in nombre_lower for kw in cat_kws)


IMG_PRODUCTOS_DIR = os.path.join(DOCS_DIR, "img", "productos")

MESES_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def _mes_anio_es(fecha_iso: str) -> str:
    """Convierte '2026-05-22' → 'mayo 2026'."""
    try:
        partes = fecha_iso.split("-")
        return f"{MESES_ES[int(partes[1]) - 1]} {partes[0]}"
    except Exception:
        return fecha_iso


MESES_ES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun",
                   "jul", "ago", "sep", "oct", "nov", "dic"]


def _fecha_corta_es(fecha_iso: str) -> str:
    """'2026-09-14' → '14 sep'."""
    try:
        partes = fecha_iso.split("-")
        dia = int(partes[2])
        mes = MESES_ES_CORTOS[int(partes[1]) - 1]
        return f"{dia} {mes}"
    except Exception:
        return fecha_iso


def _fecha_larga_es(fecha_iso: str) -> str:
    """'2026-09-04' → '4 de septiembre'."""
    try:
        partes = fecha_iso.split("-")
        dia = int(partes[2])
        mes = MESES_ES[int(partes[1]) - 1]
        return f"{dia} de {mes}"
    except Exception:
        return fecha_iso


def _img_local(producto_id: str, categoria: str, imagen_url: str | None = None) -> str:
    """Devuelve: webp local > imagen_url del CDN > placeholder SVG de categoría."""
    webp = os.path.join(IMG_PRODUCTOS_DIR, f"{producto_id}.webp")
    if os.path.exists(webp):
        return f"/img/productos/{producto_id}.webp"
    if imagen_url and "hsn_highlight.svg" not in imagen_url:
        return imagen_url
    return f"/img/productos/placeholder-{categoria}.svg"


def _tipo_proteina(producto: dict) -> str:
    """Clasifica una proteína en su tipo específico para ranking y alternativas.
    Usa subcategoria_proteina primero (ya calculado), luego keywords del nombre."""
    subcat = producto.get("subcategoria_proteina")
    nombre = (producto.get("nombre_display") or producto.get("nombre_normalizado") or "").lower()

    if subcat == "vegana":
        return "vegana"

    if subcat == "otra":
        if re.search(r'\bcase[ií]n', nombre):
            return "caseína"
        if re.search(r'\b(beef|carne|evobeef)\b', nombre):
            return "carne"
        if re.search(r'\b(huevo|egg|albúmina|albumina|claras)\b', nombre):
            return "huevo"
        return "otra"

    # Whey subtypes (clear antes de hidrolizada — evoclear tiene "clear" como subcadena)
    if "clear" in nombre:
        return "clear"
    if re.search(r'\b(hidrolizado|hydro|hidrolizada|hydrolyzed)\b', nombre):
        return "hidrolizada"
    if re.search(r'\b(isolate|isolada|aislada|wpi|cfm|isolac|evolate)\b', nombre):
        return "aislada"
    if re.search(r'\b(concentrad|wpc|concentrate|basic|evobasic|evowhey)\b', nombre):
        return "concentrada"
    return "whey"


def _tipo_preenterno(producto: dict) -> str:
    """Clasifica un pre-entreno por ingrediente o 'blend'."""
    nombre = (producto.get("nombre_display") or producto.get("nombre_normalizado") or "")
    n = nombre.lower()
    if re.search(r'\b(taurina|taurine)\b', n): return "taurina"
    if re.search(r'\b(beta.alanina|beta.alanine)\b', n): return "beta-alanina"
    if re.search(r'\b(citrulina|citrulline|citrulato)\b', n): return "citrulina"
    if re.search(r'\b(arginina|arginine|aakg)\b', n): return "arginina"
    if re.search(r'\b(ribosa|ribose|d.ribosa)\b', n): return "ribosa"
    if re.search(r'\b(glicerol|glycerol|glycopump|glicero)\b', n): return "glicerol"
    return "blend"


_MIXTO_KW = re.compile(
    r'\b(oats?|avena|gainer|collagen|col[aá]geno|\+\s*creatina|diet\s+whey)\b',
    re.I,
)


def _es_mixto(nombre: str) -> bool:
    """Devuelve True si el nombre indica una proteína mezclada (oats, gainer, colágeno, etc.)."""
    return bool(_MIXTO_KW.search(nombre))


def _tipo_producto(producto: dict) -> str | None:
    """Devuelve el tipo del producto para ranking y alternativas; None si no aplica."""
    cat = producto.get("categoria")
    if cat in ("proteina-whey", "proteina-vegana"):
        return _tipo_proteina(producto)
    if cat == "pre-entreno":
        return _tipo_preenterno(producto)
    return None


# ── Labels y títulos de sección para tipos de producto ──────────────────────

_TIPO_LABEL = {
    "clear":        "clear whey",
    "hidrolizada":  "hidrolizada",
    "aislada":      "aislada",
    "concentrada":  "whey concentrada",
    "caseína":      "caseína",
    "huevo":        "proteína de huevo",
    "carne":        "proteína de carne",
    "vegana":       "proteína vegana",
    "whey":         "whey",
    "taurina":      "taurina",
    "beta-alanina": "beta-alanina",
    "citrulina":    "citrulina",
    "arginina":     "arginina",
    "ribosa":       "ribosa",
    "glicerol":     "glicerol",
    "blend":        "mezcla pre-entreno",
}

_TIPO_SECCION_TITLE = {
    "clear":         "Otras clear whey",
    "hidrolizada":   "Otras hidrolizadas",
    "aislada":       "Otras aisladas",
    "concentrada":   "Otras whey concentradas",
    "caseína":       "Otras caseínas",
    "huevo":         "Otras proteínas de huevo",
    "carne":         "Otras proteínas de carne",
    "vegana":        "Otras proteínas veganas",
    "whey":          "Otras whey",
    "taurina":       "Otras taurinas",
    "beta-alanina":  "Otras beta-alaninas",
    "citrulina":     "Más citrulina",
    "arginina":      "Otras argininas",
    "ribosa":        "Más ribosa",
    "glicerol":      "Más glicerol",
    "blend":         "Otras mezclas pre-entreno",
}


def _ordinal_es(n: int) -> str:
    """Devuelve ordinal femenino español: 1 → '1.ª', 2 → '2.ª', etc."""
    return f"{n}.ª"


# ── Exclusión de productos sin página ───────────────────────────────────────

TIENDAS_CON_PAGINA = {"HSN", "MyProtein", "Hivital"}


def _url_avisame(p: dict) -> str | None:
    """
    Enlace de afiliado de un producto agotado, solo en tiendas afiliadas.

    La ficha de la tienda tiene botón de "avísame" y la visita llega con nuestro ID,
    así que si el usuario acaba comprando otra cosa allí la venta puede contar.
    Sin este enlace, quien busca un producto agotado vuelve a Google y entra
    directo en la tienda. En tiendas sin afiliación no se enlaza.
    """
    if not p.get("agotado"):
        return None
    tienda = p.get("tienda_mas_barata")
    if tienda not in TIENDAS_CON_PAGINA:
        return None
    for pr in p.get("precios", []):
        if pr.get("tienda") == tienda and pr.get("url_afiliado"):
            return pr["url_afiliado"]
    return None

_NO_PAGINA_IDS = {
    "caldo-proteico-de-pollo-en-polvo-500g-hsn",
    "claras-de-huevo-liquidas-1kg-hsn",
    "huevo-entero-en-polvo-500g-hsn",
    "proteina-de-guisante-texturizada-500g-hsn",
}

_NO_PAGINA_NOMBRES_KW = re.compile(
    r'\b(caldo\s+proteico|claras\s+de\s+huevo|huevo\s+entero\s+en\s+polvo|guisante\s+texturizada)\b',
    re.IGNORECASE
)


def _price_history_por_id(historial: list[dict], productos_web=None) -> dict:
    """Agrupa el historial de precios por producto_id.
    Devuelve {producto_id: [{fecha, precio, tienda}, ...]}.
    Si se pasan productos_web, los IDs legacy '-desconocida' se fusionan
    con los IDs actuales (p.ej. evobasic-whey-2kg-desconocida → evobasic-whey-2kg-hsn)."""
    by_id: dict[str, list] = {}
    for e in historial:
        by_id.setdefault(e["producto_id"], []).append(e)

    if productos_web:
        # Mapa base → IDs actuales (base = ID sin último segmento tras '-')
        base_to_ids: dict[str, list] = {}
        for p in productos_web:
            pid = p.get("id", "")
            parts = pid.rsplit("-", 1)
            if len(parts) == 2:
                base_to_ids.setdefault(parts[0], []).append(pid)

        for desconocida_id, entries in list(by_id.items()):
            if "-desconocida" not in desconocida_id:
                continue
            base = desconocida_id.replace("-desconocida", "")
            for current_id in base_to_ids.get(base, []):
                existing = {(e["fecha"], e["tienda"]) for e in by_id.get(current_id, [])}
                for e in entries:
                    if (e["fecha"], e["tienda"]) not in existing:
                        by_id.setdefault(current_id, []).append(e)

    return by_id


# Regex que elimina el token de peso de un ID de producto para obtener el slug-base
# solo cuando el token está inmediatamente antes de la marca/tienda al final
# Token de peso al final del ID: "-500g", "-1kg", "-2-5kg" (2,5 kg). El decimal solo existe
# en kg y no empieza por 0: así "bcaa-2-1-1-250g" es 250 g (no "1,250 g") y "evordx-2-0-1kg"
# es 1 kg (no "0,1 kg"). Antes de nov 2026 esos IDs se leían mal.
_TOKEN_PESO_ID = r'-(?:([1-9]\d*)-(\d{1,2})(?=kg)|(\d+))(g|kg)(?=-(?:hsn|myprotein|hivital|prozis|nutritienda|desconocida)(?:-\d+)?$)'
_STRIP_PESO_FROM_ID_RE = re.compile(_TOKEN_PESO_ID, re.IGNORECASE)
_SUFIJOS_TIENDA_ID = ("hsn", "myprotein", "hivital", "prozis", "nutritienda")


def _hist_by_slug(hist_by_id: dict) -> dict:
    """
    Agrupa el historial por slug-sin-peso (slug estable).
    Permite que al cambiar de formato (ej. 630g→600g), la historia acumulada siga
    asociada al mismo slug de página.
    """
    by_slug: dict[str, list] = {}
    for pid, entries in hist_by_id.items():
        slug_base = _STRIP_PESO_FROM_ID_RE.sub('', pid)
        by_slug.setdefault(slug_base, []).extend(entries)

    # Migrar entradas de claves '-desconocida' a '{raiz}-{tienda}'.
    # Cuando el historial es anterior a que se identificara la tienda del producto,
    # las entradas están bajo p.ej. 'impact-whey-protein-desconocida' pero el
    # producto actual usa 'impact-whey-protein-myprotein'.
    for slug in list(by_slug):
        if not slug.endswith("-desconocida"):
            continue
        raiz = slug[:-len("-desconocida")]
        for e in by_slug[slug]:
            tienda_sfx = (e.get("tienda") or "").lower()
            if tienda_sfx not in _SUFIJOS_TIENDA_ID:
                continue
            target = f"{raiz}-{tienda_sfx}"
            existing = {(x.get("fecha"), x.get("tienda")) for x in by_slug.get(target, [])}
            if (e.get("fecha"), e.get("tienda")) not in existing:
                by_slug.setdefault(target, []).append(e)

    # Deduplicar y ordenar
    for slug in by_slug:
        seen: set = set()
        uniq = []
        for e in by_slug[slug]:
            key = (e.get("fecha"), e.get("tienda"), e.get("precio"))
            if key not in seen:
                seen.add(key)
                uniq.append(e)
        by_slug[slug] = sorted(uniq, key=lambda e: e.get("fecha", ""))
    return by_slug


def _productos_con_pagina(productos_web: list[dict], hist_by_id: dict, hbs: dict | None = None) -> list[dict]:
    """
    Filtra productos que cumplen los criterios para tener página individual:
    - tienda_mas_barata en TIENDAS_CON_PAGINA
    - store_rating_count >= 20
    - al menos 5 fechas distintas en historial
    - precio_por_kg_min no None
    - nombre no en _NO_PAGINA_NOMBRES_KW
    - ID no en _NO_PAGINA_IDS
    Incluye agotados (con aviso en la página).
    """
    elegibles = []
    n_fechas_por_id: dict[str, int] = {}
    for p in productos_web:
        if (p.get("id") in _NO_PAGINA_IDS or p.get("slug_publico") in _NO_PAGINA_IDS
                or p.get("slug_producto") in _NO_PAGINA_IDS):
            continue
        if p.get("id") in IDS_PRECIO_SOSPECHOSO:
            continue
        nd = p.get("nombre_display", "")
        nn = p.get("nombre_normalizado", "")
        if _NO_PAGINA_NOMBRES_KW.search(nd) or _NO_PAGINA_NOMBRES_KW.search(nn):
            continue
        if p.get("tienda_mas_barata") not in TIENDAS_CON_PAGINA:
            continue
        if (p.get("store_rating_count") or 0) < 20:
            continue
        # Usar hist_by_slug para contar fechas (incluye historial de formatos anteriores)
        _slug_key = _STRIP_PESO_FROM_ID_RE.sub('', p.get("id", ""))
        historial = (hbs or hist_by_id).get(_slug_key if hbs else p["id"], [])
        n_fechas = len(set(e["fecha"] for e in historial if e.get("fecha")))
        if n_fechas < 5:
            continue
        if _precio_kg_referencia(p) is None:
            continue
        n_fechas_por_id[p["id"]] = n_fechas
        elegibles.append(p)

    # Dos productos con la misma URL de producto (mismo producto en dos formatos a la vez):
    # se queda el que tiene más historial, para que la URL no cambie de dueño entre builds.
    por_url: dict[tuple, dict] = {}
    for p in elegibles:
        clave = (_url_cat_producto(p), p.get("slug_producto"))
        actual = por_url.get(clave)
        if actual is None or n_fechas_por_id[p["id"]] > n_fechas_por_id[actual["id"]]:
            if actual is not None:
                print(f"  ⚠️  AVISO: misma URL de producto para {actual['id']} y {p['id']}; se queda {p['id']}")
            por_url[clave] = p
        else:
            print(f"  ⚠️  AVISO: misma URL de producto para {actual['id']} y {p['id']}; se queda {actual['id']}")
    return list(por_url.values())


def _precio_kg_referencia(p: dict) -> float | None:
    """
    €/kg con el que se compara el producto. Si está agotado, el build deja
    precio_por_kg_min a None; se usa el último precio conocido para que la página
    no desaparezca cada vez que la tienda se queda sin stock.
    """
    if p.get("precio_por_kg_min") is not None:
        return p["precio_por_kg_min"]
    if p.get("agotado") and p.get("precio_min") and p.get("peso_kg"):
        return round(float(p["precio_min"]) / float(p["peso_kg"]), 2)
    return None


def _producto_referencia(p: dict) -> dict:
    """Vista del producto con €/kg (y €/kg de proteína) del último precio si está agotado."""
    if p.get("precio_por_kg_min") is not None:
        return p
    kg = _precio_kg_referencia(p)
    porcentaje = p.get("porcentaje_proteina")
    return {
        **p,
        "precio_por_kg_min": kg,
        "precio_por_kg_proteina": round(kg / porcentaje, 2) if kg and porcentaje else None,
    }


def _url_cat_producto(p: dict) -> str:
    """Carpeta de la página de producto: los veganos van a /proteina-vegana/."""
    return "proteina-vegana" if p.get("subcategoria_proteina") == "vegana" else p.get("categoria", "")


_TIPOS_WHEY = {"clear", "hidrolizada", "aislada", "concentrada", "whey"}

# Etiquetas del texto de posición ("la 2.ª whey aislada más barata...")
_LABEL_POSICION = {
    "hidrolizada": "whey hidrolizada",
    "aislada":     "whey aislada",
}
_LABEL_CATEGORIA = {
    "creatina": "creatina",
    "bcaa":     "BCAA",
}
_LABELS_MASCULINOS = {"BCAA", "glicerol"}

_SECCION_CATEGORIA = {
    "creatina": "Otras creatinas",
    "bcaa":     "Otros BCAA",
}


def _nombre_prod(p: dict) -> str:
    return p.get("nombre_display") or p.get("nombre_normalizado", "")


def _pool_mismo_tipo(producto: dict, productos_web: list, metric_key: str,
                     ampliar_whey: bool = False, solo_afiliadas: bool = False) -> list[tuple]:
    """
    Productos comparables con `producto` según su tipo, con la métrica `metric_key`.
    Devuelve [(producto, otro_tipo)]. Excluye agotados, precios sospechosos y, en
    proteínas puras, mezclas (oats, gainer, colágeno...). Con ampliar_whey, una whey
    admite también otros tipos de whey (marcados como otro_tipo), nunca veganas,
    carne, huevo ni caseína.
    """
    cat = producto["categoria"]
    base_tipo = _tipo_producto(producto)
    es_proteina = cat in ("proteina-whey", "proteina-vegana")
    base_es_mixto = es_proteina and _es_mixto(_nombre_prod(producto))
    pool = []
    for p in productos_web:
        if p["categoria"] != cat or p.get("agotado") or p.get(metric_key) is None:
            continue
        if p.get("id") in IDS_PRECIO_SOSPECHOSO:
            continue
        if _NO_PAGINA_NOMBRES_KW.search(_nombre_prod(p)):
            continue
        if solo_afiliadas and p.get("tienda_mas_barata") not in TIENDAS_CON_PAGINA:
            continue
        if es_proteina and not base_es_mixto and p["id"] != producto["id"] and _es_mixto(_nombre_prod(p)):
            continue
        tipo = _tipo_producto(p)
        if base_tipo is None or tipo == base_tipo:
            pool.append((p, False))
        elif ampliar_whey and base_tipo in _TIPOS_WHEY and tipo in _TIPOS_WHEY:
            pool.append((p, True))
    return pool


def _niveles_comparacion(producto: dict, para_posicion: bool = False) -> list[tuple]:
    """
    Orden de preferencia para comparar un producto con otros: (métrica, ampliar_whey).
    Alternativas: primero el mismo tipo (por €/kg de proteína si el producto lo tiene,
    si no por €/kg) y, en whey, después el resto de tipos de whey.
    Posición: prioriza la métrica (€/kg de proteína) sobre el tipo, para que el ranking
    use la misma métrica que las alternativas cuando estas tiran de otros tipos de whey.
    """
    base_tipo = _tipo_producto(producto)
    usa_prot = bool(producto.get("precio_por_kg_proteina"))
    es_whey = base_tipo in _TIPOS_WHEY
    if para_posicion:
        niveles = [(m, a) for m in (["precio_por_kg_proteina"] if usa_prot else []) + ["precio_por_kg_min"]
                   for a in ([False, True] if es_whey else [False])]
    else:
        niveles = [(m, False) for m in (["precio_por_kg_proteina"] if usa_prot else []) + ["precio_por_kg_min"]]
        if es_whey:
            niveles += [(m, True) for m in (["precio_por_kg_proteina"] if usa_prot else []) + ["precio_por_kg_min"]]
    return niveles


# ── Posición en categoría ───────────────────────────────────────────────────

def _posicion_categoria(producto: dict, productos_web: list) -> dict | None:
    """
    Puesto del producto entre los de su mismo tipo (todas las tiendas), por €/kg de
    proteína si lo tiene y hay al menos 3 comparables; si no, por €/kg.
    Devuelve None si no hay un grupo de al menos 3.
    """
    if producto.get("id") in IDS_PRECIO_SOSPECHOSO or _tipo_producto(producto) == "otra":
        return None  # "otra" es un cajón de sastre (cafés, porridge, mezclas): no hay ranking justo
    elegido = None
    for metric_key, ampliar in _niveles_comparacion(producto, para_posicion=True):
        pool = [p for p, _ in _pool_mismo_tipo(producto, productos_web, metric_key, ampliar_whey=ampliar)]
        if len(pool) >= 3 and any(p["id"] == producto["id"] for p in pool):
            elegido = (metric_key, ampliar, pool)
            break
    if not elegido:
        return None
    metric_key, ampliar, pool = elegido

    ordenados = sorted(pool, key=lambda p: p[metric_key])
    pos = next(i + 1 for i, p in enumerate(ordenados) if p["id"] == producto["id"])

    base_tipo = _tipo_producto(producto)
    if ampliar:
        label = "whey"
    elif base_tipo:
        label = _LABEL_POSICION.get(base_tipo) or _TIPO_LABEL.get(base_tipo, base_tipo)
    else:
        label = _LABEL_CATEGORIA.get(producto["categoria"], producto["categoria"])
    metrica = "€/kg de proteína" if metric_key == "precio_por_kg_proteina" else "€/kg"
    if label in _LABELS_MASCULINOS:
        texto = f"el {pos}.º {label} más barato por {metrica} de los {len(pool)} que seguimos"
    else:
        texto = f"la {pos}.ª {label} más barata por {metrica} de las {len(pool)} que seguimos"

    return {
        "posicion":     pos,
        "total":        len(pool),
        "por_proteina": metric_key == "precio_por_kg_proteina",
        "tipo_label":   label,
        "texto":        texto,
    }


# ── Alternativas ────────────────────────────────────────────────────────────

def _alternativas(producto: dict, productos_web: list, n: int = 5, nc_prod: dict = None) -> list[dict]:
    """
    Hasta n alternativas de tiendas afiliadas, todas con la misma métrica y ordenadas
    de más barata a más cara. Se busca, por orden: mismo tipo por €/kg de proteína,
    mismo tipo por €/kg y, en whey, otros tipos de whey por €/kg (marcados "otro tipo").
    Un ingrediente suelto de pre-entreno solo se compara con el mismo ingrediente,
    aunque no haya ninguno.
    """
    pid = producto["id"]
    base_tipo = _tipo_producto(producto)
    if base_tipo == "otra":
        return []  # cajón de sastre: compararía cafés con porridge o caldo
    preent_ingrediente = producto["categoria"] == "pre-entreno" and base_tipo and base_tipo != "blend"
    niveles = [("precio_por_kg_min", False)] if preent_ingrediente else _niveles_comparacion(producto)

    elegido = None
    mejor = None
    for metric_key, ampliar in niveles:
        cands = [
            (p, otro) for p, otro in _pool_mismo_tipo(
                producto, productos_web, metric_key, ampliar_whey=ampliar, solo_afiliadas=True)
            if p["id"] != pid
        ]
        if len(cands) >= 3:
            elegido = (metric_key, cands)
            break
        if mejor is None or len(cands) > len(mejor[1]):
            mejor = (metric_key, cands)
    if elegido is None:
        elegido = mejor
    if not elegido or not elegido[1]:
        return []
    metric_key, cands = elegido
    metric_base = producto.get(metric_key)
    if not metric_base:
        return []
    label = "€/kg prot." if metric_key == "precio_por_kg_proteina" else "€/kg"

    def _fmt_pct(v: float) -> str:
        return f"{abs(v):.1f}".replace(".", ",") + " %"

    salida = []
    for p, otro in cands:
        valor = p[metric_key]
        diff_pct = round((valor - metric_base) / metric_base * 100, 1)
        diff_str = f"−{_fmt_pct(diff_pct)}" if diff_pct < 0 else f"+{_fmt_pct(diff_pct)}"
        url_afiliado_fallback = None
        for pr in p.get("precios", []):
            if pr.get("tienda") == p.get("tienda_mas_barata") and pr.get("url_afiliado"):
                url_afiliado_fallback = pr["url_afiliado"]
                break
        salida.append({
            **p,
            "_metric_val":           valor,
            "diff_pct":              diff_pct,
            "diff_str":              diff_str,
            "alt_metric_fmt":        f"{valor:.2f}".replace(".", ","),
            "alt_metric_label":      label,
            "otro_tipo":             otro,
            "url_afiliado_fallback": url_afiliado_fallback,
            "nc_nombre":             (nc_prod or {}).get(p.get("slug_producto", "")),
        })
    salida.sort(key=lambda a: a["_metric_val"])
    return salida[:n]


def _titulo_alternativas(producto: dict, alternativas: list) -> str:
    """Título de la sección de alternativas, en plural y según el tipo."""
    if any(a.get("otro_tipo") for a in alternativas):
        return "Otras proteínas whey"
    tipo = _tipo_producto(producto)
    if tipo:
        return _TIPO_SECCION_TITLE.get(tipo, "Alternativas similares")
    return _SECCION_CATEGORIA.get(producto["categoria"], "Alternativas similares")


def generar_categoria(env, cat_raw: str, cfg: dict, productos_web: list[dict], last_updated: str, slugs_comparacion: set | None = None, comparaciones_data: list | None = None, tiendas_afiliadas_cfg: list | None = None):
    """Genera docs/{slug}/index.html para una categoría."""
    template = env.get_template("category.html")

    source_slug = cfg.get("source_slug", cfg["slug"])
    subcategoria_filter = cfg.get("subcategoria")  # e.g. "vegana" para proteina-vegana

    prods_cat = [p for p in productos_web if p["categoria"] == source_slug]

    # Para categorías derivadas (proteina-vegana), filtrar por subcategoria_proteina
    if subcategoria_filter:
        prods_cat = [p for p in prods_cat if p.get("subcategoria_proteina") == subcategoria_filter]

    # Separar tabla principal de "Otros productos"
    prods_principales = [p for p in prods_cat if not _excluir_producto(p)]
    prods_otros       = [p for p in prods_cat if _excluir_producto(p)]

    # Para proteina-whey: mostrar solo los de subcategoria "whey" en la tabla principal;
    # las "otras proteínas" (caseína, huevo, carne) van en bloque separado.
    products_otras_proteinas = []
    if cfg["slug"] == "proteina-whey" and not subcategoria_filter:
        prods_whey_main  = [p for p in prods_principales if p.get("subcategoria_proteina") == "whey"]
        products_otras_proteinas = [
            p for p in prods_principales
            if p.get("subcategoria_proteina") == "otra"
        ]
        # Las veganas no van en ninguna de las dos secciones de la página whey
        prods_principales = prods_whey_main

    # Añadir tipo_proteina a whey y ruta de imagen local
    for p in prods_principales + products_otras_proteinas:
        p["img_src"] = _img_local(p["id"], source_slug, p.get("imagen_url"))
        if cfg["slug"] == "proteina-whey":
            p["tipo_proteina"] = _tipo_proteina(p)

    # Marcas únicas ordenadas
    marcas = sorted(set(p["marca"] for p in prods_principales if p.get("marca")))

    # Rango €/kg
    precios_kg = [p["precio_por_kg_min"] for p in prods_principales if p.get("precio_por_kg_min")]
    precio_kg_min = math.floor(min(precios_kg) * 10) / 10 if precios_kg else 0
    precio_kg_max = math.ceil(max(precios_kg) * 10) / 10 if precios_kg else 999

    # Ya vienen ordenados por precio_por_kg desde convertir_a_schema_web
    tiendas = sorted(set(
        pr["tienda"]
        for p in prods_cat
        for pr in p["precios"]
    ))

    # Mapa de slugs de comparación para esta categoría (para el JS del comparador)
    slugs_cat = {s for s in (slugs_comparacion or set())
                 if any(p["id"][:40] in s for p in prods_principales)}

    # Comparaciones de esta categoría (para bloque de enlaces estáticos)
    ids_cat = {p["id"] for p in prods_cat}
    prod_map = {p["id"]: p for p in productos_web}
    comparaciones_cat = []
    for par in (comparaciones_data or []):
        id_a, id_b = par.get("id_a", ""), par.get("id_b", "")
        if not (id_a in ids_cat or id_b in ids_cat):
            continue
        pa = prod_map.get(id_a)
        pb = prod_map.get(id_b)
        if not pa or not pb:
            continue
        sa = pa.get("slug_publico") or ""
        sb = pb.get("slug_publico") or ""
        if not sa or not sb:
            continue
        if sa > sb:
            sa, sb = sb, sa
        slug_par = f"{sa}-vs-{sb}"
        comparaciones_cat.append({
            "slug": slug_par,
            "nombre_a": pa.get("nombre_display") or pa["nombre_normalizado"],
            "nombre_b": pb.get("nombre_display") or pb["nombre_normalizado"],
        })
    comparaciones_cat = comparaciones_cat[:12]

    mes_anio = _mes_anio_es(last_updated)
    _anio = last_updated[:4]
    _seo_title_tpl = cfg.get("seo_title_tpl")
    _h1_seo_tpl = cfg.get("h1_seo_tpl")
    _seo_title = (
        _seo_title_tpl.format(anio=_anio) if _seo_title_tpl
        else cfg.get("seo_title")
        or f"Comparador de {cfg['display']} en España: precios €/kg actualizados | StackFit"
    )
    _h1_seo = _h1_seo_tpl.format(anio=_anio) if _h1_seo_tpl else None
    # Hivital no vende pre-entrenos
    _tiendas = "HSN, MyProtein y Nutritienda" if cfg["slug"] == "pre-entreno" else "HSN, MyProtein, Nutritienda e Hivital"
    _seo_desc  = cfg.get("seo_desc") or (
        f"Compara precios de {cfg['display']} de {_tiendas} "
        f"normalizados a €/kg. Encuentra la marca más barata en España. "
        f"Actualizado en {mes_anio}."
    )
    cat_ctx = {
        **cfg,
        "seo_title": _seo_title,
        "seo_desc":  _seo_desc,
        "h1_seo":    _h1_seo,
    }

    # Top 5 calidad-precio
    _top5_prods = [p for p in prods_principales if not p.get("agotado") and not p.get("sin_precio")]
    if cfg["slug"] == "proteina-whey" or cfg.get("subcategoria") == "vegana":
        _top5_sorted = sorted(_top5_prods, key=lambda p: p.get("precio_por_kg_proteina") or 9999)
        def _razon_prot(p):
            if p.get("precio_por_kg_proteina"):
                return f"{p['precio_por_kg_proteina']:.2f} €/kg proteína".replace('.', ',')
            return f"{p.get('precio_por_kg_min', 0):.2f} €/kg".replace('.', ',')
        for p in _top5_sorted[:5]:
            p["top5_razon"] = _razon_prot(p)
            p["top5_precio_label"] = f"{p['precio_por_kg_min']:.2f} €/kg".replace('.', ',') if p.get("precio_por_kg_min") else None
    else:
        _top5_sorted = sorted(_top5_prods, key=lambda p: p.get("precio_por_kg_min") or 9999)
        for p in _top5_sorted[:5]:
            pkg = p.get("precio_por_kg_min")
            p["top5_razon"] = f"{pkg:.2f} €/kg más barato".replace('.', ',') if pkg else "menor precio"
            p["top5_precio_label"] = f"{pkg:.2f} €/kg".replace('.', ',') if pkg else None
    top5 = _top5_sorted[:5]

    # Bloque "En tiendas colaboradoras": máx 3 productos de tiendas afiliadas,
    # máx 1 por tienda, con el mismo criterio de orden que el top 5.
    tiendas_colaboradoras = []
    _tiendas_afiliadas_nombres = {t["nombre"] for t in (tiendas_afiliadas_cfg or [])}
    if _tiendas_afiliadas_nombres:
        _pool_afil = [
            p for p in prods_principales
            if not p.get("agotado") and not p.get("sin_precio")
            and p.get("id") not in IDS_PRECIO_SOSPECHOSO
            and p.get("tienda_mas_barata") in _tiendas_afiliadas_nombres
        ]
        _usa_proteina = (cfg["slug"] == "proteina-whey" or cfg.get("subcategoria") == "vegana")
        _metric_afil = "precio_por_kg_proteina" if _usa_proteina else "precio_por_kg_min"
        _pool_afil_sorted = sorted(
            _pool_afil,
            key=lambda p: p.get(_metric_afil) or p.get("precio_por_kg_min") or 9999
        )
        _vistas_tienda: set = set()
        for p in _pool_afil_sorted:
            t = p.get("tienda_mas_barata")
            if t not in _vistas_tienda:
                pc = dict(p)
                pc["img_src"] = _img_local(p["id"], source_slug, p.get("imagen_url"))
                tiendas_colaboradoras.append(pc)
                _vistas_tienda.add(t)
            if len(tiendas_colaboradoras) == 3:
                break

    ctx = {
        **contexto_base(last_updated),
        "active_slug":             cfg["slug"],
        "cat":                     cat_ctx,
        "products":                prods_principales,
        "products_otros":          prods_otros,
        "products_otras_proteinas": products_otras_proteinas,
        "tiendas":                 tiendas,
        "marcas":                  marcas,
        "precio_kg_min":           precio_kg_min,
        "precio_kg_max":           precio_kg_max,
        "slugs_comparacion":       json.dumps(list(slugs_cat)),
        "comparaciones_cat":       comparaciones_cat,
        "top5":                    top5,
        "tiendas_colaboradoras":   tiendas_colaboradoras,
    }

    html = template.render(**ctx)

    outdir = os.path.join(DOCS_DIR, cfg["slug"])
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}  ({len(prods_cat)} productos)")


# ============================================================
# PASO 4b: Comparaciones producto vs producto
# ============================================================

def _peso_a_slug_token(peso_kg: float) -> str:
    """Devuelve el token de peso tal como aparece en el slug: 2.0→'2kg', 0.5→'500g', 2.88→'2-88kg'."""
    if peso_kg >= 1.0:
        if abs(peso_kg - round(peso_kg)) < 0.001:
            return f"{int(round(peso_kg))}kg"
        s = f"{peso_kg:.10g}"          # "2.88", "2.5"
        partes = s.split(".")
        return f"{partes[0]}-{partes[1]}kg"
    else:
        return f"{round(peso_kg * 1000)}g"


def _formato_peso(peso_kg: float) -> str:
    """Peso formateado en español para mostrar en el título: 2.0→'2 kg', 0.5→'500 g', 2.88→'2,88 kg'."""
    if peso_kg >= 1.0:
        if abs(peso_kg - round(peso_kg)) < 0.001:
            return f"{int(round(peso_kg))} kg"
        s = f"{peso_kg:.10g}"
        partes = s.split(".")
        return f"{partes[0]},{partes[1]} kg"
    else:
        return f"{round(peso_kg * 1000)} g"


def generar_slug_publico(nombre: str, marca: str) -> str:
    """
    Genera el slug público de un producto a partir de nombre y marca.
    Diferente del ID interno: sin 'desconocida', sin cortes a mitad de palabra.
    Se usa en las URLs de páginas de comparación, así que conserva el peso:
    cambiarlo cambiaría las URLs de comparación que ya posicionan.
    """
    base = slugify(nombre)
    # Eliminar la palabra 'desconocida' si aparece
    base = re.sub(r'-?desconocida-?', '-', base).strip('-')
    # Añadir marca si no está ya incluida en el base
    slug_marca = slugify(marca) if marca else ''
    if slug_marca and slug_marca not in base and slug_marca != 'desconocida':
        candidato = f"{base}-{slug_marca}"
    else:
        candidato = base
    # Truncar en límite de palabra (no cortar a mitad de token)
    if len(candidato) > 60:
        partes = candidato.split('-')
        resultado = ''
        for parte in partes:
            siguiente = f"{resultado}-{parte}" if resultado else parte
            if len(siguiente) <= 60:
                resultado = siguiente
            else:
                break
        candidato = resultado
    return candidato.strip('-')


def slug_sin_peso(slug: str, peso_kg: float | None) -> str:
    """
    Slug de la página de producto: el slug público sin el token de peso.
    Así la URL no cambia cuando la tienda cambia el formato más barato (630 g → 600 g).
    Primero quita el token del peso real (cubre decimales: '2-5kg', y versiones como
    '2-0-2kg' → '2-0'); después cualquier token entero que sobre ('…-2-5kg-5kg').
    """
    if peso_kg:
        token = _peso_a_slug_token(peso_kg)
        slug = re.sub(rf'-{re.escape(token)}(?=-|$)', '', slug)
    slug = re.sub(r'-\d+(?:g|kg)(?=-|$)', '', slug)
    return slug.strip('-')


def _compare_slug(pa: dict, pb: dict) -> str:
    """Slug único para el par, usando slug_publico. El menor alfabéticamente va primero."""
    sa = pa.get("slug_publico") or pa["id"][:40]
    sb = pb.get("slug_publico") or pb["id"][:40]
    if sa > sb:
        sa, sb = sb, sa
    return f"{sa}-vs-{sb}"


def _fmtc(val, d=2):
    """Número con coma decimal para texto visible en español: 19.49 → '19,49'."""
    return f"{val:.{d}f}".replace('.', ',')


def generar_veredicto(pa: dict, pb: dict) -> dict:
    """Calcula el ganador en cada métrica. side ∈ {'a','b', None}."""
    def _side(va, vb, menor_es_mejor=True):
        if va is None or vb is None:
            return None
        if menor_es_mejor:
            return "a" if va < vb else ("b" if vb < va else None)
        else:
            return "a" if va > vb else ("b" if vb > va else None)

    kg_a = pa.get("precio_por_kg_min")
    kg_b = pb.get("precio_por_kg_min")
    prot_a = pa.get("protein_per_serving_g")
    prot_b = pb.get("protein_per_serving_g")

    # Mejor precio €/kg. Si solo uno tiene stock, gana ese: el €/kg del otro es
    # un precio que ahora mismo no se puede pagar.
    oos_a = bool(pa.get("agotado") or pa.get("sin_precio"))
    oos_b = bool(pb.get("agotado") or pb.get("sin_precio"))
    side_kg = _side(kg_a, kg_b, menor_es_mejor=True)
    if oos_a != oos_b and (kg_b if oos_a else kg_a):
        side_kg = "b" if oos_a else "a"
        kg_disp = kg_b if oos_a else kg_a
        mejor_precio = {"side": side_kg, "valor": f"{_fmtc(kg_disp)} €/kg · el único con stock"}
    elif kg_a and kg_b and kg_a == kg_b:
        mejor_precio = {"side": None, "valor": "Empate"}
    elif kg_a and kg_b:
        ganador_kg = kg_a if side_kg == "a" else kg_b
        mejor_precio = {"side": side_kg, "valor": f"{_fmtc(ganador_kg)} €/kg"}
    else:
        mejor_precio = {"side": None, "valor": None}

    # Más proteína por dosis
    side_prot = _side(prot_a, prot_b, menor_es_mejor=False)
    if prot_a and prot_b:
        mejor_prot = {"side": side_prot, "valor": f"{max(prot_a, prot_b):.0f} g/dosis"}
    else:
        mejor_prot = {"side": None, "valor": None}

    # Mejor ratio proteína/€ (o solo precio si no hay proteína)
    if prot_a and prot_b and kg_a and kg_b:
        ratio_a = prot_a / kg_a
        ratio_b = prot_b / kg_b
        side_ratio = _side(ratio_a, ratio_b, menor_es_mejor=False)
        mejor_ratio = {"side": side_ratio, "valor": "Mayor g proteína por €"}
    elif kg_a and kg_b:
        mejor_ratio = {"side": side_kg, "valor": "Menor €/kg"}
    else:
        mejor_ratio = {"side": None, "valor": None}

    # Mejor valorado: usa store_rating (escala 0-5, homogeneizada en todos los scrapers)
    rat_a = pa.get("store_rating")
    rat_b = pb.get("store_rating")
    side_rat = _side(rat_a, rat_b, menor_es_mejor=False)
    if rat_a and rat_b:
        mejor_rat = {"side": side_rat, "valor": f"{_fmtc(max(rat_a, rat_b))} / 5"}
    else:
        mejor_rat = {"side": None, "valor": None}

    return {
        "mejor_precio":   mejor_precio,
        "mas_proteina":   mejor_prot,
        "mejor_valorado": mejor_rat,
        "mejor_ratio":    mejor_ratio,
    }


def generar_editorial(pa: dict, pb: dict) -> list:
    """Párrafos de texto editorial basados solo en datos objetivos."""
    parrafos = []
    kg_a = pa.get("precio_por_kg_min")
    kg_b = pb.get("precio_por_kg_min")

    na = html_mod.escape(pa.get("nombre_display") or pa["nombre_normalizado"])
    nb = html_mod.escape(pb.get("nombre_display") or pb["nombre_normalizado"])

    # Disponibilidad: avisar si algún producto está agotado o sin precio
    oos_a = pa.get("agotado") or pa.get("sin_precio")
    oos_b = pb.get("agotado") or pb.get("sin_precio")
    if oos_a or oos_b:
        if oos_a and not oos_b:
            frase = f"{na} está agotado ahora mismo"
            if kg_b:
                frase += f"; {nb} está disponible a {_fmtc(kg_b)} €/kg"
            parrafos.append(frase + ".")
        elif oos_b and not oos_a:
            frase = f"{nb} está agotado ahora mismo"
            if kg_a:
                frase += f"; {na} está disponible a {_fmtc(kg_a)} €/kg"
            parrafos.append(frase + ".")
        else:
            parrafos.append("Ambos productos están agotados actualmente.")

    if kg_a and kg_b:
        diff = abs(kg_a - kg_b)
        if diff > 0.01:
            barato = (na, _fmtc(kg_a)) if kg_a < kg_b else (nb, _fmtc(kg_b))
            caro   = (nb, _fmtc(kg_b)) if kg_a < kg_b else (na, _fmtc(kg_a))
            parrafos.append(
                f"Si buscas el mejor precio por kilogramo, <strong>{barato[0]}</strong> "
                f"es la opción más económica con <strong>{barato[1]} €/kg</strong>, "
                f"{_fmtc(diff)} €/kg menos que {caro[0]} ({caro[1]} €/kg)."
            )
        else:
            parrafos.append(
                f"Ambos productos tienen un precio por kilogramo muy similar: "
                f"<strong>{na}</strong> a {_fmtc(kg_a)} €/kg y "
                f"<strong>{nb}</strong> a {_fmtc(kg_b)} €/kg."
            )

    prot_a = pa.get("protein_per_serving_g")
    prot_b = pb.get("protein_per_serving_g")
    if prot_a and prot_b:
        diff_p = abs(prot_a - prot_b)
        if diff_p >= 1:
            mas  = (na, prot_a) if prot_a > prot_b else (nb, prot_b)
            menos = (nb, prot_b) if prot_a > prot_b else (na, prot_a)
            parrafos.append(
                f"En cuanto a proteína por dosis, <strong>{mas[0]}</strong> aporta "
                f"{mas[1]:.0f} g por toma frente a los {menos[1]:.0f} g de {menos[0]}, "
                f"una diferencia de {diff_p:.0f} g por servicio."
            )

    tipo_a = pa.get("protein_type")
    tipo_b = pb.get("protein_type")
    if tipo_a and tipo_b:
        if tipo_a != tipo_b:
            parrafos.append(
                f"Respecto al tipo de proteína, {na} es una whey "
                f"<strong>{tipo_a.lower()}</strong>, mientras que {nb} es "
                f"<strong>{tipo_b.lower()}</strong>."
            )
        else:
            parrafos.append(
                f"Ambos productos son proteína whey de tipo "
                f"<strong>{tipo_a.lower()}</strong>; la diferencia principal es el precio por kilogramo."
            )

    peso_a = pa.get("peso_kg")
    peso_b = pb.get("peso_kg")
    if peso_a and peso_b and abs(peso_a - peso_b) > 0.05:
        mayor = (na, peso_a) if peso_a > peso_b else (nb, peso_b)
        menor = (nb, peso_b) if peso_a > peso_b else (na, peso_a)
        parrafos.append(
            f"{mayor[0]} viene en un formato de {_fmtc(mayor[1])} kg "
            f"frente a los {_fmtc(menor[1])} kg de {menor[0]}. "
            f"El precio por kilogramo ya normaliza esta diferencia de tamaño."
        )

    # Tiendas disponibles
    tiendas_a = {pr["tienda"] for pr in pa.get("precios", [])}
    tiendas_b = {pr["tienda"] for pr in pb.get("precios", [])}
    solo_en_a = tiendas_a - tiendas_b
    solo_en_b = tiendas_b - tiendas_a
    if solo_en_a or solo_en_b:
        frases = []
        if solo_en_a:
            frases.append(f"{na} está disponible en {', '.join(sorted(solo_en_a))} pero no {nb}")
        if solo_en_b:
            frases.append(f"{nb} está disponible en {', '.join(sorted(solo_en_b))} pero no {na}")
        parrafos.append(". ".join(frases) + ".")

    if not parrafos:
        parrafos.append(
            f"Compara el precio por kilogramo de {na} y {nb} para "
            f"encontrar la opción que mejor se ajusta a tu presupuesto."
        )

    return parrafos


def generar_faq_comparacion(pa: dict, pb: dict) -> list:
    """3-4 preguntas FAQ generadas a partir de datos objetivos."""
    faqs = []
    na = pa.get("nombre_display") or pa["nombre_normalizado"]
    nb = pb.get("nombre_display") or pb["nombre_normalizado"]
    kg_a = pa.get("precio_por_kg_min")
    kg_b = pb.get("precio_por_kg_min")

    if kg_a and kg_b:
        diff = abs(kg_a - kg_b)
        barato, caro = (pa, pb) if kg_a < kg_b else (pb, pa)
        faqs.append({
            "q": f"¿Cuál es más barato, {na} o {nb}?",
            "a": (
                f"{barato.get('nombre_display') or barato['nombre_normalizado']} es más barato con "
                f"{_fmtc(barato['precio_por_kg_min'])} €/kg frente a "
                f"{_fmtc(caro['precio_por_kg_min'])} €/kg de {caro.get('nombre_display') or caro['nombre_normalizado']} "
                f"— una diferencia de {_fmtc(diff)} €/kg."
            ),
        })

    if not pa.get("agotado") and not pa.get("sin_precio") and pa.get("tienda_mas_barata") and pa.get("precio_min"):
        faqs.append({
            "q": f"¿Dónde comprar {na} al mejor precio?",
            "a": (
                f"El mejor precio de {na} está en {pa['tienda_mas_barata']}, "
                f"a {_fmtc(pa['precio_min'])} €."
            ),
        })

    if not pb.get("agotado") and not pb.get("sin_precio") and pb.get("tienda_mas_barata") and pb.get("precio_min"):
        faqs.append({
            "q": f"¿Dónde comprar {nb} al mejor precio?",
            "a": (
                f"El mejor precio de {nb} está en {pb['tienda_mas_barata']}, "
                f"a {_fmtc(pb['precio_min'])} €."
            ),
        })

    prot_a = pa.get("protein_per_serving_g")
    prot_b = pb.get("protein_per_serving_g")
    if prot_a and prot_b:
        mas = pa if prot_a >= prot_b else pb
        faqs.append({
            "q": f"¿Cuál tiene más proteína por dosis?",
            "a": (
                f"{mas['nombre_normalizado']} aporta más proteína por dosis: "
                f"{max(prot_a, prot_b):.0f} g por toma."
            ),
        })

    return faqs[:4]


def generar_pares_comparacion(
    productos_web: list,
    productos_previos_by_id: dict | None = None,
) -> tuple[dict, list, set]:
    """
    Carga los pares aprobados desde data/comparaciones.json.
    Devuelve (pares, ids_faltantes, slugs_degradados):
      - pares: {slug_par: (pa, pb)} para los pares que pueden generarse.
      - ids_faltantes: lista de IDs no encontrados en el catálogo actual.
      - slugs_degradados: slugs de pares que NO se pueden generar;
        calculados con productos_previos_by_id cuando están disponibles
        para que limpiar_comparar_dir() preserve esas páginas.
    """
    comparaciones_path = os.path.join(DATA_DIR, "comparaciones.json")
    if not os.path.exists(comparaciones_path):
        print("  ⚠️  data/comparaciones.json no encontrado — sin comparaciones")
        return {}, [], set()

    with open(comparaciones_path, encoding="utf-8") as f:
        comp_data = json.load(f)

    # Índice por id para lookup rápido
    by_id = {p["id"]: p for p in productos_web}
    pares: dict = {}
    ids_faltantes: list[str] = []
    slugs_degradados: set = set()

    # Índice URL → producto actual para alias por URL (productos renombrados)
    _url_to_producto: dict = {}
    for _p in productos_web:
        for _pr in _p.get("precios", []):
            _u = url_canonica(_pr.get("url_afiliado", ""))
            if _u:
                _url_to_producto[_u] = _p

    def _hacer_alias(missing_id: str, producto: dict) -> dict:
        """Crea una vista alias del producto que preserva el slug_publico del ID antiguo.
        Así la URL de la comparación no cambia aunque el producto haya sido renombrado.
        Solo se sobreescribe slug_publico si el ID antiguo no contiene 'desconocida'.
        _comparaciones_id preserva el ID original de comparaciones.json para lookups
        (ej. nombres_cortos.json que usa el ID de comparaciones, no el ID actual).
        """
        if "desconocida" in missing_id:
            return {**producto, "_comparaciones_id": missing_id}
        return {**producto, "slug_publico": missing_id, "_comparaciones_id": missing_id}

    def _alias_por_url(missing_id: str):
        """Devuelve el producto actual con la misma URL que el producto anterior, o None."""
        if not productos_previos_by_id:
            return None
        prev = productos_previos_by_id.get(missing_id)
        if not prev:
            return None
        for pr in prev.get("precios", []):
            # Sin ?variation=: el sabor enlazado puede cambiar entre builds
            u = url_canonica(pr.get("url_afiliado", ""))
            if u and u in _url_to_producto:
                alias = _url_to_producto[u]
                print(f"  [alias-url] {missing_id} → {alias['id']} ({u.split('/es/')[-1] if '/es/' in u else u})")
                return _hacer_alias(missing_id, alias)
        return None

    def _alias_por_nombre(missing_id: str):
        """Busca en productos actuales por tokens del nombre + marca del ID.
        Fallback cuando el ID ya no está en products.json anterior (ej. rename que lleva varios builds).
        Solo actúa si hay exactamente un candidato — ambigüedad → sin alias.
        El peso del ID (500g, 1kg, 908g…) debe coincidir con el del candidato.
        """
        partes = missing_id.rsplit("-", 1)
        if len(partes) != 2:
            return None
        name_slug, marca_slug = partes
        # Extraer peso del name_slug (ej. "500g", "1kg", "908g")
        peso_id = None
        for t in name_slug.split("-"):
            if re.match(r'^\d+(g|kg|ml|mg|l)$', t, re.IGNORECASE):
                peso_id = t.lower()
                break
        # Tokens del nombre: excluir gramajes y palabras vacías
        tokens = [t for t in name_slug.split("-")
                  if t and not re.match(r'^\d+(g|kg|ml|mg|l)?$', t, re.IGNORECASE)
                  and t not in ('de', 'la', 'el', 'en', 'y', 'con', 'sin')]
        if not tokens:
            return None
        candidatos = []
        for p in productos_web:
            nombre_lower = p.get("nombre_normalizado", "").lower()
            marca_lower = p.get("marca", "").lower()
            if marca_slug not in marca_lower and marca_lower not in marca_slug:
                continue
            if not all(t in nombre_lower for t in tokens):
                continue
            # Verificar coincidencia de peso si el ID lo especifica
            if peso_id is not None:
                if peso_id not in nombre_lower:
                    continue
            candidatos.append(p)
        if len(candidatos) == 1:
            alias = candidatos[0]
            print(f"  [alias-nombre] {missing_id} → {alias['id']}")
            return _hacer_alias(missing_id, alias)
        if len(candidatos) > 1:
            print(f"  [alias-nombre] {missing_id} → {len(candidatos)} candidatos, sin alias")
        return None

    # ID sin el peso → productos actuales. Cuando una tienda cambia el formato más barato
    # (MyProtein lo hace con cada rebaja) el ID cambia de peso; el alias por URL solo
    # funciona en el primer build tras el cambio, porque en el siguiente el ID viejo ya
    # no está en el products.json anterior y la comparativa desaparecía.
    _por_raiz: dict = {}
    for _p in productos_web:
        _por_raiz.setdefault(_STRIP_PESO_FROM_ID_RE.sub("", _p["id"]), []).append(_p)

    def _alias_por_raiz(missing_id: str):
        raiz = _STRIP_PESO_FROM_ID_RE.sub("", missing_id)
        if raiz == missing_id:
            return None  # el ID no tiene peso: no hay nada que ignorar
        candidatos = _por_raiz.get(raiz, [])
        # Si la raíz acaba en '-desconocida' y no hay candidatos directos,
        # buscar '{base}-{tienda}' para cada tienda conocida.
        if not candidatos and raiz.endswith("-desconocida"):
            base = raiz[:-len("-desconocida")]
            candidatos = []
            for sfx in _SUFIJOS_TIENDA_ID:
                candidatos.extend(_por_raiz.get(f"{base}-{sfx}", []))
        if len(candidatos) == 1:
            print(f"  [alias-raiz] {missing_id} → {candidatos[0]['id']}")
            return _hacer_alias(missing_id, candidatos[0])
        return None

    for par in comp_data.get("pares", []):
        id_a = par["id_a"]
        id_b = par["id_b"]
        pa = by_id.get(id_a)
        pb = by_id.get(id_b)

        # Fallback 1a: alias por URL del build anterior
        if pa is None:
            pa = _alias_por_url(id_a)
        if pb is None:
            pb = _alias_por_url(id_b)
        # Fallback 1b: alias por nombre+marca si el ID ya no está en products.json anterior
        if pa is None:
            pa = _alias_por_nombre(id_a)
        if pb is None:
            pb = _alias_por_nombre(id_b)
        # Fallback 1c: mismo producto con otro formato (ID igual salvo el peso)
        if pa is None:
            pa = _alias_por_raiz(id_a)
        if pb is None:
            pb = _alias_por_raiz(id_b)

        # Fallback 2: usar datos del build anterior marcados como agotados temporalmente
        if pa is None and productos_previos_by_id:
            prev = productos_previos_by_id.get(id_a)
            if prev:
                pa = {**prev, "agotado": True, "precio_por_kg_min": None, "_comparaciones_id": id_a}
        if pb is None and productos_previos_by_id:
            prev = productos_previos_by_id.get(id_b)
            if prev:
                pb = {**prev, "agotado": True, "precio_por_kg_min": None, "_comparaciones_id": id_b}

        if pa is None:
            ids_faltantes.append(id_a)
        if pb is None:
            ids_faltantes.append(id_b)
        if pa is None or pb is None:
            # Calcular slug del par degradado para preservar la página anterior
            if productos_previos_by_id is not None:
                pa_ref = pa or productos_previos_by_id.get(id_a)
                pb_ref = pb or productos_previos_by_id.get(id_b)
                if pa_ref and pb_ref:
                    slugs_degradados.add(_compare_slug(pa_ref, pb_ref))
            continue
        slug = _compare_slug(pa, pb)
        if slug not in pares:
            pares[slug] = (pa, pb)

    if ids_faltantes:
        ids_unicos = sorted(set(ids_faltantes))
        print(f"\n⚠️  AVISO: {len(ids_unicos)} ID(s) de comparaciones.json no encontrados en el catálogo:")
        for fid in ids_unicos:
            print(f"   • {fid}")
        print(f"  Los {len(slugs_degradados)} pares afectados se mantienen del build anterior.")

    print(f"   → {len(pares)} pares cargados desde comparaciones.json")
    return pares, ids_faltantes, slugs_degradados


def _slugs_comparaciones_existentes_para_ids(ids_faltantes: list) -> set:
    """
    Para IDs completamente irrecuperables (no en catálogo actual ni en products.json
    anterior), escanea docs/comparar/ buscando directorios cuyo nombre contenga la
    raíz del ID (sin el último token separado por '-', que suele ser la marca).
    Devuelve el conjunto de slugs a preservar.
    """
    comparar_dir = os.path.join(DOCS_DIR, "comparar")
    if not ids_faltantes or not os.path.isdir(comparar_dir):
        return set()
    slugs = set()
    for fid in ids_faltantes:
        # Quitar el último token (marca) para obtener la raíz del slug
        raiz = fid.rsplit("-", 1)[0]
        for entry in os.listdir(comparar_dir):
            html_path = os.path.join(comparar_dir, entry, "index.html")
            if raiz not in entry or not os.path.isfile(html_path):
                continue
            # Excluir páginas de redirección (meta-refresh)
            try:
                with open(html_path, "rb") as _hf:
                    cabecera = _hf.read(512).lower()
                if b"http-equiv" in cabecera and b"refresh" in cabecera:
                    continue
            except OSError:
                continue
            slugs.add(entry)
    if slugs:
        print(f"  [scan docs/comparar/] {len(slugs)} página(s) preservada(s) por raíz de ID irrecuperable:")
        for s in sorted(slugs):
            print(f"   • {s}")
    return slugs


def _nombre_seo(nombre: str) -> str:
    """Elimina gramaje (150g, 2kg, 500 ml…) y devuelve en sentence case."""
    limpio = re.sub(r'\s*\d+(?:[.,]\d+)?\s*(kg|g|ml)\b', '', nombre, flags=re.IGNORECASE).strip()
    titled = limpio.title()
    return re.sub(r"'([A-Z])", lambda m: "'" + m.group(1).lower(), titled)


def generar_comparaciones(env, productos_web: list, last_updated: str, productos_previos_by_id: dict | None = None) -> tuple[list, list]:
    """
    Genera docs/comparar/<slug>/index.html para cada par y docs/comparar/index.html.
    Devuelve (slugs_generados, ids_faltantes).
    """
    _nc_path = os.path.join(DATA_DIR, "nombres_cortos.json")
    _nombres_cortos: dict = {}
    if os.path.exists(_nc_path):
        with open(_nc_path, encoding="utf-8") as _f:
            _nombres_cortos = json.load(_f)

    pares, ids_faltantes, _ = generar_pares_comparacion(productos_web, productos_previos_by_id)
    n_total = len(pares)
    print(f"   → {n_total} pares en total")

    # Añadir img_src a cada producto que aparezca en comparaciones
    productos_idx = {p["id"]: p for p in productos_web}
    for p in productos_web:
        if "img_src" not in p:
            p["img_src"] = _img_local(p["id"], p["categoria"], p.get("imagen_url"))
        # img_src_abs: URL absoluta para JSON-LD (solo si es una ruta local o https)
        img = p.get("img_src", "")
        if img.startswith("/img/productos/") and "placeholder" not in img:
            p["img_src_abs"] = f"{SITE_URL}{img}"
        elif img.startswith("https://"):
            p["img_src_abs"] = img
        else:
            p["img_src_abs"] = None

    template = env.get_template("compare.html")

    # Índice de comparaciones por producto para "relacionadas"
    comp_por_id: dict = {}
    for slug, (pa, pb) in pares.items():
        entry = {
            "slug":    slug,
            "nombre_a": pa.get("nombre_display") or pa["nombre_normalizado"],
            "nombre_b": pb.get("nombre_display") or pb["nombre_normalizado"],
            "categoria": pa["categoria"],
        }
        comp_por_id.setdefault(pa["id"], []).append(entry)
        comp_por_id.setdefault(pb["id"], []).append(entry)

    slugs_generados = []
    for slug_par, (pa, pb) in pares.items():
        # Relacionadas: otras comparaciones de pa o pb (excluir la actual)
        rel_vistos = {slug_par}
        relacionadas = []
        for comp in comp_por_id.get(pa["id"], []) + comp_por_id.get(pb["id"], []):
            if comp["slug"] not in rel_vistos:
                relacionadas.append(comp)
                rel_vistos.add(comp["slug"])
        relacionadas = relacionadas[:6]

        pa["nombre_seo"] = _nombre_seo(pa.get("nombre_display") or pa["nombre_normalizado"])
        pb["nombre_seo"] = _nombre_seo(pb.get("nombre_display") or pb["nombre_normalizado"])

        pa["url_avisame"] = _url_avisame(pa)
        pb["url_avisame"] = _url_avisame(pb)

        veredicto  = generar_veredicto(pa, pb)
        editorial  = generar_editorial(pa, pb)
        faqs       = generar_faq_comparacion(pa, pb)

        ctx = {
            **contexto_base(last_updated),
            "active_slug":              "comparar",
            "producto_a":               pa,
            "producto_b":               pb,
            "nombre_corto_a":           _nombres_cortos.get(pa.get("_comparaciones_id") or pa["id"]),
            "nombre_corto_b":           _nombres_cortos.get(pb.get("_comparaciones_id") or pb["id"]),
            "slug_comparacion":         slug_par,
            "veredicto":                veredicto,
            "editorial":                editorial,
            "faqs":                     faqs,
            "comparaciones_relacionadas": relacionadas,
        }

        html_out = template.render(**ctx)
        outdir   = os.path.join(DOCS_DIR, "comparar", slug_par)
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, "index.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html_out)
        slugs_generados.append(slug_par)

    # ── Página índice ────────────────────────────────────
    template_idx = env.get_template("compare_index.html")

    # Top 20 populares: los pares con menor precio €/kg promedio
    def _avg_kg(slug):
        pa, pb = pares[slug]
        ka = pa.get("precio_por_kg_min") or 9999
        kb = pb.get("precio_por_kg_min") or 9999
        return (ka + kb) / 2

    pares_populares_slugs = sorted(pares.keys(), key=_avg_kg)[:20]
    pares_populares = [
        {
            "slug":      s,
            "nombre_a":  pares[s][0]["nombre_normalizado"],
            "nombre_b":  pares[s][1]["nombre_normalizado"],
            "marca_a":   pares[s][0].get("marca", ""),
            "marca_b":   pares[s][1].get("marca", ""),
            "categoria": pares[s][0]["categoria"],
            "precio_kg_a": pares[s][0].get("precio_por_kg_min"),
            "precio_kg_b": pares[s][1].get("precio_por_kg_min"),
        }
        for s in pares_populares_slugs
    ]

    # Datos para el selector dinámico (productos principales)
    prods_selector = [
        {
            "id":       p["id"],
            "nombre":   p["nombre_normalizado"],
            "marca":    p.get("marca", ""),
            "categoria": p["categoria"],
            "cat_display": p["categoria_display"],
            "peso_kg":  p.get("peso_kg"),
            "precio_kg": p.get("precio_por_kg_min"),
            "tienda":   p.get("tienda_mas_barata", ""),
            "img":      p.get("img_src") or _img_local(p["id"], p["categoria"], p.get("imagen_url")),
            "protein_type": p.get("protein_type"),
            "precios": [
                {
                    "tienda":  pr["tienda"],
                    "precio":  pr["precio_eur"],
                    "url":     pr["url_afiliado"],
                    "oferta":  pr["en_oferta"],
                }
                for pr in sorted(p["precios"], key=lambda x: x["precio_eur"])
            ],
        }
        for p in productos_web
        if not _excluir_producto(p)
    ]

    # Mapa slug_a-vs-slug_b → URL para que el JS pueda enlazar a la página pre-generada
    mapa_pares_json = json.dumps(
        {s: f"/comparar/{s}/" for s in slugs_generados},
        ensure_ascii=False,
    )

    ctx_idx = {
        **contexto_base(last_updated),
        "active_slug":         "comparar",
        "pares_populares":     pares_populares,
        "all_products_json":   json.dumps(prods_selector, ensure_ascii=False),
        "mapa_pares_json":     mapa_pares_json,
        "total_comparaciones": n_total,
    }

    html_idx = template_idx.render(**ctx_idx)
    outdir_idx = os.path.join(DOCS_DIR, "comparar")
    os.makedirs(outdir_idx, exist_ok=True)
    path_idx = os.path.join(outdir_idx, "index.html")
    with open(path_idx, "w", encoding="utf-8") as f:
        f.write(html_idx)

    print(f"✅ Generadas: {len(slugs_generados)} páginas de comparación")
    print(f"✅ Generado: {path_idx}")
    return slugs_generados, ids_faltantes


# ============================================================
# PASO 3b: Páginas de producto individuales
# ============================================================


_PESO_EN_ID_RE = _STRIP_PESO_FROM_ID_RE


def _peso_desde_id(producto_id: str) -> float | None:
    """Peso en kg del token del ID: '...-2-5kg-hsn' → 2.5, '...-500g-desconocida' → 0.5."""
    m = _PESO_EN_ID_RE.search(producto_id or "")
    if not m:
        return None
    entero_dec, decimal, entero, unidad = m.groups()
    valor = float(f"{entero_dec}.{decimal}") if entero_dec else float(entero)
    return valor if unidad.lower() == "kg" else valor / 1000


FACTOR_FORMATO_PARECIDO = 2   # en €/kg solo se comparan formatos de la mitad al doble de peso


def _stats_producto(producto: dict, historial: list) -> dict:
    """
    Estadísticas de precio de los últimos 90 días para el veredicto y el gráfico.

    El historial de una página junta todos los formatos que ha tenido el producto
    (cada formato tiene su propio ID), así que comparar euros entre entradas mezclaría
    botes de 250 g con botes de 1 kg. Por eso:
      - si hay al menos 5 fechas del formato actual, se compara en € solo con ese formato;
      - si no, se compara en €/kg (precio / peso de cada formato), pero solo con formatos
        de tamaño parecido (FACTOR_FORMATO_PARECIDO). Un bote de prueba de 300 g no se
        vende al mismo €/kg que uno de 2,25 kg: Essential Whey pasó en nov 2026 de sobres
        de 300-380 g a 26 €/kg a solo botes grandes a 43 €/kg, y la página decía "61 % por
        encima de lo habitual, puede merecer esperar" a un precio que no iba a volver.
    Solo cuenta la tienda que hoy es la más barata.
    """
    tienda = producto.get("tienda_mas_barata")
    peso = producto.get("peso_kg")
    precio_hoy = producto.get("precio_min")
    if not historial or not peso or precio_hoy is None:
        return {}

    corte = (datetime.now().date() - timedelta(days=90)).isoformat()
    entradas = [
        e for e in historial
        if e.get("tienda") == tienda and e.get("precio") is not None and e.get("fecha", "") >= corte
    ]

    def _peso_entrada(e):
        if e.get("producto_id") == producto["id"]:
            return peso
        return _peso_desde_id(e.get("producto_id"))

    mismo_formato = [
        e for e in entradas
        if (pe := _peso_entrada(e)) and abs(pe - peso) < 0.001
    ]
    if len({e["fecha"] for e in mismo_formato}) >= 5:
        modo = "eur"
        puntos = [(e["fecha"], float(e["precio"])) for e in mismo_formato]
        actual = float(precio_hoy)
    else:
        modo = "kg"
        puntos = [
            (e["fecha"], float(e["precio"]) / pe) for e in entradas
            if (pe := _peso_entrada(e)) and peso / FACTOR_FORMATO_PARECIDO <= pe <= peso * FACTOR_FORMATO_PARECIDO
        ]
        actual = float(precio_hoy) / peso
    # Un valor por día: el más bajo
    por_fecha: dict[str, float] = {}
    for fecha, valor in puntos:
        por_fecha[fecha] = min(valor, por_fecha.get(fecha, valor))
    if len(por_fecha) < 5:
        return {}
    serie = sorted(por_fecha.items())
    valores = [v for _, v in serie]

    import statistics as _stats_mod
    mediana = _stats_mod.median(valores)
    minimo = min(valores)
    fecha_min = min(f for f, v in serie if v == minimo)
    return {
        "modo":            modo,
        "unidad":          "€" if modo == "eur" else "€/kg",
        "precio_actual":   actual,
        "mediana":         round(mediana, 2),
        "minimo":          round(minimo, 2),
        "fecha_min":       fecha_min,
        "diff_vs_mediana": round((actual - mediana) / mediana * 100, 1) if mediana else None,
        "n_puntos":        len(serie),
        "precio_unico":    len({round(v, 2) for v in valores + [actual]}) == 1,
        "serie":           serie,
    }


def _veredicto_compra(stats: dict) -> str:
    """
    Frase del veredicto. En € si el historial del formato actual basta; si no, en €/kg
    y lo dice. Nunca mezcla formatos.
    """
    if not stats:
        return "Todavía no tenemos suficiente historial de precios para valorar este producto."

    def _fmt(v):
        return f"{v:.2f}".replace(".", ",")

    def _fmt_pct(v):
        return f"{abs(v):.1f}".replace(".", ",") + " %"

    por_kilo = stats["modo"] == "kg"
    unidad = stats["unidad"]
    actual = stats["precio_actual"]
    mediana = stats["mediana"]
    minimo = stats["minimo"]
    diff = stats["diff_vs_mediana"]
    inicio = f"Hoy sale a {_fmt(actual)} €/kg" if por_kilo else f"Hoy cuesta {_fmt(actual)} €"
    habitual = "su precio habitual por kilo" if por_kilo else "su precio habitual"
    nota_kilo = " Lo comparamos por kilo porque ha cambiado de formato en este tiempo." if por_kilo else ""

    if stats.get("precio_unico"):
        return f"{inicio}. No ha cambiado de precio en los últimos 90 días.{nota_kilo}"

    referencia = f"(mediana 90 días: {_fmt(mediana)} {unidad})"
    if diff is None or abs(diff) < 0.5:
        texto = f"{inicio}, igual que {habitual} {referencia}."
    elif diff <= -5:
        texto = f"{inicio}, un {_fmt_pct(diff)} por debajo de {habitual} {referencia}. Buen momento para comprar."
    elif diff >= 10:
        texto = f"{inicio}, un {_fmt_pct(diff)} por encima de {habitual} {referencia}. Puede merecer esperar."
    else:
        lado = "por debajo" if diff < 0 else "por encima"
        texto = f"{inicio}, un {_fmt_pct(diff)} {lado} de {habitual} {referencia}."

    if minimo < round(actual, 2):
        y, m, d = stats["fecha_min"].split("-")
        texto += f" Mínimo: {_fmt(minimo)} {unidad} el {d}/{m}."
    else:
        texto += " Es su precio más bajo de los últimos 90 días."
    return texto + nota_kilo


def _veredicto_agotado(producto: dict, stats: dict, hay_alternativas: bool) -> str:
    """Veredicto de un producto agotado: último precio y referencia del historial."""
    def _fmt(v):
        return f"{v:.2f}".replace(".", ",")

    tienda = producto.get("tienda_mas_barata", "la tienda")
    texto = f"Ahora mismo está agotado en {tienda}."
    if producto.get("precio_min"):
        texto += f" Su último precio fue {_fmt(float(producto['precio_min']))} €"
        if stats and stats.get("modo") == "eur":
            y, m, d = stats["fecha_min"].split("-")
            texto += (f" (mediana 90 días: {_fmt(stats['mediana'])} €; mínimo: "
                      f"{_fmt(stats['minimo'])} € el {d}/{m})")
        texto += "."
    if hay_alternativas:
        texto += " Abajo tienes alternativas parecidas con stock."
    return texto


def _svg_sparkline_producto(historial: list, w: int = 400, h: int = 80) -> str:
    """
    Genera un SVG de historial de precios sin librerías externas.
    Agrupa por fecha (media si hay varios en el mismo día), ordena cronológicamente.
    """
    if not historial:
        return ""

    from collections import defaultdict as _dd
    por_fecha: dict = _dd(list)
    for e in historial:
        if e.get("fecha") and e.get("precio") is not None:
            por_fecha[e["fecha"]].append(e["precio"])

    if len(por_fecha) < 2:
        return ""

    fechas_sorted = sorted(por_fecha.keys())
    puntos = [(f, sum(por_fecha[f]) / len(por_fecha[f])) for f in fechas_sorted]

    precios = [p for _, p in puntos]
    p_min = min(precios)
    p_max = max(precios)
    rango = p_max - p_min if p_max != p_min else 1.0

    pad = 6
    n = len(puntos)
    coords = []
    for i, (_, precio) in enumerate(puntos):
        x = pad + (w - 2 * pad) * i / (n - 1) if n > 1 else w / 2
        y = pad + (h - 2 * pad) * (1 - (precio - p_min) / rango)
        coords.append((round(x, 1), round(y, 1)))

    polyline = " ".join(f"{x},{y}" for x, y in coords)
    lx, ly = coords[-1]

    precio_actual = precios[-1]
    mediana = sorted(precios)[len(precios) // 2]
    color = "#22c55e" if precio_actual <= mediana else "#f97316"

    return (
        f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'xmlns="http://www.w3.org/2000/svg" aria-label="Historial de precios">'
        f'<polyline points="{polyline}" fill="none" stroke="{color}" '
        f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{lx}" cy="{ly}" r="4" fill="{color}"/>'
        f'</svg>'
    )


def _url_afiliado_producto(producto: dict) -> str | None:
    """Devuelve la URL de afiliado de la tienda más barata."""
    tienda = producto.get("tienda_mas_barata")
    for pr in producto.get("precios", []):
        if pr.get("tienda") == tienda and pr.get("url_afiliado"):
            return pr["url_afiliado"]
    return None


def _comparaciones_del_producto(producto_id: str, comparaciones: list) -> list:
    """Filtra comparaciones.json devolviendo los pares que incluyen este producto."""
    return [
        par for par in comparaciones
        if par.get("id_a") == producto_id or par.get("id_b") == producto_id
    ]


def generar_paginas_producto(env, productos_web: list[dict], last_updated: str,
                             hist_by_id: dict, comparaciones_data: list | None = None,
                             hist_by_slug: dict | None = None):
    """Genera docs/<categoria>/<slug_publico>/index.html para cada producto elegible."""
    template = env.get_template("producto.html")

    # Cargar nombres cortos (clave = slug_publico)
    _nc_prod: dict = {}
    _nc_path = os.path.join(DATA_DIR, "nombres_cortos.json")
    if os.path.exists(_nc_path):
        with open(_nc_path, encoding="utf-8") as _f:
            _nc_prod = json.load(_f)

    # Asegurar que todos los productos tienen img_src (para alternativas)
    for p in productos_web:
        if "img_src" not in p:
            p["img_src"] = _img_local(p["id"], p["categoria"], p.get("imagen_url"))
        img = p.get("img_src", "")
        if img.startswith("/img/productos/") and "placeholder" not in img:
            p["img_src_abs"] = f"{SITE_URL}{img}"
        elif img.startswith("https://"):
            p["img_src_abs"] = img
        else:
            p["img_src_abs"] = None

    prod_map = {p["id"]: p for p in productos_web}
    elegibles = [p for p in productos_web if p.get("pagina_url")]
    slugs_producto = []

    for p in elegibles:
        cat = p.get("categoria", "")
        url_cat = _url_cat_producto(p)
        slug_pub = p["slug_producto"]

        # Historial de todos los formatos del producto; _stats_producto decide si
        # compara en € (formato actual) o en €/kg.
        _slug_key = _STRIP_PESO_FROM_ID_RE.sub('', p.get("id", ""))
        historial = (hist_by_slug or hist_by_id).get(_slug_key if hist_by_slug else p["id"], [])
        stats = _stats_producto(p, historial)
        agotado = bool(p.get("agotado"))
        # Agotado: se compara con su último precio conocido y se ofrecen alternativas con stock
        p_ref = _producto_referencia(p)
        sparkline_svg = _svg_sparkline_producto(
            [{"fecha": f, "precio": v} for f, v in stats.get("serie", [])]
        )
        alternativas = _alternativas(p_ref, productos_web, nc_prod=_nc_prod)
        titulo_alternativas = _titulo_alternativas(p, alternativas)
        posicion = None if agotado else _posicion_categoria(p, productos_web)
        if agotado:
            veredicto = _veredicto_agotado(p, stats, bool(alternativas))
        else:
            veredicto = _veredicto_compra(stats)

        # Comparaciones enriquecidas con slug y nombres
        comparaciones_prod_raw = _comparaciones_del_producto(p["id"], comparaciones_data or [])
        comps_enriquecidas = []
        for par in comparaciones_prod_raw:
            pa = prod_map.get(par.get("id_a"))
            pb = prod_map.get(par.get("id_b"))
            if not pa or not pb:
                continue
            sa = pa.get("slug_publico") or ""
            sb = pb.get("slug_publico") or ""
            if not sa or not sb:
                continue
            if sa > sb:
                sa, sb = sb, sa
            comps_enriquecidas.append({
                "slug":     f"{sa}-vs-{sb}",
                "nombre_a": _nc_prod.get(pa.get("slug_producto", "")) or _nc_prod.get(pa["id"]) or pa.get("nombre_display") or pa["nombre_normalizado"],
                "nombre_b": _nc_prod.get(pb.get("slug_producto", "")) or _nc_prod.get(pb["id"]) or pb.get("nombre_display") or pb["nombre_normalizado"],
            })

        # Imagen
        img_src = _img_local(p["id"], cat, p.get("imagen_url"))
        img_src_abs = None
        if img_src.startswith("/img/productos/") and "placeholder" not in img_src:
            img_src_abs = f"{SITE_URL}{img_src}"
        elif img_src.startswith("https://"):
            img_src_abs = img_src

        url_afiliado = _url_afiliado_producto(p)
        url_avisame = _url_avisame(p)
        # Agotado: la alternativa más barata con stock en tienda afiliada ocupa el botón principal
        alternativa_stock = None
        if agotado:
            alternativa_stock = next(
                (a for a in alternativas
                 if a.get("url_afiliado_fallback") and a.get("precio_min")
                 and a.get("tienda_mas_barata") in TIENDAS_CON_PAGINA),
                None,
            )
        precio_fmt    = f"{p_ref['precio_por_kg_min']:.2f}".replace(".", ",") if p_ref.get("precio_por_kg_min") else None
        precio_eur_fmt = f"{p['precio_min']:.2f}".replace(".", ",") if p.get("precio_min") else None
        pkg_prot_fmt  = f"{p_ref['precio_por_kg_proteina']:.2f}".replace(".", ",") if p_ref.get("precio_por_kg_proteina") else None
        coste_mes_fmt = f"{p['coste_mes']:.2f}".replace(".", ",") if p.get("coste_mes") else None

        tienda = p.get("tienda_mas_barata", "")
        rating = p.get("store_rating")
        rating_count = p.get("store_rating_count")
        rating_fmt = f"{rating:.1f}".replace(".", ",") if rating else None

        # Nombre canónico: nombres_cortos.json (clave slug_producto) → nombre_display → normalizado
        nombre = _nc_prod.get(slug_pub) or (p.get("nombre_display") or p["nombre_normalizado"])
        marca = p.get("marca") or tienda
        # Evitar duplicar la marca si nombre_display ya la incluye al final: "Foo (HSN)" → "Foo"
        if not _nc_prod.get(slug_pub) and nombre.endswith(f"({marca})"):
            nombre = nombre[:-(len(marca) + 2)].strip()

        # SEO title: "{nombre} {peso} ({marca}): precio hoy, €/kg y valoraciones" (max 65 chars).
        # "valoraciones" y no "opiniones": la página enseña la nota y el número de valoraciones
        # de la tienda, no opiniones escritas.
        _peso_actual = p.get("peso_kg")
        _fmt = _formato_peso(_peso_actual) if _peso_actual else None
        _base = f"{nombre} {_fmt} ({marca})" if _fmt else f"{nombre} ({marca})"
        seo_title = f"{_base}: precio hoy, €/kg y valoraciones"
        if len(seo_title) > 65:
            seo_title = f"{_base}: €/kg y valoraciones"

        # Meta description con €/kg y valoración
        if agotado:
            _parts = [f"{nombre}: agotado ahora mismo en {tienda}. Último precio: {precio_eur_fmt} €"
                      + (f" ({precio_fmt} €/kg)." if precio_fmt else ".")]
        else:
            _parts = [f"{nombre} desde {precio_eur_fmt} €" if precio_eur_fmt else nombre]
            if precio_fmt:
                _parts[0] += f" ({precio_fmt} €/kg)"
            _parts[0] += f" en {tienda}."
        if pkg_prot_fmt:
            _parts.append(f"{pkg_prot_fmt} €/kg de proteína.")
        if rating_fmt and rating_count:
            _parts.append(f"{rating_fmt}/5 con {int(rating_count)} valoraciones en {tienda}.")
        seo_desc = " ".join(_parts)
        if len(seo_desc) > 160:
            seo_desc = seo_desc[:157] + "..."

        prod_url = f"/{url_cat}/{slug_pub}/"
        tipo = _tipo_producto(p)
        tipo_label = _TIPO_LABEL.get(tipo, "") if tipo else ""

        cat_cfg = next(
            (cfg for cfg in CATEGORIA_CONFIG.values() if cfg["slug"] == url_cat),
            None,
        )
        cat_display = cat_cfg["display"] if cat_cfg else url_cat.replace("-", " ").title()

        ctx = {
            **contexto_base(last_updated),
            "active_slug":       url_cat,
            "producto":          p,
            "nombre":            nombre,
            "marca":             marca,
            "tipo":              tipo,
            "tipo_label":        tipo_label,
            "seo_title":         seo_title,
            "seo_desc":          seo_desc,
            "prod_url":          prod_url,
            "cat_display":       cat_display,
            "cat_slug":          url_cat,
            "img_src":           img_src,
            "img_src_abs":       img_src_abs,
            "url_afiliado":      url_afiliado,
            "url_avisame":       url_avisame,
            "alternativa_stock": alternativa_stock,
            "tienda":            tienda,
            "precio_fmt":        precio_fmt,
            "precio_eur_fmt":    precio_eur_fmt,
            "pkg_prot_fmt":      pkg_prot_fmt,
            "coste_mes_fmt":     coste_mes_fmt,
            "rating_fmt":        rating_fmt,
            "rating_count":      rating_count,
            "stats_90d":         stats,
            "veredicto":         veredicto,
            "sparkline_svg":     sparkline_svg,
            "alternativas":      alternativas,
            "titulo_alternativas": titulo_alternativas,
            "posicion":          posicion,
            "comparaciones_prod": comps_enriquecidas,
            "agotado":           p.get("agotado", False),
            "noindex":           PRODUCTO_NOINDEX,
        }

        html_out = template.render(**ctx)
        outdir = os.path.join(DOCS_DIR, url_cat, slug_pub)
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, "index.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html_out)
        slugs_producto.append(f"/{url_cat}/{slug_pub}/")

    print(f"✅ Generadas: {len(slugs_producto)} páginas de producto")
    return slugs_producto


# ============================================================
# PASO 4: Sitemap y robots.txt
# ============================================================

# ============================================================
# PÁGINAS LEGALES Y SOBRE NOSOTROS
# ============================================================

PAGINAS_LEGALES = [
    {
        "slug":          "aviso-legal",
        "title":         "Aviso Legal",
        "meta_desc":     "Aviso legal de StackFit, comparador de precios de suplementos fitness en España.",
        "sitemap_priority": "0.3",
        "updated":       "2026-04-13",
        "content": """
<h2>Titular del sitio web</h2>
<p>En cumplimiento de la Ley 34/2002 de Servicios de la Sociedad de la Información y del Comercio Electrónico (LSSI-CE), se informa que el presente sitio web <strong>stackfit.es</strong> es titularidad de:</p>
<ul>
  <li><strong>Nombre:</strong> Javier</li>
  <li><strong>Email de contacto:</strong> Próximamente habrá un email de contacto disponible</li>
  <li><strong>Web:</strong> https://stackfit.es</li>
</ul>

<h2>Objeto del sitio</h2>
<p>StackFit es un comparador de precios de suplementos deportivos (proteína whey, creatina, BCAA y pre-entreno) disponibles en el mercado español. La finalidad del sitio es facilitar al usuario la comparación de precios entre distintas tiendas online, normalizando el coste por kilogramo para que la comparación sea justa independientemente del formato del producto.</p>
<p>StackFit no es una tienda online, no vende productos ni interviene en los procesos de compra. Las transacciones se realizan directamente entre el usuario y la tienda correspondiente.</p>

<h2>Propiedad intelectual</h2>
<p>El diseño, código fuente, textos editoriales y estructura del sitio son propiedad de Javier. Los nombres de productos, marcas y logotipos que aparecen en el comparador son propiedad de sus respectivos titulares (HSN, MyProtein, Nutritienda, Hivital, etc.) y se muestran únicamente con fines informativos y comparativos.</p>
<p>Los precios, nombres de producto y demás datos comerciales son extraídos de fuentes públicas y pueden estar sujetos a derechos de sus respectivos propietarios.</p>

<h2>Exclusión de responsabilidad</h2>
<p>Los precios mostrados en StackFit se obtienen de forma automática y pueden no reflejar en todo momento el precio real de venta en cada tienda. Los precios pueden variar sin previo aviso por parte de las tiendas. StackFit no garantiza la exactitud de los precios ni la disponibilidad de los productos.</p>
<p>El usuario debe verificar el precio final en la página de la tienda antes de realizar cualquier compra. StackFit no asume responsabilidad por las transacciones realizadas en sitios web de terceros.</p>

<h2>Modelo de ingresos</h2>
<p>StackFit participa en programas de afiliación (Awin, entre otros). Algunos de los enlaces mostrados son enlaces de afiliado: si el usuario realiza una compra a través de ellos, StackFit puede recibir una pequeña comisión sin coste adicional para el comprador. Esto no influye en la ordenación de los resultados, que se basa exclusivamente en el precio por kilogramo.</p>

<h2>Legislación aplicable</h2>
<p>Este aviso legal se rige por la legislación española. Cualquier controversia derivada del uso del sitio web se someterá a los juzgados y tribunales competentes conforme a la normativa española aplicable.</p>
""",
    },
    {
        "slug":          "privacidad",
        "title":         "Política de Privacidad",
        "meta_desc":     "Política de privacidad de StackFit. Información sobre el tratamiento de datos y cookies.",
        "sitemap_priority": "0.3",
        "updated":       "2026-04-13",
        "content": """
<h2>Responsable del tratamiento</h2>
<p>El responsable del tratamiento de los datos es <strong>Javier</strong>, contactable en Próximamente habrá un email de contacto disponible.</p>

<h2>Datos que se recogen</h2>
<p>StackFit <strong>no recoge ningún dato personal</strong> de sus usuarios de forma directa. El sitio no dispone de formularios de registro, áreas privadas, ni funcionalidades que requieran identificación del usuario.</p>
<p>Sin embargo, al navegar por StackFit pueden generarse registros técnicos en el servidor (dirección IP, navegador, páginas visitadas, hora de acceso) de forma anónima y agregada, gestionados por GitHub Pages como proveedor de alojamiento.</p>

<h2>Cookies y tecnologías de seguimiento</h2>
<p>StackFit <strong>no utiliza cookies propias</strong> de ningún tipo (analíticas, de marketing ni funcionales).</p>
<p>No obstante, los servicios de terceros vinculados al sitio pueden establecer sus propias cookies:</p>
<ul>
  <li><strong>Google Search Console:</strong> utilizado para monitorizar la presencia del sitio en resultados de búsqueda. Puede implicar el procesamiento de datos de navegación por parte de Google. Consulta la <a href="https://policies.google.com/privacy" target="_blank" rel="noopener">política de privacidad de Google</a>.</li>
  <li><strong>Awin (programa de afiliados):</strong> los enlaces de afiliado pueden contener identificadores de seguimiento que permiten a Awin registrar si una compra se ha originado desde StackFit. Consulta la <a href="https://www.awin.com/es/privacidad" target="_blank" rel="noopener">política de privacidad de Awin</a>.</li>
  <li><strong>Tiendas vinculadas</strong> (HSN, MyProtein, Nutritienda, Hivital): al hacer clic en un enlace y acceder a su web, quedarás sujeto a sus propias políticas de privacidad y cookies.</li>
</ul>

<h2>Base legal del tratamiento</h2>
<p>El funcionamiento del sitio se basa en el interés legítimo del titular para ofrecer un servicio de información y comparación de precios (art. 6.1.f del RGPD). No se realiza ningún tratamiento de datos personales que requiera consentimiento explícito.</p>

<h2>Derechos de los usuarios</h2>
<p>En la medida en que pudiera existir algún tratamiento de datos personales, los usuarios tienen derecho a ejercer los derechos de acceso, rectificación, supresión, oposición, limitación y portabilidad, contactando a Próximamente habrá un email de contacto disponible. También pueden presentar una reclamación ante la Agencia Española de Protección de Datos (<a href="https://www.aepd.es" target="_blank" rel="noopener">aepd.es</a>).</p>

<h2>Cambios en esta política</h2>
<p>Esta política puede actualizarse para reflejar cambios en el funcionamiento del sitio o en la normativa aplicable. Se indicará la fecha de última actualización al inicio de esta página.</p>
""",
    },
    {
        "slug":          "como-financiamos",
        "title":         "Cómo financiamos StackFit",
        "meta_desc":     "StackFit es un comparador gratuito financiado por comisiones de afiliación. Así funciona y por qué no afecta a los resultados.",
        "sitemap_priority": "0.4",
        "updated":       None,
        "content": """
<h2>Qué es un programa de afiliación</h2>
<p>Algunas tiendas de suplementos tienen programas de afiliados: cuando alguien llega a su web a través de un enlace con nuestro identificador y realiza una compra, nos pagan una pequeña comisión. Para ti el precio es exactamente el mismo, sin coste adicional.</p>

<h2>Con qué tiendas colaboramos</h2>
<p>Actualmente StackFit tiene acuerdo de afiliación activo con:</p>
<ul>
  <li><strong>HSN Store</strong> — ID de afiliado: JORTIGOSA</li>
  <li><strong>MyProtein</strong> — a través de la red Awin</li>
  <li><strong>Hivital</strong> — a través de la red Awin</li>
</ul>
<p>Con Nutritienda no tenemos acuerdo: mostramos sus precios para que la comparación sea más completa, y no cobramos nada si compras allí.</p>

<h2>¿Influye en los resultados?</h2>
<p><strong>No.</strong> La ordenación de los productos es siempre por precio por kilogramo, de menor a mayor, independientemente de con qué tienda tengamos acuerdo. Un producto de HSN puede aparecer más caro que uno de MyProtein en el ranking si efectivamente lo es.</p>
<p>El único sitio donde la afiliación influye visualmente es en la sección "Nuestras tiendas recomendadas" de la portada y en las páginas de tienda, donde mostramos un subconjunto de los productos de cada tienda afiliada. Pero incluso ahí, el precio mostrado es el real y los enlaces son honestos.</p>

<h2>Por qué existe StackFit</h2>
<p>StackFit empezó como un proyecto personal para no tener que abrir cuatro pestañas distintas al comprar proteína. No hay publicidad de display, no hay banners, no hay datos de usuario vendidos a terceros. Los ingresos vienen exclusivamente de las comisiones de afiliación, y solo cuando alguien compra algo que realmente quería comprar.</p>
""",
    },
    {
        "slug":          "sobre-nosotros",
        "title":         "Sobre Nosotros",
        "meta_desc":     "Qué es StackFit, cómo funciona y quién hay detrás. Un comparador honesto de suplementos fitness en España.",
        "sitemap_priority": "0.5",
        "updated":       None,
        "content": """
<h2>Qué es StackFit</h2>
<p>StackFit es un comparador de precios de suplementos deportivos en España. Compara proteína whey, creatina, BCAA y pre-entreno entre HSN, MyProtein, Nutritienda e Hivital, ordenando los resultados por precio por kilogramo para que la comparación sea justa independientemente del tamaño del bote.</p>
<p>La idea es simple: que no tengas que abrir cuatro pestañas distintas y hacer cálculos mentales para saber qué bote de proteína sale más barato por gramo.</p>

<h2>Cómo funciona</h2>
<p>Varios días a la semana, unos scrapers automáticos recorren las páginas de cada tienda, extraen los precios y los normalizan a euros por kilogramo. Los resultados se publican en el sitio de forma automática, sin intervención manual en los precios.</p>
<p>El proceso completo — desde el scraping hasta la web publicada — está construido en Python y corre en local. No hay base de datos, no hay servidor: el resultado es HTML estático servido desde GitHub Pages.</p>

<h2>Quién lo hace</h2>
<p>Soy Javier, estudiante de Ingeniería Matemática y aficionado al fitness. Empecé este proyecto porque compraba suplementos con frecuencia y no encontraba una herramienta que comparara precios en el mercado español de forma honesta y normalizada por kilogramo. Así que la construí.</p>
<p>StackFit es un proyecto personal. No hay equipo, no hay inversión, no hay oficina. Hay código, tiempo libre y ganas de que la herramienta sea útil.</p>

<h2>Modelo de negocio</h2>
<p>Algunos de los enlaces del sitio son enlaces de afiliado: si compras a través de ellos, recibo una pequeña comisión sin que te cueste nada extra. Esto es lo que permite mantener el proyecto activo. La ordenación de los resultados es siempre por precio por kilogramo, no por comisión.</p>
<p>Cualquier pregunta o sugerencia: Próximamente habrá un email de contacto disponible.</p>
""",
    },
]


def generar_pagina_legal(env, pagina: dict, last_updated: str):
    """Genera docs/{slug}/index.html para una página legal o informativa."""
    template = env.get_template("legal.html")
    ctx = {
        **contexto_base(last_updated),
        "page_title":    pagina["title"],
        "page_meta_desc": pagina["meta_desc"],
        "page_slug":     pagina["slug"],
        "page_content":  pagina["content"],
        "page_updated":  pagina.get("updated"),
    }
    html = template.render(**ctx)
    outdir = os.path.join(DOCS_DIR, pagina["slug"])
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}")


def generar_test(env, productos_web: list[dict], last_updated: str):
    """Genera docs/test/index.html — test/quiz interactivo de recomendación."""
    template = env.get_template("test.html")

    # Solo productos principales (con precio/kg y sin muestras/sachets)
    productos_main = [p for p in productos_web if not _excluir_producto(p)]

    # Schema slim para el JS client-side
    products_for_js = []
    for p in productos_main:
        products_for_js.append({
            "id":                 p["id"],
            "nombre_normalizado": p["nombre_normalizado"],
            "categoria":          p["categoria"],
            "marca":              p.get("marca", ""),
            "peso_kg":            p.get("peso_kg"),
            "precio_por_kg_min":  p.get("precio_por_kg_min"),
            "precios": [
                {
                    "tienda":           pr["tienda"],
                    "precio_eur":       pr["precio_eur"],
                    "url_afiliado":     pr["url_afiliado"],
                    "en_oferta":        pr["en_oferta"],
                    "precio_original":  pr.get("precio_original"),
                }
                for pr in p["precios"]
            ],
        })

    ctx = {
        **contexto_base(last_updated),
        "active_slug":    "test",
        "products_json":  json.dumps(products_for_js, ensure_ascii=False),
        "products_count": len(products_for_js),
    }

    html = template.render(**ctx)
    outdir = os.path.join(DOCS_DIR, "test")
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}  ({len(products_for_js)} productos)")


def cargar_tiendas_afiliadas() -> list[dict]:
    """Carga data/tiendas_afiliadas.json."""
    path = os.path.join(DATA_DIR, "tiendas_afiliadas.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def seleccionar_destacados(tienda_cfg: dict, productos_web: list[dict], n: int = 6) -> list[dict]:
    """
    Devuelve hasta n productos destacados de una tienda.
    Orden por defecto: 1 producto por categoría (el más barato por precio total en esa tienda),
    luego rellena con los más baratos globales de la tienda.
    Si 'productos_destacados' está relleno en el config, usa ese orden manual.
    """
    nombre_tienda = tienda_cfg["nombre"]
    ids_manual = tienda_cfg.get("productos_destacados", [])

    # No usa _excluir_producto (precio_por_kg_min puede ser None), pero sí excluye agotados/sin_precio
    prods_tienda = [
        p for p in productos_web
        if not p.get("agotado") and not p.get("sin_precio")
        and any(pr["tienda"] == nombre_tienda for pr in p["precios"])
    ]

    def precio_tienda(p):
        for pr in p["precios"]:
            if pr["tienda"] == nombre_tienda:
                return pr["precio_eur"]
        return 9999

    if ids_manual:
        id_map = {p["id"]: p for p in prods_tienda}
        return [id_map[id_] for id_ in ids_manual if id_ in id_map][:n]

    if nombre_tienda == "HSN":
        _excluir_hsn = {
            "bicarbonato de sodio", "ácido málico", "claras de huevo",
            "cafeína natural", "crema de arroz proteica",
        }
        prods_tienda_hsn = [
            p for p in prods_tienda
            if p.get("categoria") in {"proteina-whey", "creatina"}
            and not any(ex in p.get("nombre_normalizado", "").lower() for ex in _excluir_hsn)
        ]
        prods_tienda_hsn.sort(
            key=lambda p: -(p.get("store_rating_count") or 0)
        )
        return prods_tienda_hsn[:n]

    # Default: uno por categoría (más barato total), luego rellena con los más baratos
    categorias = list(dict.fromkeys(p["categoria"] for p in prods_tienda))
    seleccionados = []
    ids_selec = set()
    for cat in categorias:
        prods_cat = sorted([p for p in prods_tienda if p["categoria"] == cat], key=precio_tienda)
        if prods_cat:
            seleccionados.append(prods_cat[0])
            ids_selec.add(prods_cat[0]["id"])
    restantes = sorted([p for p in prods_tienda if p["id"] not in ids_selec], key=precio_tienda)
    for p in restantes:
        if len(seleccionados) >= n:
            break
        seleccionados.append(p)
    return seleccionados[:n]


def generar_tiendas_index(env, tiendas_cfg: list[dict], last_updated: str):
    """Genera docs/tiendas/index.html — índice de tiendas afiliadas."""
    template = env.get_template("stores_index.html")
    ctx = {
        **contexto_base(last_updated),
        "tiendas": tiendas_cfg,
    }
    html = template.render(**ctx)
    outdir = os.path.join(DOCS_DIR, "tiendas")
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}")


def _precio_medio_proteina(nombre_tienda: str, productos_web: list[dict]) -> tuple[float | None, float | None]:
    """Precio medio €/kg de proteína en polvo para la tienda dada y para el resto.

    Filtra a categoría proteina-whey, peso >= 0.5 kg (excluye sachets/muestras pequeñas).
    Devuelve (precio_tienda, precio_resto) redondeados a 1 decimal, o None si no hay datos.
    """
    precios_tienda = []
    precios_resto = []
    for p in productos_web:
        if p.get("categoria") != "proteina-whey":
            continue
        peso = p.get("peso_kg")
        if not peso or peso < 0.5:
            continue
        for pr in p.get("precios", []):
            precio_eur = pr.get("precio_eur")
            if not precio_eur:
                continue
            precio_kg = precio_eur / peso
            if pr["tienda"] == nombre_tienda:
                precios_tienda.append(precio_kg)
            else:
                precios_resto.append(precio_kg)
    media_tienda = round(sum(precios_tienda) / len(precios_tienda), 1) if precios_tienda else None
    media_resto  = round(sum(precios_resto)  / len(precios_resto),  1) if precios_resto  else None
    return media_tienda, media_resto


def generar_tienda(env, tienda_cfg: dict, productos_web: list[dict], last_updated: str):
    """Genera docs/tiendas/{slug}/index.html para una tienda afiliada."""
    nombre_tienda = tienda_cfg["nombre"]

    # Todos los productos de esta tienda (sin filtrar por precio_por_kg_min, pero excluye agotados/sin_precio)
    prods_tienda = [
        p for p in productos_web
        if not p.get("agotado") and not p.get("sin_precio")
        and any(pr["tienda"] == nombre_tienda for pr in p["precios"])
    ]

    def precio_tienda(p):
        for pr in p["precios"]:
            if pr["tienda"] == nombre_tienda:
                return pr["precio_eur"]
        return 9999

    secciones = []
    for cat_raw, cfg in CATEGORIA_CONFIG.items():
        prods_cat = [p for p in prods_tienda if p["categoria"] == cfg["slug"]]
        if not prods_cat:
            continue
        prods_sorted = sorted(prods_cat, key=precio_tienda)
        prods_con_img = []
        for p in prods_sorted[:8]:
            p = dict(p)
            p["img_src"] = _img_local(p["id"], p["categoria"], p.get("imagen_url"))
            prods_con_img.append(p)
        secciones.append({
            "nombre":    cfg["display"],
            "slug":      cfg["slug"],
            "total":     len(prods_cat),
            "productos": prods_con_img,
        })

    total_productos = sum(s["total"] for s in secciones)

    # Sustituye placeholders en los párrafos de introducción
    precio_medio, precio_medio_resto = _precio_medio_proteina(nombre_tienda, productos_web)
    intro = []
    for parrafo in tienda_cfg.get("introduccion", []):
        if parrafo:
            parrafo = parrafo.replace("{n_productos}", str(total_productos))
            if precio_medio is not None:
                parrafo = parrafo.replace("{precio_medio}", f"{precio_medio:.1f}")
            if precio_medio_resto is not None:
                parrafo = parrafo.replace("{precio_medio_resto}", f"{precio_medio_resto:.1f}")
        intro.append(parrafo)
    tienda_cfg = {**tienda_cfg, "introduccion": intro}

    template = env.get_template("store.html")
    ctx = {
        **contexto_base(last_updated),
        "tienda":           tienda_cfg,
        "secciones":        secciones,
        "total_productos":  total_productos,
    }
    html = template.render(**ctx)
    outdir = os.path.join(DOCS_DIR, "tiendas", tienda_cfg["slug"])
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}  ({total_productos} productos en {len(secciones)} categorías)")


# ============================================================
# BLACK FRIDAY — /black-friday/ (lógica en black_friday.py)
# ============================================================

_BF_CATEGORIAS = {
    "proteina-whey": "Proteína",
    "creatina":      "Creatina",
    "bcaa":          "BCAA y aminoácidos",
    "pre-entreno":   "Pre-entreno",
}


def generar_black_friday(env, analisis: dict, productos_web: list[dict], tiendas_cfg: list[dict],
                         last_updated: str):
    """
    Genera docs/black-friday/index.html. Las cifras agregadas son de todas las tiendas y
    sin nombres de tienda (el desglose por tienda va al informe, no a la web); los listados
    con enlace, solo de tiendas afiliadas.
    """
    por_id = {p["id"]: p for p in productos_web}

    def _con_imagen(items: list[dict], n: int) -> list[dict]:
        out = []
        for it in items[:n]:
            p = por_id.get(it["id"], {})
            out.append({
                **it,
                "img_src":    _img_local(it["id"], it.get("categoria", ""), p.get("imagen_url")),
                "ahorro_eur": round(it["habitual"] - it["precio"], 2),
            })
        return out

    anio = last_updated[:4]
    total = analisis["total"]
    pct = analisis["pct_estado"]
    n_real = analisis["por_estado"]["rebaja_real"]
    categorias = [
        {"nombre": _BF_CATEGORIAS.get(c, c), "total": sum(v.values()), **v}
        for c, v in analisis["por_categoria"].items()
    ]
    afiliadas = sorted({t["nombre"] for t in tiendas_cfg})
    seo_desc = (
        f"Comparamos {total} suplementos con lo que costaban antes de noviembre: hoy "
        f"{n_real} tienen una rebaja real y el {pct['precio_habitual']} % sigue al precio de siempre. "
        f"Actualizado el {_fecha_larga_es(last_updated)}."
    )
    faqs = [
        {"q": "¿Cómo sabéis si una rebaja de Black Friday es real?",
         "a": (f"Comparamos el precio de hoy de cada producto con lo que costaba antes de noviembre: "
               f"su precio habitual (la mediana de los {bf_mod.VENTANA_HABITUAL} días anteriores al "
               f"{_fecha_larga_es(analisis['referencia_fin'])}) y su precio más bajo de los "
               f"{bf_mod.VENTANA_MINIMO} días anteriores. Es rebaja real si hoy cuesta menos que ese mínimo "
               f"y al menos un {int(bf_mod.UMBRAL * 100)} % menos que su precio habitual. Siempre el mismo "
               f"producto, el mismo formato y la misma tienda.")},
        {"q": "¿Por qué comparáis con los precios de antes de noviembre?",
         "a": ("Porque las tiendas empiezan las promociones semanas antes del viernes. Si una tienda sube un "
               "precio a primeros de noviembre y luego lo «rebaja» al precio de octubre, para nosotros sigue "
               "siendo el precio de siempre.")},
        {"q": "¿Qué tiendas revisáis?",
         "a": (f"HSN, MyProtein, Nutritienda e Hivital. Las cifras generales incluyen las cuatro; "
               f"las ofertas con enlace son de las tiendas con las que colaboramos ({', '.join(afiliadas)}), "
               f"que nos pagan una pequeña comisión si compras a través del enlace, sin coste para ti.")},
    ]
    ctx = {
        **contexto_base(last_updated),
        "active_slug":   BF_SLUG,
        "anio":          anio,
        "analisis":      analisis,
        "total":         total,
        "pct":           pct,
        "por_estado":    analisis["por_estado"],
        "categorias":    categorias,
        "rebajas_reales": _con_imagen(analisis["rebajas_reales"], 40),
        "rebajados":     _con_imagen(analisis["rebajados"], 20),
        "ref_fin_txt":   _fecha_larga_es(analisis["referencia_fin"]),
        "campana_fin_txt": _fecha_larga_es(bf_mod.CAMPANA_FIN),
        "abierta":       BF_ABIERTA,
        "umbral_pct":    int(bf_mod.UMBRAL * 100),
        "ventana_minimo":   bf_mod.VENTANA_MINIMO,
        "ventana_habitual": bf_mod.VENTANA_HABITUAL,
        "seo_desc":      seo_desc,
        "faqs":          faqs,
    }
    outdir = os.path.join(DOCS_DIR, BF_SLUG)
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(env.get_template("black_friday.html").render(**ctx))
    print(f"✅ Generado: {path}  ({total} productos analizados, {n_real} rebajas reales, "
          f"{len(analisis['rebajas_reales'])} con enlace)")


# ============================================================
# TIENDA vs TIENDA — /tiendas/hsn-vs-myprotein/
# ============================================================

# Filas de la tabla: (etiqueta, filtro). Solo productos comparables entre sí:
# sin mezclas (oats, gainer...) en proteína y solo mezclas en pre-entreno.
_VS_FILAS = [
    ("Proteína whey", lambda p: p["categoria"] == "proteina-whey"
        and _tipo_producto(p) in ("concentrada", "whey") and not _es_mixto(_nombre_prod(p))),
    ("Whey aislada", lambda p: p["categoria"] == "proteina-whey"
        and _tipo_producto(p) == "aislada" and not _es_mixto(_nombre_prod(p))),
    ("Proteína vegana", lambda p: p["categoria"] in ("proteina-whey", "proteina-vegana")
        and _tipo_producto(p) == "vegana" and not _es_mixto(_nombre_prod(p))),
    ("Creatina", lambda p: p["categoria"] == "creatina"),
    ("BCAA y aminoácidos", lambda p: p["categoria"] == "bcaa"),
    ("Pre-entreno (mezclas)", lambda p: p["categoria"] == "pre-entreno" and _tipo_producto(p) == "blend"),
]

# Rebaja que cuenta como "rebaja fuerte" frente al precio habitual (mediana de 90 días)
_VS_REBAJA_FUERTE = 0.25


def _vs_rebajas(tienda: str, productos: list[dict], hist_by_id: dict, hoy: str) -> tuple[int, int]:
    """(productos con historial, productos que han tenido una rebaja fuerte en 90 días)."""
    import statistics
    desde = (datetime.strptime(hoy, "%Y-%m-%d") - timedelta(days=90)).strftime("%Y-%m-%d")
    total = con_rebaja = 0
    for p in productos:
        precios = [e["precio"] for e in hist_by_id.get(p["id"], [])
                   if e.get("tienda") == tienda and e.get("fecha", "") >= desde and e.get("precio")]
        if len(precios) < 5:
            continue
        total += 1
        if min(precios) <= statistics.median(precios) * (1 - _VS_REBAJA_FUERTE):
            con_rebaja += 1
    return total, con_rebaja


def generar_vs_tiendas(env, cfg_a: dict, cfg_b: dict, productos_web: list[dict], hist_by_id: dict,
                       pares: dict, last_updated: str) -> str:
    """
    Página "{A} vs {B}" con datos del catálogo: producto más barato y mediana de €/kg
    por tipo de producto, frecuencia de rebajas fuertes y valoraciones. Las dos tiendas
    son afiliadas, así que gane la que gane el clic cuenta. Devuelve la ruta pública.
    """
    import statistics
    tiendas = [cfg_a["nombre"], cfg_b["nombre"]]
    activos = {
        t: [p for p in productos_web
            if p.get("tienda_mas_barata") == t and not _excluir_producto(p)
            and p.get("id") not in IDS_PRECIO_SOSPECHOSO]
        for t in tiendas
    }

    def _vista(p: dict) -> dict:
        url = next((pr["url_afiliado"] for pr in p["precios"]
                    if pr["tienda"] == p["tienda_mas_barata"] and pr.get("url_afiliado")), None)
        return {
            "nombre":       p.get("nombre_display") or p["nombre_normalizado"],
            "precio_kg":    p["precio_por_kg_min"],
            "precio_eur":   p.get("precio_min"),
            "pagina_url":   p.get("pagina_url"),
            "url_afiliado": url,
            "tienda":       p["tienda_mas_barata"],
        }

    filas = []
    for etiqueta, filtro in _VS_FILAS:
        fila = {"etiqueta": etiqueta, "tiendas": {}, "ganador": None}
        for t in tiendas:
            ps = [p for p in activos[t] if filtro(p)]
            if not ps:
                continue
            mejor = min(ps, key=lambda p: p["precio_por_kg_min"])
            fila["tiendas"][t] = {
                "n":       len(ps),
                "mejor":   _vista(mejor),
                "mediana": round(statistics.median(p["precio_por_kg_min"] for p in ps), 2),
            }
        if len(fila["tiendas"]) == 2:
            a, b = (fila["tiendas"][t]["mejor"]["precio_kg"] for t in tiendas)
            if a != b:
                fila["ganador"] = tiendas[0] if a < b else tiendas[1]
        if fila["tiendas"]:
            filas.append(fila)

    comparables = [f for f in filas if len(f["tiendas"]) == 2]
    gana = {t: [f["etiqueta"] for f in comparables if f["ganador"] == t] for t in tiendas}
    mediana_menor = {
        t: sum(1 for f in comparables
               if f["tiendas"][t]["mediana"] < f["tiendas"][tiendas[1 - tiendas.index(t)]]["mediana"])
        for t in tiendas
    }

    rebajas = {}
    for t in tiendas:
        total, con = _vs_rebajas(t, activos[t], hist_by_id, last_updated)
        rebajas[t] = {"total": total, "con_rebaja": con,
                      "pct": round(100 * con / total) if total else None}

    valoraciones = {}
    for t in tiendas:
        con_notas = [p for p in activos[t] if p.get("store_rating") and (p.get("store_rating_count") or 0) >= 20]
        valoraciones[t] = {
            "media": round(statistics.mean(p["store_rating"] for p in con_notas), 2) if con_notas else None,
            "n_productos": len(con_notas),
            "n_valoraciones": int(sum(p["store_rating_count"] for p in con_notas)),
        }

    # Comparativas de producto entre las dos tiendas (nombres cortos escritos a mano)
    _nc_path = os.path.join(DATA_DIR, "nombres_cortos.json")
    nc = {}
    if os.path.exists(_nc_path):
        with open(_nc_path, encoding="utf-8") as f:
            nc = json.load(f)

    def _nombre_duelo(p: dict) -> str:
        return (nc.get(p.get("_comparaciones_id") or p["id"])
                or _nombre_seo(p.get("nombre_display") or p["nombre_normalizado"]))

    duelos = []
    for slug, (pa, pb) in sorted(pares.items()):
        if {pa.get("tienda_mas_barata"), pb.get("tienda_mas_barata")} == set(tiendas):
            duelos.append({"slug": slug, "nombre_a": _nombre_duelo(pa), "nombre_b": _nombre_duelo(pb)})

    # Respuestas de las FAQ, solo con lo que dicen los datos
    a, b = tiendas
    if len(gana[a]) != len(gana[b]):
        lider, otra = (a, b) if len(gana[a]) > len(gana[b]) else (b, a)
        resp_barata = (f"Depende del producto. Hoy {lider} tiene el más barato por kilo en "
                       f"{len(gana[lider])} de {len(comparables)} tipos de producto "
                       f"({', '.join(gana[lider]).lower()}) y {otra} en {len(gana[otra])}"
                       + (f" ({', '.join(gana[otra]).lower()})" if gana[otra] else "") + ".")
    else:
        resp_barata = (f"Hoy están empatadas: cada una tiene el más barato por kilo en "
                       f"{len(gana[a])} de {len(comparables)} tipos de producto.")
    faqs = [{"q": f"¿Qué es más barato, {a} o {b}?", "a": resp_barata}]
    if rebajas[a]["pct"] is not None and rebajas[b]["pct"] is not None:
        mas, menos = (a, b) if rebajas[a]["pct"] >= rebajas[b]["pct"] else (b, a)
        faqs.append({
            "q": f"¿Cuándo conviene comprar en {mas}?",
            "a": (f"Cuando está de rebajas. En los últimos 90 días, el {rebajas[mas]['pct']} % de sus "
                  f"productos tuvo una bajada de más del {int(_VS_REBAJA_FUERTE * 100)} % sobre su precio "
                  f"habitual, frente al {rebajas[menos]['pct']} % en {menos}, que cambia menos de precio. "
                  f"En la página de ofertas avisamos cuando un producto está en su precio más bajo."),
        })
    if valoraciones[a]["media"] and valoraciones[b]["media"]:
        faqs.append({
            "q": "¿Qué tienda tiene mejores valoraciones?",
            "a": (f"Los productos de {a} tienen de media {_fmtc(valoraciones[a]['media'])}/5 "
                  f"({valoraciones[a]['n_valoraciones']} valoraciones) y los de {b} "
                  f"{_fmtc(valoraciones[b]['media'])}/5 ({valoraciones[b]['n_valoraciones']} valoraciones), "
                  f"contando los productos con al menos 20 valoraciones en su web."),
        })

    slug = f"{cfg_a['slug']}-vs-{cfg_b['slug']}"
    ruta = f"/tiendas/{slug}/"
    mes_anio = _mes_anio_es(last_updated)
    template = env.get_template("tiendas_vs.html")
    ctx = {
        **contexto_base(last_updated),
        "active_slug":   "tiendas",
        "cfg_a":         cfg_a,
        "cfg_b":         cfg_b,
        "tiendas":       tiendas,
        "ruta":          ruta,
        "mes_anio":      mes_anio,
        "filas":         filas,
        "n_comparables": len(comparables),
        "gana":          gana,
        "mediana_menor": mediana_menor,
        "rebajas":       rebajas,
        "rebaja_fuerte_pct": int(_VS_REBAJA_FUERTE * 100),
        "valoraciones":  valoraciones,
        "n_productos":   {t: len(activos[t]) for t in tiendas},
        "duelos":        duelos,
        "faqs":          faqs,
    }
    outdir = os.path.join(DOCS_DIR, "tiendas", slug)
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(template.render(**ctx))
    print(f"✅ Generado: {path}  ({len(comparables)} tipos comparables, {len(duelos)} comparativas)")
    return ruta


# ============================================================
# OFERTAS — mínimos reales de precio (página /ofertas/ + data/minimos.json)
# ============================================================

def calcular_minimos(productos_web: list[dict], hist_by_id: dict, tiendas_cfg: list[dict]) -> list[dict]:
    """
    Productos que hoy están en mínimo real en una tienda afiliada y que, con la rebaja,
    quedan entre los más baratos de su tipo (ver minimos.py). El puesto se calcula
    contra todo el catálogo, no solo contra los candidatos: incluye las tiendas sin
    afiliación, porque el usuario también puede comprar allí.
    """
    candidatos = [p for p in productos_web if not _excluir_producto(p)]
    return minimos_mod.detectar_minimos(
        candidatos,
        hist_by_id,
        {t["nombre"] for t in tiendas_cfg},
        posicion=lambda p: _posicion_categoria(p, productos_web),
        ids_excluidos=IDS_PRECIO_SOSPECHOSO,
    )


def guardar_minimos(minimos_hoy: list[dict], last_updated: str) -> str:
    """Escribe data/minimos.json. Es lo que lee avisos_telegram.py para publicar en el canal."""
    path = os.path.join(DATA_DIR, "minimos.json")
    for m in minimos_hoy:
        m["pagina_url_abs"] = f"{SITE_URL}{m['pagina_url']}" if m.get("pagina_url") else None
    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "fecha":       last_updated,
                "ofertas_url": f"{SITE_URL}/{OFERTAS_SLUG}/",
                "minimos":     minimos_hoy,
            },
            f, ensure_ascii=False, indent=2,
        )
    print(f"✅ Mínimos reales: {path} ({len(minimos_hoy)} productos)")
    return path


def generar_ofertas(env, minimos_hoy: list[dict], productos_web: list[dict],
                    hist_by_id: dict, tiendas_cfg: list[dict], last_updated: str):
    """Genera docs/ofertas/index.html con los productos que hoy están en mínimo real."""
    por_id = {p["id"]: p for p in productos_web}
    afiliadas = sorted({t["nombre"] for t in tiendas_cfg})

    # Fecha que se enseña: el último scrape de la tienda afiliada que lleve más tiempo sin
    # actualizarse. last_updated no sirve aquí porque incluye tiendas que esta página no usa.
    ultimo_scrape: dict[str, str] = {}
    for p in productos_web:
        for pr in p.get("precios", []):
            if pr.get("tienda") in afiliadas and (pr.get("fecha") or "") > ultimo_scrape.get(pr["tienda"], ""):
                ultimo_scrape[pr["tienda"]] = pr["fecha"]
    fecha_precios = min(ultimo_scrape.values()) if ultimo_scrape else last_updated
    corte = (datetime.now().date() - timedelta(days=minimos_mod.VENTANA_DIAS)).isoformat()
    ofertas = []
    for m in minimos_hoy:
        p = por_id.get(m["id"], {})
        historial = [
            e for e in hist_by_id.get(m["id"], [])
            if e.get("tienda") == m["tienda"] and e.get("fecha", "") >= corte
        ]
        dd, mm = m["desde"][8:10], m["desde"][5:7]
        ofertas.append({
            **m,
            "marca":       p.get("marca"),
            "img_src":     _img_local(m["id"], m["categoria"], p.get("imagen_url")),
            "grafico_svg": _svg_sparkline_producto(historial, w=260, h=56),
            "desde_corta": f"{dd}/{mm}",
            "ahorro_eur":  round(m["precio_habitual"] - m["precio"], 2),
        })

    template = env.get_template("ofertas.html")
    ctx = {
        **contexto_base(last_updated),
        "active_slug":   OFERTAS_SLUG,
        "ofertas":       ofertas,
        "mes_anio":      _mes_anio_es(last_updated),
        "fecha_precios": _fecha_larga_es(fecha_precios),
        "criterios": {
            "ventana_dias":   minimos_mod.VENTANA_DIAS,
            "min_dias":       minimos_mod.MIN_DIAS_HISTORIAL,
            "min_rebaja_pct": round(minimos_mod.MIN_REBAJA * 100),
            "max_frec_pct":   round(minimos_mod.MAX_FRECUENCIA * 100),
            "max_puesto":     minimos_mod.MAX_PUESTO,
        },
        "tiendas_afiliadas": afiliadas,
    }
    html = template.render(**ctx)
    outdir = os.path.join(DOCS_DIR, OFERTAS_SLUG)
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ Generado: {path}  ({len(ofertas)} productos en mínimo real)")


def generar_sitemap(last_updated: str, compare_slugs: list | None = None, tiendas_cfg: list | None = None, product_slugs: list | None = None):
    """Genera docs/sitemap.xml."""
    urls = [
        {"loc": f"{SITE_URL}/",             "priority": "1.0", "changefreq": "weekly"},
    ]
    for cfg in CATEGORIA_CONFIG.values():
        urls.append({
            "loc":        f"{SITE_URL}/{cfg['slug']}/",
            "priority":   "0.8",
            "changefreq": "weekly",
        })
    for pagina in PAGINAS_LEGALES:
        urls.append({
            "loc":        f"{SITE_URL}/{pagina['slug']}/",
            "priority":   pagina["sitemap_priority"],
            "changefreq": "monthly",
        })
    urls.append({
        "loc":        f"{SITE_URL}/test/",
        "priority":   "0.7",
        "changefreq": "weekly",
    })
    urls.append({
        "loc":        f"{SITE_URL}/{OFERTAS_SLUG}/",
        "priority":   "0.7",
        "changefreq": "daily",
    })
    urls.append({
        "loc":        f"{SITE_URL}/{BF_SLUG}/",
        "priority":   "0.8" if BF_ABIERTA else "0.5",
        "changefreq": "daily" if BF_ABIERTA else "monthly",
    })
    # Comparaciones
    if compare_slugs:
        urls.append({
            "loc":        f"{SITE_URL}/comparar/",
            "priority":   "0.7",
            "changefreq": "weekly",
        })
        for slug in compare_slugs:
            urls.append({
                "loc":        f"{SITE_URL}/comparar/{slug}/",
                "priority":   "0.6",
                "changefreq": "weekly",
            })

    # Páginas de producto
    if product_slugs:
        for slug in product_slugs:
            urls.append({
                "loc":        f"{SITE_URL}{slug}",
                "priority":   "0.5",
                "changefreq": "weekly",
            })

    # Tiendas afiliadas
    if tiendas_cfg:
        urls.append({
            "loc":        f"{SITE_URL}/tiendas/",
            "priority":   "0.6",
            "changefreq": "monthly",
        })
        for ruta in PAGINAS_VS_TIENDAS:
            urls.append({
                "loc":        f"{SITE_URL}{ruta}",
                "priority":   "0.7",
                "changefreq": "weekly",
            })
        for tienda in tiendas_cfg:
            urls.append({
                "loc":        f"{SITE_URL}/tiendas/{tienda['slug']}/",
                "priority":   "0.6",
                "changefreq": "weekly",
            })

    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    for u in urls:
        lines.append("  <url>")
        lines.append(f"    <loc>{u['loc']}</loc>")
        lines.append(f"    <lastmod>{last_updated}</lastmod>")
        lines.append(f"    <changefreq>{u['changefreq']}</changefreq>")
        lines.append(f"    <priority>{u['priority']}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")

    path = os.path.join(DOCS_DIR, "sitemap.xml")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"✅ Generado: {path}")


def generar_robots():
    """Genera docs/robots.txt."""
    contenido = (
        "User-agent: *\n"
        "Allow: /\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
    path = os.path.join(DOCS_DIR, "robots.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(contenido)
    print(f"✅ Generado: {path}")


def generar_nojekyll():
    """GitHub Pages ignora carpetas con guión si no existe .nojekyll."""
    path = os.path.join(DOCS_DIR, ".nojekyll")
    with open(path, "w") as f:
        f.write("")
    print(f"✅ Generado: {path}")


# Tiendas con rebajas fuertes muy frecuentes (MyProtein: 40-60 % casi cada semana;
# Prozis: 40 % sobre precios que antes ha subido). En ellas una bajada brusca (Regla 2) es aviso, no error. HSN sigue dando error:
# ahí una bajada así era el bug del precio "desde".
TIENDAS_REBAJAS_FRECUENTES = {"MyProtein", "Prozis"}

# IDs con un €/kg o un histórico que no pueden ser reales (Reglas 1 y 3, también los
# avisos de la Regla 1). Las páginas de producto los excluyen de páginas, alternativas
# y rankings para no enseñar un precio que es un error del scraper. Las bajadas bruscas
# (Regla 2) no se excluyen: en MyProtein suelen ser rebajas reales del 40-50 %.
IDS_PRECIO_SOSPECHOSO: set[str] = set()

# Solo Regla 1 (€/kg por debajo del 20 % de la mediana de su categoría): no puede ser
# real, así que además sale de los listados (_excluir_producto → "Otros productos")
# y nunca aparece como "el más barato" de una categoría.
IDS_PRECIO_IMPOSIBLE: set[str] = set()


def verificar_anomalias_precio(productos_web: list[dict]) -> bool:
    """
    Detecta precios que no tienen sentido antes de publicar el build.

    Regla 1 — €/kg confirmado anormalmente bajo:
      Para productos con precio_por_kg_min válido y peso_kg >= 0.1 kg (excluye
      monodosis/sobres), si €/kg < 20% de la mediana de su categoría.
      Umbral calibrado contra el catálogo actual: el producto más barato
      legítimo (mass gainer / crema de arroz) llega al 21-22% de la mediana;
      el bug HSN-"desde" produce valores del 11% (Evobasic a 5,54 €/kg).

    Regla 2 — Bajada de precio brusca >40% respecto al build anterior:
      Solo las BAJADAS (no subidas, que son cambios de mercado legítimos).
      Compara precio_eur actual con el último precio histórico de la misma
      tienda para ese producto. El bug HSN-"desde" produce exactamente esto:
      si el scraper antes devolvía el precio confirmado del formato 2kg (~40€)
      y ahora devuelve el "desde" del 500g (~20€), hay una bajada del 50%.

    Regla 3 — Mínimo histórico (spark_min) anómalo:
      Si spark_min existe y hay precio confirmado actual: flag si spark_min
      < 40% del precio actual (el histórico no puede ser 60% más barato que
      el precio confirmado de hoy sin que sea un bug).
      Si no hay precio confirmado pero sí mediana de categoría: flag si
      spark_min < 25% de la mediana (umbral conservador para productos sin
      precio confirmado — captura el bug HSN-"desde" si llega al historial).

    Devuelve True si se detectan anomalías (el build saldrá con error al final).
    """
    import statistics

    # Cargar historial para la comprobación de cambio inter-build
    history_path = os.path.join(DATA_DIR, "price_history.json")
    historial_raw: list[dict] = []
    if os.path.exists(history_path):
        with open(history_path, encoding="utf-8") as f:
            historial_raw = json.load(f)

    # Indexar historial: producto_id → [(fecha, tienda, precio), ...] ordenado por fecha
    from collections import defaultdict
    hist_by_id: dict[str, list[tuple]] = defaultdict(list)
    for e in historial_raw:
        pid = e.get("producto_id", "")
        fecha = e.get("fecha", "")
        tienda = e.get("tienda", "")
        precio = e.get("precio")
        if pid and fecha and precio is not None:
            hist_by_id[pid].append((fecha, tienda, float(precio)))
    for pid in hist_by_id:
        hist_by_id[pid].sort(key=lambda x: x[0])

    # Mediana de €/kg por categoría sin gainers/cremas de arroz, cuyo precio
    # bajo por kg es estructural. Misma lógica que checks.py::_check_precio_rango.
    _GAINER_KW = ("gainer", "ganador", "arroz")
    kg_por_cat: dict[str, list[float]] = defaultdict(list)
    for p in productos_web:
        kg = p.get("precio_por_kg_min")
        peso = p.get("peso_kg")
        nombre_lower = p.get("nombre_normalizado", "").lower()
        if (kg and float(kg) > 0 and peso and float(peso) >= 0.1
                and not any(k in nombre_lower for k in _GAINER_KW)):
            kg_por_cat[p.get("categoria", "?")].append(float(kg))

    medianas: dict[str, float] = {}
    for cat, vals in kg_por_cat.items():
        if vals:
            medianas[cat] = statistics.median(vals)

    anomalias: list[str] = []

    for p in productos_web:
        cat    = p.get("categoria", "?")
        nombre = p.get("nombre_normalizado", p.get("id", "?"))
        if producto_verificado(p):
            # Rebaja real comprobada a mano (data/precios_verificados.json)
            print(f"  ✔️  Precio verificado a mano, se omiten los checks: [{cat}] {nombre} ({p.get('precio_min')} €)")
            continue
        mediana = medianas.get(cat)
        peso = p.get("peso_kg")
        peso_f = float(peso) if peso else None
        precio_min = p.get("precio_min")

        # Regla 1: €/kg confirmado anormalmente bajo (excluir monodosis <100g y gainers)
        # Umbral: 20% de la mediana de categoría. Gainers/cremas de arroz se excluyen
        # porque su precio bajo es estructural, no un bug. La mediana también se calcula
        # sin ellos para que no arrastren el suelo hacia abajo.
        # También se excluyen productos que _excluir_producto ya filtra (bicarbonato,
        # isomaltulosa, cremas de arroz, claras de huevo líquidas, etc.): su €/kg bajo
        # es estructural y no van en la página de categoría igualmente.
        # Lógica espejo de checks.py::_check_precio_rango.
        kg_confirmado = p.get("precio_por_kg_min")
        _nombre_lower = nombre.lower()
        _es_gainer = any(k in _nombre_lower for k in ("gainer", "ganador", "arroz"))
        if kg_confirmado and peso_f and peso_f >= 0.1 and mediana and not _es_gainer and not _excluir_producto(p):
            kg_f = float(kg_confirmado)
            if kg_f < mediana * 0.20:
                pid = p.get("id", "")
                hist = hist_by_id.get(pid, [])
                if hist:
                    last_precio = hist[-1][2]  # más reciente (sorted by fecha)
                    precio_min_f = float(precio_min) if precio_min else None
                    caida = (precio_min_f / last_precio) if (precio_min_f and last_precio) else 1.0
                    IDS_PRECIO_SOSPECHOSO.add(pid)
                    IDS_PRECIO_IMPOSIBLE.add(pid)
                    if caida >= 0.60:
                        print(f"  ⚠️  AVISO [Regla 1] €/kg bajo con histórico estable: [{cat}] {nombre} "
                              f"(€/kg={kg_f:.2f} vs mediana={mediana:.2f})")
                    else:
                        anomalias.append(
                            f"  €/kg CONFIRMADO MUY BAJO (caída {1-caida:.0%} vs histórico): [{cat}] {nombre}\n"
                            f"    €/kg={kg_f:.2f}  mediana_cat={mediana:.2f}  ratio={kg_f/mediana:.2f}x"
                        )
                else:
                    IDS_PRECIO_SOSPECHOSO.add(pid)
                    IDS_PRECIO_IMPOSIBLE.add(pid)
                    anomalias.append(
                        f"  €/kg CONFIRMADO MUY BAJO (sin histórico): [{cat}] {nombre}\n"
                        f"    €/kg={kg_f:.2f}  mediana_cat={mediana:.2f}  ratio={kg_f/mediana:.2f}x"
                    )

        # Regla 3: mínimo histórico (spark_min) inconsistente con precio actual
        # Agotados y sin_precio no tienen precio confirmado; su spark_min puede ser
        # de datos históricos erróneos (ej. lowPrice incorrecto) → saltar.
        if p.get("sin_precio") or p.get("agotado"):
            continue
        spark_min = p.get("spark_min")
        if spark_min is not None:
            spark_f = float(spark_min)
            if kg_confirmado:
                # 3a: spark_min > 60% más bajo que precio actual confirmado
                if spark_f < float(kg_confirmado) * 0.40:
                    IDS_PRECIO_SOSPECHOSO.add(p.get("id", ""))
                    anomalias.append(
                        f"  SPARK_MIN BAJO vs PRECIO ACTUAL: [{cat}] {nombre}\n"
                        f"    spark_min={spark_f:.2f}  precio_por_kg={float(kg_confirmado):.2f}"
                        f"  ratio={spark_f/float(kg_confirmado):.2f}x"
                    )
            elif peso_f and peso_f >= 0.1 and mediana:
                # 3b: sin precio confirmado, spark por debajo del 25% de mediana
                if spark_f < mediana * 0.25:
                    IDS_PRECIO_SOSPECHOSO.add(p.get("id", ""))
                    anomalias.append(
                        f"  SPARK_MIN FUERA DE RANGO (sin precio confirmado): [{cat}] {nombre}\n"
                        f"    spark_min={spark_f:.2f}  mediana_cat={mediana:.2f}"
                        f"  ratio={spark_f/mediana:.2f}x"
                    )

        # Regla 2: bajada brusca >40% respecto al build anterior (solo bajadas)
        pid = p.get("id", "")
        if not peso_f or peso_f <= 0:
            continue

        entries = hist_by_id.get(pid, [])
        for pr_info in p.get("precios", []):
            if pr_info.get("agotado") or pr_info.get("sin_precio"):
                continue  # precio de agotado/sin_precio: no comparar con historial
            tienda = pr_info.get("tienda", "")
            precio_actual = pr_info.get("precio_eur")
            if not precio_actual:
                continue
            fecha_actual = pr_info.get("fecha", "")
            previos = [
                (f, t, pr) for f, t, pr in entries
                if t == tienda and f < fecha_actual
            ]
            if not previos:
                continue
            # Referencia = mediana de los últimos 5 precios, no solo el último:
            # así un pico erróneo puntual (p. ej. HSN creatina 14 → 23,36 → 13,90)
            # no dispara una falsa "bajada" cuando el precio vuelve a lo normal.
            precio_prev = statistics.median(pr for _, _, pr in previos[-5:])
            if precio_prev <= 0:
                continue
            bajada = (precio_prev - float(precio_actual)) / precio_prev
            if bajada > 0.40:
                kg_actual = float(precio_actual) / peso_f
                kg_prev   = precio_prev / peso_f
                detalle = (
                    f"  BAJADA BRUSCA >40%: [{cat}] {nombre} ({tienda})\n"
                    f"    precio anterior={precio_prev:.2f}  actual={precio_actual:.2f}"
                    f"  => €/kg anterior={kg_prev:.2f}  actual={kg_actual:.2f}"
                    f"  bajada={bajada*100:.0f}%"
                )
                if tienda in TIENDAS_REBAJAS_FRECUENTES:
                    # Rebajas del 40-60 % habituales: solo aviso, para que el job en rojo
                    # siga significando que algo se ha roto. Los precios imposibles los
                    # siguen cazando las Reglas 1 y 3.
                    print(f"  ⚠️  AVISO [Regla 2] probable rebaja, no bloquea:\n{detalle}")
                else:
                    anomalias.append(detalle)

    if anomalias:
        print("\n" + "=" * 60)
        print("ANOMALIAS DE PRECIO DETECTADAS — el build saldrá con error al final")
        print("=" * 60)
        for msg in anomalias:
            print(msg)
        print("\nRevisa los productos anteriores antes de publicar.")
        print("Si los precios son correctos, actualiza el umbral o corrige")
        print("el scraper que genera el precio erroneo.")
        print("=" * 60)
        return True

    print("Precios verificados: sin anomalias detectadas.")
    return False


def limpiar_comparar_dir(slugs_a_preservar: set | None = None):
    """
    Borra el contenido de docs/comparar/ antes de regenerar.
    slugs_a_preservar: slugs de pares degradados cuyas páginas se conservan
    para evitar 404 en URLs ya indexadas.
    """
    import shutil
    if slugs_a_preservar is None:
        slugs_a_preservar = set()
    comparar_dir = os.path.join(DOCS_DIR, "comparar")
    if os.path.isdir(comparar_dir):
        eliminados = 0
        preservados = 0
        for entry in os.listdir(comparar_dir):
            if entry in slugs_a_preservar:
                preservados += 1
                continue
            entry_path = os.path.join(comparar_dir, entry)
            if os.path.isdir(entry_path):
                shutil.rmtree(entry_path)
                eliminados += 1
            elif os.path.isfile(entry_path) and entry == "index.html":
                os.remove(entry_path)
        msg = f"🗑️  Limpiados {eliminados} subdirectorios de docs/comparar/"
        if preservados:
            msg += f" ({preservados} preservados — par degradado)"
        print(msg)
    else:
        print("   docs/comparar/ no existe aún, se creará en el build")


def cargar_slugs_historicos() -> list:
    """Carga data/slugs_historicos.json; devuelve lista vacía si no existe."""
    path = os.path.join(DATA_DIR, "slugs_historicos.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def actualizar_slugs_historicos(compare_slugs_actuales: list) -> None:
    """Añade a slugs_historicos.json los slugs que ya no se generan."""
    path = os.path.join(DATA_DIR, "slugs_historicos.json")
    historicos = set(cargar_slugs_historicos())
    nuevos = set(compare_slugs_actuales)
    # Los slugs que estaban en el historial de docs pero ya no se generan
    historicos.update(nuevos)  # mantener siempre los actuales también
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(historicos), f, ensure_ascii=False, indent=2)


def _cargar_cache_categorias_hist() -> dict:
    path = os.path.join(DATA_DIR, "categorias_slug_hist_cache.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _guardar_cache_categorias_hist(cache: dict) -> None:
    path = os.path.join(DATA_DIR, "categorias_slug_hist_cache.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2, sort_keys=True)


def _categoria_desde_git_breadcrumb(slug: str, cache: dict) -> str | None:
    """
    Busca la categoría en el BreadcrumbList JSON-LD de la última versión
    git de docs/comparar/<slug>/index.html.
    El resultado (incluido None) se guarda en `cache` para no repetir la consulta.
    """
    if slug in cache:
        return cache[slug]

    path_hist = f"docs/comparar/{slug}/index.html"
    r = subprocess.run(
        ["git", "log", "--all", "--oneline", "-1", "--", path_hist],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    commit = r.stdout.strip().split()[0] if r.stdout.strip() else None
    if commit:
        r2 = subprocess.run(
            ["git", "show", f"{commit}:{path_hist}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        for url in re.findall(r'"item"\s*:\s*"([^"]+)"', r2.stdout):
            m = re.search(r'/(proteina-whey|proteina-vegana|creatina|bcaa|pre-entreno)/', url)
            if m:
                cache[slug] = m.group(1)
                return m.group(1)

    cache[slug] = None
    return None


def _categoria_desde_slug_hist(slug: str) -> str | None:
    """Infiere categoría desde keywords en el slug. Devuelve None si no reconoce."""
    s = slug.lower()
    if any(k in s for k in ("creatina", "creatine", "creapure", "clonapure",
                              "monohydrate", "monohidrato", "ribosa")):
        return "creatina"
    if any(k in s for k in ("bcaa", "aminoacid", "ramificad", "glutamin",
                              "leucin", "recovery-total", "myocell",
                              "muscle-recovery")):
        return "bcaa"
    if any(k in s for k in ("pre-entreno", "pre-workout", "pre-train", "preentreno",
                              "preentrenamiento", "pump", "venom", "jacked", "beast",
                              "shox", "arginin", "beta-alanin", "citrulina",
                              "citrulline", "taurina", "tirosina", "malico", "cafeina",
                              "caffein", "cellex", "cellzoom", "n-o-shox",
                              "hot-blood", "nitrox", "supernova", "cellup",
                              "amino-energy")):
        return "pre-entreno"
    if any(k in s for k in ("whey", "proteina", "protein", "isolat", "hidroliz",
                              "isolate", "concentrat", "vegana", "vegan",
                              "mass-gainer", "gainer", "colageno", "collagen",
                              "predator", "impact-whey", "pure-whey", "smoothie",
                              "hydropro", "isopro", "isolac", "evoclear",
                              "batido", "mezcla-de-rendimiento", "mezcla-ganador",
                              "porridge", "panacea", "anabolic-masster",
                              "pack-regalo")):
        return "proteina-whey"
    return None


def _target_para_slug_historico(slug_hist: str, compare_slugs_set: set, productos_por_slug: dict) -> tuple[str | None, str]:
    """
    Determina URL de destino para un slug histórico sin página ni redirección.
    Prioridad: (a) par actual del mismo par → (b) comparación viva con un producto → (c) categoría keywords.
    Devuelve (target_url_o_None, caso) donde caso es 'A', 'B', 'C' o '?'.
    Los casos D (breadcrumb git) y E (/comparar/ fallback) se resuelven en el llamador.
    """
    if "-vs-" not in slug_hist:
        return None, "?"

    partes = slug_hist.split("-vs-", 1)
    slug_a_hist, slug_b_hist = partes[0], partes[1]

    def _match_prod(slug_part: str) -> str | None:
        """Encuentra el slug_publico actual más cercano por prefijo."""
        if slug_part in productos_por_slug:
            return slug_part
        # El slug histórico puede estar truncado (builds antiguos truncaban a 40 chars por lado).
        # Se recorre ordenado para que el destino no cambie de un build a otro.
        for sp in sorted(productos_por_slug):
            if sp.startswith(slug_part) or slug_part.startswith(sp):
                return sp
        # Fallback: prefijo común más largo
        best = None
        best_len = 0
        for sp in sorted(productos_por_slug):
            common = 0
            for c1, c2 in zip(slug_part, sp):
                if c1 == c2:
                    common += 1
                else:
                    break
            if common > best_len and common >= min(20, len(slug_part) - 3):
                best_len = common
                best = sp
        return best

    prod_a = _match_prod(slug_a_hist)
    prod_b = _match_prod(slug_b_hist)

    # (a) Ambos productos encontrados: buscar comparación actual con ese par
    if prod_a and prod_b:
        sa, sb = sorted([prod_a, prod_b])
        slug_par = f"{sa}-vs-{sb}"
        if slug_par in compare_slugs_set:
            return f"/comparar/{slug_par}/", "A"

    # (b) Al menos uno encontrado: una comparación que lo incluya. Antes se recorría un
    # set y el destino cambiaba en cada build; ahora es determinista: primero las que lo
    # tienen como uno de los dos lados, en orden alfabético.
    for prod in [prod_a, prod_b]:
        if not prod:
            continue
        candidatos = sorted(cs for cs in compare_slugs_set if prod in cs.split("-vs-"))
        if not candidatos:
            candidatos = sorted(cs for cs in compare_slugs_set if prod in cs)
        if candidatos:
            return f"/comparar/{candidatos[0]}/", "B"

    # (c) Categoría por keywords
    cat = _categoria_desde_slug_hist(slug_hist)
    if cat:
        return f"/{cat}/", "C"

    return None, "?"


def generar_redirects_historicos(
    slugs_historicos: list,
    compare_slugs_set: set,
    redirs_existentes: set,
    productos_web: list,
) -> int:
    """
    Para cada slug histórico sin página ni redirección, genera meta-refresh
    con la URL de destino inferida.
    También procesa data/gsc_404_conocidas.json.
    """
    import html as html_mod_local

    # Índice de slug_publico → producto
    productos_por_slug = {
        p["slug_publico"]: p
        for p in productos_web
        if p.get("slug_publico")
    }

    # URLs ya cubiertas: páginas reales + redirecciones ya existentes
    cubiertas = compare_slugs_set | redirs_existentes

    # Añadir URLs de gsc_404_conocidas.json al listado de slugs a procesar
    slugs_a_procesar = list(slugs_historicos)
    gsc_path = os.path.join(DATA_DIR, "gsc_404_conocidas.json")
    if os.path.exists(gsc_path):
        with open(gsc_path, encoding="utf-8") as f:
            gsc_data = json.load(f)
        for entry in gsc_data:
            url = entry.get("url", "")
            slug = url.strip("/").removeprefix("comparar/")
            if slug and slug not in slugs_a_procesar:
                slugs_a_procesar.append(slug)

    casos: dict[str, int] = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0}
    cache_git = _cargar_cache_categorias_hist()
    cache_dirty = False
    slugs_comparar_fallback: list[str] = []

    generadas = 0
    for slug in slugs_a_procesar:
        if slug in cubiertas:
            continue
        target, caso = _target_para_slug_historico(slug, compare_slugs_set, productos_por_slug)

        if target is None:
            # (d) Intentar categoría desde BreadcrumbList git
            cat_git = _categoria_desde_git_breadcrumb(slug, cache_git)
            cache_dirty = True
            if cat_git:
                target = f"/{cat_git}/"
                caso = "D"
            else:
                # (e) Fallback final: /comparar/
                target = "/comparar/"
                caso = "E"
                slugs_comparar_fallback.append(slug)

        casos[caso] = casos.get(caso, 0) + 1

        outdir = os.path.join(DOCS_DIR, "comparar", slug)
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, "index.html")
        if os.path.exists(path):
            continue  # no sobreescribir páginas reales ya generadas
        html_content = (
            '<!DOCTYPE html><html lang="es"><head>'
            '<meta charset="UTF-8">'
            f'<meta http-equiv="refresh" content="0; url={html_mod_local.escape(target)}">'
            f'<link rel="canonical" href="{html_mod_local.escape(SITE_URL + target)}">'
            '<title>Redirigiendo...</title>'
            '</head><body>'
            f'<p>Esta página ha sido movida. '
            f'<a href="{html_mod_local.escape(target)}">Haz clic aquí si no eres redirigido automáticamente.</a>'
            '</p></body></html>'
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(html_content)
        generadas += 1

    if cache_dirty:
        _guardar_cache_categorias_hist(cache_git)

    if slugs_comparar_fallback:
        print(f"  ⚠️  AVISO: {len(slugs_comparar_fallback)} slug(s) histórico(s) sin categoría detectable, redirigen a /comparar/:")
        for s in slugs_comparar_fallback[:10]:
            print(f"     • {s}")
        if len(slugs_comparar_fallback) > 10:
            print(f"     ... y {len(slugs_comparar_fallback) - 10} más")

    total_procesados = sum(casos.values())
    if total_procesados:
        print(
            f"↪️  Redirecciones históricas: {generadas} nuevas | "
            f"casos — A(par):{casos['A']} B(afín):{casos['B']} "
            f"C(keywords):{casos['C']} D(breadcrumb):{casos['D']} E(/comparar/):{casos['E']}"
        )
    return generadas


def generar_redirecciones(slugs_generados: set):
    """
    Lee data/redirecciones.json y genera una página HTML mínima con meta-refresh
    en cada URL antigua que apunte a la URL nueva.
    Estas páginas NO se incluyen en el sitemap.
    Solo crea redirecciones para slugs que NO sean ya páginas generadas.
    """
    redir_path = os.path.join(DATA_DIR, "redirecciones.json")
    if not os.path.exists(redir_path):
        return 0

    with open(redir_path, encoding="utf-8") as f:
        redirecciones = json.load(f)

    generadas = 0
    for r in redirecciones:
        desde_slug = r["desde"].strip("/").removeprefix("comparar/")
        hasta_url  = r["hasta"]
        # No sobreescribir una página de comparación real
        if desde_slug in slugs_generados:
            continue
        outdir = os.path.join(DOCS_DIR, "comparar", desde_slug)
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, "index.html")
        html = (
            '<!DOCTYPE html><html lang="es"><head>'
            f'<meta charset="UTF-8">'
            f'<meta http-equiv="refresh" content="0; url={html_mod.escape(hasta_url)}">'
            f'<link rel="canonical" href="{html_mod.escape(SITE_URL + hasta_url)}">'
            f'<title>Redirigiendo...</title>'
            '</head><body>'
            f'<p>Esta página ha sido movida. '
            f'<a href="{html_mod.escape(hasta_url)}">Haz clic aquí si no eres redirigido automáticamente.</a>'
            '</p></body></html>'
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        generadas += 1

    if generadas:
        print(f"↪️  Generadas {generadas} páginas de redirección meta-refresh")
    return generadas


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print("\n" + "=" * 54)
    print("  BUILD.PY - Generador de sitio estatico")
    print("=" * 54)
    inicio = datetime.now()

    # Cargar productos del build anterior ANTES de sobreescribir products.json.
    # Se usan para: (a) detectar cambios de ID, (b) preservar pares degradados.
    _products_path = os.path.join(DATA_DIR, "products.json")
    _old_productos_web: list = []
    if os.path.exists(_products_path):
        with open(_products_path, encoding="utf-8") as _f:
            _old_data = json.load(_f)
        _old_productos_web = _old_data.get("products", [])
    _old_by_id: dict = {p["id"]: p for p in _old_productos_web}

    # 1. Cargar dataset
    productos_flat, fichero_origen = cargar_dataset_mas_reciente()
    productos_flat = [p for p in productos_flat if p.get("tienda") not in TIENDAS_RETIRADAS]

    # 1b. Pre-filtro del dataset plano
    print("\n🔍 Pre-filtrando dataset plano...")
    productos_flat, _formato_unidades_by_url = filtrar_productos_flat(productos_flat)

    # Fecha a mostrar en la web, y tiendas cuyos precios son de antes
    last_updated, TIENDAS_DESFASADAS = fecha_web_y_desfasadas(
        productos_flat, datetime.now().strftime("%Y-%m-%d"))
    print(f"   → Fecha de la web: {last_updated}; tiendas desfasadas: {TIENDAS_DESFASADAS or 'ninguna'}")

    # Fecha por tienda para informe y check
    fechas_por_tienda: dict[str, str] = {}
    for _p in productos_flat:
        _t = _p.get("tienda", "")
        _f = _p.get("fecha_scraping", "")
        if _t and _f and (_t not in fechas_por_tienda or _f < fechas_por_tienda[_t]):
            fechas_por_tienda[_t] = _f
    print(f"   → Fechas de scrape por tienda: {dict(sorted(fechas_por_tienda.items()))}")

    # 2. Convertir schema
    print("\n🔄 Convirtiendo al schema web...")
    productos_web = convertir_a_schema_web(productos_flat)
    print(f"   → {len(productos_web)} productos en nuevo schema")

    # 2b. Propagar precio_por_unidad a precios[] (ANTES de aplicar links de afiliado,
    # porque url_afiliado todavía es la URL original en este punto)
    if _formato_unidades_by_url:
        _n_ppu = 0
        for _p in productos_web:
            for _pr in _p.get("precios", []):
                _fmt = _formato_unidades_by_url.get(_pr.get("url_afiliado", ""))
                if _fmt:
                    _pr["precio_por_unidad"] = _fmt["precio_por_unidad"]
                    _pr["n_unidades"]        = _fmt["n_unidades"]
                    _pr["fmt_tipo"]          = _fmt["fmt_tipo"]
                    _n_ppu += 1
        if _n_ppu:
            print(f"   → {_n_ppu} entradas de precio con €/ud asignado")

    # Detectar cambios de ID respecto al build anterior (informativo, no bloquea)
    if _old_productos_web:
        _old_by_nombre = {
            (p.get("nombre_normalizado", ""), p.get("categoria", "")): p.get("id", "")
            for p in _old_productos_web
        }
        _cambios_id = [
            (p["nombre_normalizado"], _old_by_nombre[(p["nombre_normalizado"], p["categoria"])], p["id"])
            for p in productos_web
            if (p["nombre_normalizado"], p["categoria"]) in _old_by_nombre
            and _old_by_nombre[(p["nombre_normalizado"], p["categoria"])] != p["id"]
        ]
        if _cambios_id:
            print(f"\n⚠️  AVISO: {len(_cambios_id)} producto(s) cambiaron de ID entre builds:")
            for _nom, _id_ant, _id_nuevo in _cambios_id:
                print(f"   • {_nom}")
                print(f"     antes : {_id_ant}")
                print(f"     ahora : {_id_nuevo}")

    # 2b. Preservar store_rating del build anterior cuando el scraper no extrae uno nuevo.
    # Protege contra cambios en el HTML de HSN (u otras tiendas) que rompan la extracción
    # en silencio: sin este fallback, 56 páginas de producto caen de un build al siguiente.
    _n_rating_recuperado = 0
    for _p in productos_web:
        if (_p.get("store_rating_count") or 0) == 0:
            _prev = _old_by_id.get(_p["id"])
            if _prev and (_prev.get("store_rating_count") or 0) > 0:
                _p["store_rating"]       = _prev["store_rating"]
                _p["store_rating_count"] = _prev["store_rating_count"]
                _p["store_rating_url"]   = _prev.get("store_rating_url")
                _n_rating_recuperado += 1
    if _n_rating_recuperado:
        print(f"   ⚠️  {_n_rating_recuperado} producto(s) sin valoración nueva: se conserva la del build anterior")

    # 2c. Aplicar links de afiliado HSN
    print("\n🔗 Aplicando links de afiliado...")
    productos_web = aplicar_afiliados_hsn(productos_web)
    productos_web = aplicar_afiliados_awin(productos_web)

    # Guardar historial ANTES de los sparklines para que el último punto
    # del sparkline refleje los precios de hoy y no los del scraping anterior
    _, historial_precio = guardar_price_history(productos_web)
    _check_agotados_30d(productos_web, historial_precio)

    # Limpiar _precio_sin_confirmar ahora que el historial ya lo usó.
    # _precio_fresco se limpia más adelante, después de los checks post-build.
    for _p in productos_web:
        for _pr in _p.get("precios", []):
            _pr.pop("_precio_sin_confirmar", None)

    productos_web = compute_spark_data(productos_web)

    _tiene_anomalias_precio = verificar_anomalias_precio(productos_web)
    grupos_mt, _grupos_mt_ok = verificar_grupos_multitienda(productos_web)

    # Stats por categoría
    for cfg in CATEGORIA_CONFIG.values():
        src = cfg.get("source_slug", cfg["slug"])
        sub = cfg.get("subcategoria")
        if sub:
            n = sum(1 for p in productos_web if p["categoria"] == src and p.get("subcategoria_proteina") == sub)
        elif cfg["slug"] == "proteina-whey":
            n = sum(1 for p in productos_web if p["categoria"] == "proteina-whey" and p.get("subcategoria_proteina") == "whey")
        else:
            n = sum(1 for p in productos_web if p["categoria"] == cfg["slug"])
        print(f"   • {cfg['display']}: {n} productos")

    # 3. Guardar products.json
    print()
    guardar_products_json(productos_web, grupos_multitienda=grupos_mt)

    # 3b. Cargar tiendas afiliadas
    tiendas_cfg = cargar_tiendas_afiliadas()
    print(f"\n🏪 Tiendas afiliadas cargadas: {len(tiendas_cfg)}")

    # 3c. Asignar pagina_url ANTES de generar HTML (necesario para enlaces internos)
    hist_by_id = _price_history_por_id(historial_precio, productos_web)
    _hbs = _hist_by_slug(hist_by_id)
    elegibles_pagina = _productos_con_pagina(productos_web, hist_by_id, hbs=_hbs)
    elegibles_ids = {p["id"] for p in elegibles_pagina}
    for p in productos_web:
        if p["id"] in elegibles_ids:
            p["pagina_url"] = f"/{_url_cat_producto(p)}/{p['slug_producto']}/"
        else:
            p.pop("pagina_url", None)
    print(f"   → {len(elegibles_ids)} productos con página individual")

    # 3d. Mínimos reales de hoy (después de pagina_url: el aviso enlaza a la página del producto)
    minimos_hoy = calcular_minimos(productos_web, hist_by_id, tiendas_cfg)
    guardar_minimos(minimos_hoy, last_updated)
    N_MINIMOS_HOY = len(minimos_hoy)

    # 3e. Black Friday: cada producto frente a lo que costaba antes de noviembre
    BF_ABIERTA = bf_mod.pagina_abierta(datetime.now().strftime("%Y-%m-%d"))
    analisis_bf = bf_mod.analizar(
        productos_web, hist_by_id, {t["nombre"] for t in tiendas_cfg},
        ids_excluidos=IDS_PRECIO_SOSPECHOSO,
    )
    N_REBAJAS_BF = len(analisis_bf["rebajas_reales"]) if BF_ABIERTA else 0
    CODIGOS_ACTIVOS = cargar_codigos_descuento(datetime.now().strftime("%Y-%m-%d"))
    if CODIGOS_ACTIVOS:
        _lista = ", ".join(t + "=" + c["codigo"] for t, c in CODIGOS_ACTIVOS.items())
        print(f"   → Códigos de descuento vigentes: {_lista}")

    # 4. Generar HTML
    print("\n🏗️  Generando HTML...")

    # B1: Calcular pares degradados para saber qué páginas preservar al limpiar
    _, _ids_degradados_pre, _slugs_degradados = generar_pares_comparacion(productos_web, _old_by_id)
    # Para IDs completamente irrecuperables (no en catálogo actual ni en products.json anterior):
    # preservar páginas existentes escaneando docs/comparar/ por raíz del ID.
    if _ids_degradados_pre:
        _slugs_degradados |= _slugs_comparaciones_existentes_para_ids(_ids_degradados_pre)

    # B2: Limpiar docs/comparar/ (preservando páginas de pares degradados)
    print("\n🗑️  Limpiando comparaciones anteriores...")
    limpiar_comparar_dir(slugs_a_preservar=_slugs_degradados)

    env = setup_jinja()

    # Generar comparaciones primero para pasar populares a la home
    print("\n⚖️  Generando comparaciones...")
    compare_slugs, _ids_faltantes_gen = generar_comparaciones(env, productos_web, last_updated, _old_by_id)

    # Generar páginas de redirección (old URLs → new slug_publico URLs)
    slugs_generados_set = set(compare_slugs)
    n_redir = generar_redirecciones(slugs_generados_set)

    # Actualizar slugs_historicos.json con comparaciones que ya no se generan
    actualizar_slugs_historicos(compare_slugs)

    # Redirecciones para slugs históricos y URLs de gsc_404_conocidas
    _slugs_hist = cargar_slugs_historicos()
    _redirs_existentes = set()
    _redir_path = os.path.join(DATA_DIR, "redirecciones.json")
    if os.path.exists(_redir_path):
        with open(_redir_path, encoding="utf-8") as _f:
            for _r in json.load(_f):
                _slug_r = _r["desde"].strip("/").removeprefix("comparar/")
                _redirs_existentes.add(_slug_r)
    n_redir_hist = generar_redirects_historicos(_slugs_hist, slugs_generados_set, _redirs_existentes, productos_web)
    n_redir += n_redir_hist

    # Recuperar las 6 populares (misma lógica que en generar_comparaciones)
    from itertools import combinations as _combinations
    _pares_home, _, _ = generar_pares_comparacion(productos_web, _old_by_id)
    _SLUG_TO_LABEL = {cfg["slug"]: cat_name for cat_name, cfg in CATEGORIA_CONFIG.items()}
    def _avg_kg_home(s):
        pa2, pb2 = _pares_home[s]
        return ((pa2.get("precio_por_kg_min") or 9999) + (pb2.get("precio_por_kg_min") or 9999)) / 2
    _top6_slugs = sorted(_pares_home.keys(), key=_avg_kg_home)[:6]
    comparaciones_populares_home = [
        {
            "slug":     s,
            "nombre_a": _pares_home[s][0].get("nombre_display") or _pares_home[s][0]["nombre_normalizado"],
            "nombre_b": _pares_home[s][1].get("nombre_display") or _pares_home[s][1]["nombre_normalizado"],
            "categoria": _pares_home[s][0]["categoria"],
            "categoria_label": _SLUG_TO_LABEL.get(_pares_home[s][0]["categoria"],
                                                   _pares_home[s][0]["categoria"].replace('-', ' ')),
        }
        for s in _top6_slugs
    ]

    generar_home(env, productos_web, last_updated, comparaciones_populares=comparaciones_populares_home, tiendas_cfg=tiendas_cfg)

    # Cargar pares de comparaciones.json para enlaces internos en categorías
    _comp_path = os.path.join(DATA_DIR, "comparaciones.json")
    _pares_json = []
    if os.path.exists(_comp_path):
        with open(_comp_path, encoding="utf-8") as _f:
            _pares_json = json.load(_f).get("pares", [])

    slugs_set = set(compare_slugs)
    for cat_raw, cfg in CATEGORIA_CONFIG.items():
        generar_categoria(env, cat_raw, cfg, productos_web, last_updated, slugs_comparacion=slugs_set, comparaciones_data=_pares_json, tiendas_afiliadas_cfg=tiendas_cfg)

    # 4c. Páginas de producto individuales
    print("\n📄 Generando páginas de producto...")
    slugs_producto = generar_paginas_producto(env, productos_web, last_updated, hist_by_id, comparaciones_data=_pares_json, hist_by_slug=_hbs)

    # 4d. Limpiar páginas de producto obsoletas (de builds anteriores)
    import shutil as _shutil
    slugs_producto_set = {s.strip("/") for s in slugs_producto}  # e.g. "proteina-whey/evobasic-whey-2kg-hsn"
    _cat_dirs = [cfg["slug"] for _, cfg in CATEGORIA_CONFIG.items()]
    eliminados_prod = 0
    for cat_dir_name in _cat_dirs:
        cat_path = os.path.join(DOCS_DIR, cat_dir_name)
        if not os.path.isdir(cat_path):
            continue
        for entry in os.listdir(cat_path):
            entry_path = os.path.join(cat_path, entry)
            if not os.path.isdir(entry_path):
                continue
            slug_key = f"{cat_dir_name}/{entry}"
            if slug_key not in slugs_producto_set:
                # Solo eliminar si tiene index.html (es una página, no otro recurso)
                idx = os.path.join(entry_path, "index.html")
                if os.path.exists(idx):
                    _shutil.rmtree(entry_path)
                    eliminados_prod += 1
    if eliminados_prod:
        print(f"🗑️  Limpiadas {eliminados_prod} páginas de producto obsoletas")

    # 4e. Una página de producto publicada nunca debe dar 404: si deja de generarse
    # (cambia de tienda más barata, pierde valoraciones, precio sospechoso...),
    # redirige a su categoría. La lista se acumula build a build.
    _hist_prod_path = os.path.join(DATA_DIR, "slugs_producto_historicos.json")
    _hist_prod: list = []
    if os.path.exists(_hist_prod_path):
        with open(_hist_prod_path, encoding="utf-8") as _f:
            _hist_prod = json.load(_f)
    _hist_prod_set = set(_hist_prod) | slugs_producto_set
    n_redir_prod = 0
    for _ruta in sorted(_hist_prod_set - slugs_producto_set):
        _cat_dir = _ruta.split("/")[0]
        _destino = f"/{_cat_dir}/"
        _outdir = os.path.join(DOCS_DIR, _ruta)
        os.makedirs(_outdir, exist_ok=True)
        with open(os.path.join(_outdir, "index.html"), "w", encoding="utf-8") as _f:
            _f.write(
                '<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8">'
                f'<meta http-equiv="refresh" content="0; url={_destino}">'
                f'<link rel="canonical" href="{SITE_URL}{_destino}">'
                '<title>Redirigiendo...</title></head><body>'
                f'<p>Esta página ha sido movida. <a href="{_destino}">Haz clic aquí si no eres redirigido automáticamente.</a></p>'
                '</body></html>'
            )
        n_redir_prod += 1
    with open(_hist_prod_path, "w", encoding="utf-8") as _f:
        json.dump(sorted(_hist_prod_set), _f, ensure_ascii=False, indent=2)
    if n_redir_prod:
        print(f"↪️  {n_redir_prod} página(s) de producto antiguas redirigen a su categoría")

    # 5. Páginas legales, test y sobre nosotros
    for pagina in PAGINAS_LEGALES:
        generar_pagina_legal(env, pagina, last_updated)

    generar_test(env, productos_web, last_updated)
    generar_ofertas(env, minimos_hoy, productos_web, hist_by_id, tiendas_cfg, last_updated)
    generar_black_friday(env, analisis_bf, productos_web, tiendas_cfg, last_updated)

    # 5b. Páginas de tiendas afiliadas
    if tiendas_cfg:
        print("\n🏪 Generando páginas de tiendas...")
        _cfg_por_nombre = {t["nombre"]: t for t in tiendas_cfg}
        if "HSN" in _cfg_por_nombre and "MyProtein" in _cfg_por_nombre:
            PAGINAS_VS_TIENDAS.append(generar_vs_tiendas(
                env, _cfg_por_nombre["HSN"], _cfg_por_nombre["MyProtein"],
                productos_web, hist_by_id, _pares_home, last_updated))
        generar_tiendas_index(env, tiendas_cfg, last_updated)
        for tienda in tiendas_cfg:
            generar_tienda(env, tienda, productos_web, last_updated)

    # 6. Sitemap, robots, .nojekyll
    print("\n📋 Generando ficheros auxiliares...")
    generar_sitemap(last_updated, compare_slugs=compare_slugs, tiendas_cfg=tiendas_cfg, product_slugs=None if PRODUCTO_NOINDEX else slugs_producto)
    generar_robots()
    generar_nojekyll()

    # 7. Checks post-build (redirecciones, links, tiendas, métricas, etc.)
    print("\n🔍 Ejecutando checks post-build...")
    _checks_ok = run_all_checks(
        productos_web,
        n_comparaciones=len(compare_slugs),
        grupos_multitienda=grupos_mt,
        docs_dir=DOCS_DIR,
        fechas_por_tienda=fechas_por_tienda,
        ids_faltantes_gen=_ids_faltantes_gen,
        productos_retirados=[
            p for p in _old_productos_web
            if p.get("precios") and all(pr.get("tienda") in TIENDAS_RETIRADAS for pr in p["precios"])
        ],
    )

    # Limpiar _precio_fresco después de los checks (el check lo necesita hasta aquí)
    for _p in productos_web:
        for _pr in _p.get("precios", []):
            _pr.pop("_precio_fresco", None)

    duracion = (datetime.now() - inicio).total_seconds()
    # +1 /test/ + 1 /ofertas/ + 1 /tiendas/ + len(tiendas_cfg) páginas de tienda individuales
    total_paginas = 1 + len(CATEGORIA_CONFIG) + len(PAGINAS_LEGALES) + 2 + len(compare_slugs) + len(slugs_producto) + (1 + len(tiendas_cfg) if tiendas_cfg else 0)

    print("\n" + "=" * 54)
    print(f"  BUILD COMPLETADO en {duracion:.1f}s")
    print(f"  {total_paginas} paginas HTML generadas en docs/")
    print(f"  {len(productos_web)} productos  |  {last_updated}")
    print(f"  {len(compare_slugs)} páginas de comparación")
    print()
    print("  SIGUIENTE PASO:")
    print('  git add docs/ data/ && git commit -m "build: update site"')
    print("  git push origin master")
    print("  -> Activa GitHub Pages: Settings > Pages > docs/")
    print("=" * 54)

    # Salir con error si cualquier comprobación crítica falló. El HTML y
    # products.json ya están generados y listos para commit — el workflow los
    # commitea antes de fallar, y el job falla para generar la notificación.
    _hay_error_final = False

    if _ids_faltantes_gen:
        ids_unicos = sorted(set(_ids_faltantes_gen))
        print(f"\n⚠️  AVISO: {len(ids_unicos)} ID(s) de comparaciones.json no resolvibles:")
        for fid in ids_unicos:
            print(f"   • {fid}")
        print("   Las comparaciones afectadas se mantienen del build anterior o se omiten.")
        # No _hay_error_final: las comparaciones degradadas no bloquean el build

    if _tiene_anomalias_precio:
        print("\n❌ ANOMALÍAS DE PRECIO detectadas (ver detalle arriba).")
        _hay_error_final = True

    if not _grupos_mt_ok:
        print("\n❌ CAÍDA DE GRUPOS MULTI-TIENDA detectada (ver detalle arriba).")
        _hay_error_final = True

    if not _checks_ok:
        print("\n❌ CHECKS POST-BUILD fallidos (ver detalle arriba).")
        _hay_error_final = True

    if _hay_error_final:
        sys.exit(1)
