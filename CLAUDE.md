# CLAUDE.md — StackFit

Este fichero te da el contexto que necesitas para trabajar en este repo sin que Javier te lo tenga que explicar cada vez. Léelo entero antes de tu primer cambio en una sesión nueva.

## Qué es

StackFit (https://stackfit.es) es un comparador de precios de suplementos deportivos para el mercado español. Normaliza todos los precios a **€/kg** para que el usuario vea cuál es la opción realmente más barata. Está pensado como sitio estático generado, sin backend ni base de datos en producción.

- Repo: `jortigosa7/Supplement-price-tracker`
- Dominio: stackfit.es (GitHub Pages, sirviendo `docs/`)
- Autor: Javier Ortigosa, primer año Ingeniería Matemática en UFV, ~6 meses de programación
- Estado: en producción pero pre-tracción, todavía iterando

## Arquitectura

```
scrapers/        → requests/BeautifulSoup (HSN, MyProtein, Nutritienda) + Store API (Hivital)
   ↓
data/products.json    (output normalizado a €/kg, schema flexible)
   ↓
build.py         → Jinja2 templates → docs/
   ↓
docs/            → GitHub Pages
```

Stack: Python 3 + BeautifulSoup + Jinja2 + vanilla JS en frontend. No hay React, no hay Node en build, no hay framework. **Mantén esto.** Cualquier propuesta de "vamos a meter Next.js / Astro / Vue" se rechaza salvo que Javier lo pida explícitamente.

### Tiendas cubiertas

HSN, MyProtein, Nutritienda, Hivital. Prozis se retiró en dic 2026 (ver "Tiendas retiradas").

### Categorías cubiertas

Proteína Whey, Proteína Vegana (subcategoría derivada de proteina-whey), Creatina, BCAA, Pre-Entreno. Todo normalizado a €/kg.

### Páginas generadas

- Home con filtros
- Páginas de categoría: `/proteina-whey/`, `/proteina-vegana/`, `/creatina/`, `/bcaa/`, `/pre-entreno/`
- 64 páginas de comparación en `/comparar/<producto-vs-producto>/` (fijas, desde `data/comparaciones.json`; 9 de ellas HSN vs MyProtein, fuente `afiliadas-HSN-MyProtein`)
- `/tiendas/hsn-vs-myprotein/`: comparativa entre tiendas afiliadas (ver "Tienda vs tienda")
- 116 páginas meta-refresh de redirección desde URLs viejas (no van en sitemap)
- Recomendador tipo quiz en `/test/`
- JSON-LD schema markup en todas

## Convenciones de código

- **Nombres**: variables y funciones en inglés, contenido/textos de UI en español.
- **Python**: estilo PEP 8 razonable, sin black agresivo. No reformatees ficheros enteros sin pedir.
- **Imports**: stdlib → terceros → locales, ordenados.
- **Logging**: usa `print` para scrapers (es scrappy y está bien), `logging` solo si Javier lo introduce.
- **Tipado**: no uses type hints exhaustivos. Hints solo en funciones públicas o donde aclaren algo de verdad.
- **Comentarios**: en español, solo cuando el código no se explica solo. No comentes lo obvio.
- **Commits**: mensajes en español, presente, imperativo. Ejemplo: "arregla selector de HSN para BCAA".
- **Campos del JSON de productos**: están en español (`imagen_url`, `precio_min`, `tienda_mas_barata`, `subcategoria_proteina`, `porcentaje_proteina`, `precio_por_kg_proteina`, `coste_mes`, etc.). Si añades campos nuevos, mantén esta convención.

## Frontend

- Tema oscuro con acento lima `#c8ff4d`.
- Fuentes: Space Grotesk (cuerpo + display). Había iteraciones previas con DM Sans + Instrument Serif y con Syne; si ves alguna de esas fuentes en el código, pregunta antes de cambiar.
- Vanilla JS, sin frameworks. CSS plano, sin Tailwind (a no ser que Javier lo pida).
- Móvil first: la mayoría del tráfico esperado es móvil.

## Estado actual

### Funciona

- Build estático completo y desplegado.
- Scrapers de HSN y MyProtein: extraen peso correctamente (fix mayo 2026); precio €/kg correcto usando `seleccionar_mejor_formato()` de `scrapers/base.py` (sep 2026). La función es común a HSN y MyProtein: de todos los formatos disponibles elige el de menor €/kg, garantizando que precio y peso vienen del mismo formato. HSN extrae todos los option_id del select y sus precios desde optionPrices JSON de Magento antes de elegir. MyProtein precio siempre fresco (sep 2026): ya no usa caché para precio/variantes — cada producto fetchea su página de detalle en cada scrape, igual que HSN.
- Scraper de Nutritienda: migrado a JSON-LD (sep 2026). `MAX_POR_CATEGORIA=80`; catálogo persistente en `data/nutritienda_catalog.json` — un producto del catálogo que cae del top-80 se recupera siempre con precio fresco (no caché); los que dan 404 se eliminan automáticamente; los que tienen todos los variants OutOfStock se excluyen (fix sep 2026, evita mezcla de precio-tamaño en AggregateOffer). Cap no se sube: Nutritienda ya es >50% del catálogo y no hay afiliación.
- Sistema de filtros y comparador.
- Quiz recomendador.
- Afiliación HSN activa (ID `JORTIGOSA`) — los enlaces ya van con afiliado.
- Afiliación MyProtein Awin activa (oct 2026, MID `10603`) — enlaces convertidos en `build.py::aplicar_afiliados_awin()`, igual que HSN. `añadir_afiliados.py` no tiene efecto sobre MyProtein porque `build.py` regenera `products.json` sobreescribiendo los enlaces.
- Tag de Amazon `suplemento0f1-21` activo (requiere ventas para mantenerse).
- Google Search Console configurado, indexación en fase temprana.
- Imágenes de producto: cascade webp local → imagen_url del CDN → placeholder SVG.
- SEO titles y meta descriptions de categoría con mes/año dinámico.
- `nombre_display` (sep 2026): campo de visualización limpio generado en `build.py::limpiar_nombre_display()`. Quita ruido del sufijo `|▸→` (stores, slogans), preserva variantes reales (Isolate, CFM, Vegan, Oats, + Creatina...), añade peso/formato si el nombre base no lo tiene, normaliza capitalización española y decimal con coma. `nombre_normalizado` no cambia — sigue siendo la base de IDs y slugs.
- Imágenes HSN (sep 2026): el scraper extrae og:image / JSON-LD `image` de la caché de detalle sin peticiones extra. Listing image tiene prioridad sobre imagen de detalle. `hsn_highlight.svg` ignorado en toda la cascade.
- Bloque destacados HSN en home (sep 2026): filtrado a `proteina-whey` + `creatina`, excluye productos non-suplemento (bicarbonato, ácido málico, claras...), ordenado por `store_rating_count` desc.
- "Comparativas frecuentes" en páginas de categoría (sep 2026): bloque estático generado desde `data/comparaciones.json` filtrado por categoría del par.
- Ticker de precios eliminado del diseño (sep 2026). Sparklines de evolución de precio en tarjetas se mantienen (`compute_spark_data()` en `build_additions.py`).
- `ENABLE_ALERTAS = False` en `build.py`: flag para sección de alertas de precio. Desactivado.
- Scraper Hivital (oct 2026): WooCommerce Store API pública; productos deportivos (whey, isolate, vegana, creatina, BCAA); enlace de afiliado Awin cread.php (MID 20039). Hivital en MARCAS_NORM para agrupar con los productos Hivital de Nutritienda. Soporta productos variable (una entrada por variación) y agotados.
- Catálogo persistente HSN (oct 2026): igual que Nutritienda. URLs de productos HSN guardadas en `data/hsn_catalog.json`. Productos que salen de listados (agotados u OOS) se recuperan directamente con petición fresca y si `isSalable:false` se marcan `agotado=True`. Productos que dan 404 se eliminan del catálogo. Al inicializar vacío, el catálogo se puebla desde el dataset más reciente en `datasets/`.
- Página `/proteina-vegana/` (oct 2026): categoría derivada de `proteina-whey`. Los productos se clasifican en `subcategoria_proteina` = `whey` / `vegana` / `otra` en `build.py::_subcategoria_proteina()` mediante keywords (`_WHEY_KW`, `_VEGANA_KW`, `_OTRA_KW`) y fallback al campo `protein_subtype` del scraper. La página `/proteina-whey/` muestra solo whey en el listado principal + sección "otras proteínas" (caseína, huevo, colágeno) debajo. Actualmente: ~144 whey, 17 vegana, 15 otra.
- Métricas nutricionales en tarjetas (oct 2026): `porcentaje_proteina` = protein_per_serving_g/serving_size_g (solo si 0.30–1.0), `precio_por_kg_proteina` = precio_por_kg_min/porcentaje_proteina. Para creatina monohidrato en polvo (excluye caps/blends/+): `coste_mes` = precio_por_kg_min × 0.150. Todos los campos en `products.json`; se muestran en tarjetas de categoría y en tabla de comparaciones. Opción de ordenar por €/kg proteína en categorías y home.
- JSON-LD en páginas de comparación (oct 2026): cada producto usa `AggregateOffer` con `lowPrice`/`highPrice`/`offerCount` + `image` desde `img_src_abs` (URL absoluta). Productos sin precio/agotados no emiten bloque Product. `checks.py::_check_jsonld_products()` valida que cada Product tenga `name` y `offers.lowPrice`; imagen ausente genera aviso (no error, Prozis suele carecer de imagen local).
- Catálogo persistente MyProtein y Prozis (oct 2026): mismo patrón. `data/myprotein_catalog.json` y `data/prozis_catalog.json`. Máximo 30 fichas recuperadas por tienda y run, priorizando productos que aparezcan en `data/comparaciones.json`. Para MyProtein: requests normal. Para Prozis: Playwright (misma página del listado). Agotado: nombre y peso del catálogo, precio fresco de JSON-LD. Seed inicial desde los datasets de los últimos 30 días cuando el catálogo está vacío. El nombre del catálogo ya lleva peso: en MyProtein `_nombre_con_formato()` lo sustituye por el del formato elegido si es distinto (con dos pesos, `extraer_peso_kg` cogía el primero: Batidos Essential salía a 6 €/kg en vez de 15). Si coincide se deja duplicado ("Total Protein 5kg 5kg") para no cambiar el ID. El enlace de MyProtein lleva `?variation=<sku>` de la variante elegida (nov 2026): `_url_variante()` en el scraper → campo `url_variante` → solo lo usa `aplicar_afiliados_awin()` (`url_afiliado` sigue siendo la ficha base porque es clave en el build). Sin él MyProtein abre su variante por defecto y el usuario ve otro precio (Batidos Essential: 15 € el 1 kg en tres sabores, la ficha abría el 2,5 kg de chocolate a 31,60 €/kg). Los sabores agotados no cuentan para elegir formato si queda alguno con stock. Para comparar URLs entre builds usar `scrapers.base.url_canonica()` (quita Awin y `?variation=`).
- Títulos de comparación (oct 2026, rama ctr-404): formato `{nombre_corto A} vs {nombre_corto B}: {€/kg A} vs {€/kg B} €/kg y opiniones`. Sin año, sin truncar nombres. Si >65: quita " y opiniones", luego "precio y opiniones"; si sigue >65 se acepta. Los nombres cortos viven en `data/nombres_cortos.json` (36 entradas, sin abreviaturas: "sin edulcorantes" no "SE", "Whey Isolate" no "WPI"). `checks.py::_check_titulos_duplicados()` falla si dos páginas comparten título o meta description.
- Redirecciones históricas (oct 2026, rama ctr-404): 1.695 slugs de `/comparar/` sacados de git log viven en `data/slugs_historicos.json`. El build genera meta-refresh para cada uno sin página real. Prioridad: (A) par actual, (B) comparación afín, (C) keywords del slug, (D) BreadcrumbList git con caché en `data/categorias_slug_hist_cache.json`, (E) `/comparar/` con aviso. `_check_slugs_historicos` en checks.py valida cobertura total.

- Páginas de producto (nov 2026, rama paginas-producto): `/<categoria>/<slug_producto>/`, ~79 productos de tiendas afiliadas con ≥20 valoraciones y ≥5 fechas de historial. `slug_producto` = `slug_publico` sin el token de peso, para que la URL no cambie cuando la tienda cambia el formato más barato; `slug_publico` (con peso) sigue siendo la base de las URLs de comparación y **no se toca**. Nombres en `data/nombres_cortos.json` con clave `slug_producto`, escritos a mano (nunca generados desde los títulos). El veredicto compara en € solo con el historial del formato actual; si hay <5 fechas de ese formato, compara en €/kg y lo dice, pero solo con formatos de la mitad al doble de peso (`FACTOR_FORMATO_PARECIDO`): un bote de prueba de 300 g no se vende al mismo €/kg que uno de 2,25 kg (Essential Whey, nov 2026). El peso de cada formato sale del ID (`_TOKEN_PESO_ID`): el decimal solo existe en kg y no empieza por 0, porque `bcaa-2-1-1-250g` se leía como 1,25 g y `evordx-2-0-1kg` como 0,1 kg. Alternativas y ranking: mismo tipo y una sola métrica (€/kg de proteína si hay 3 comparables, si no €/kg; en whey, después otros tipos de whey); el tipo "otra" no tiene ranking ni alternativas. Se excluyen los productos con precio imposible (`IDS_PRECIO_SOSPECHOSO`, Reglas 1 y 3 de `verificar_anomalias_precio`). Un producto agotado conserva su página: aviso de agotado, último precio, sin ranking y alternativas con stock (`_producto_referencia()` usa el último precio como €/kg de referencia); en la categoría aparece en "Otros formatos" con enlace a su página. Una URL de producto publicada que deja de generarse redirige a su categoría (`data/slugs_producto_historicos.json`). Después de tocar algo de esto: `python build.py && python tests/verificar_paginas_producto.py` tiene que dar "Todo OK". **Noindex desde dic 2026** (`PRODUCTO_NOINDEX = True` en `build.py`): llevan `noindex, follow` y salen del sitemap, porque Google rastreó las ~80 de noviembre, no indexó ninguna y el 15 nov hundió las impresiones de todo el sitio. El CHECK 4 compara el sitemap (`n_sitemap_indexable`) y las páginas de producto aparte (`n_paginas_producto`): que una página de producto desaparezca solo da aviso, porque entran y salen según sus requisitos (p. ej. MyProtein cambia de formato, el ID cambia y el nuevo no tiene historial). Para volver a indexarlas, poner el flag a False.

- Agotados en tiendas afiliadas (nov 2026): `_url_avisame()` en `build.py`. Si un producto está agotado en HSN/MyProtein/Hivital, la comparación y la página de producto mantienen un botón "Avísame en {tienda} cuando vuelva" con el enlace de afiliado (la visita llega con nuestro ID aunque no haya stock). En la página de producto agotado, la alternativa más barata con stock de tienda afiliada ocupa el botón principal (`alternativa_stock`). En la comparación, si solo uno tiene stock, "Mejor precio" es ese ("el único con stock") y la meta description dice que el otro está agotado. En tiendas sin afiliación no se enlaza el agotado. Motivo: Evobasic (la página con ~40 % de los clics) se agotó el 5 nov y la web se quedó sin enlace a HSN para quien la buscaba.
- Precios imposibles fuera de listados (nov 2026): `IDS_PRECIO_IMPOSIBLE` (solo Regla 1, €/kg < 20 % de la mediana) hace que `_excluir_producto()` mande el producto a "Otros productos". Antes un error de formato de MyProtein (Batidos Essential, 6 €/kg) salía como el más barato de `/proteina-whey/` y en la home.

- Tienda vs tienda (nov 2026): `generar_vs_tiendas()` genera `/tiendas/hsn-vs-myprotein/` solo con datos del catálogo: el más barato y la mediana de €/kg por tipo de producto (`_VS_FILAS`, sin mezclas), % de productos con rebaja >25 % sobre su mediana de 90 días y valoración media. Las dos tiendas son afiliadas: gane la que gane, el clic cuenta. Enlazada desde `/tiendas/`, las fichas de HSN y MyProtein y el sitemap. Busca "hsn o myprotein" / "hsn vs myprotein", que ya daban impresiones sin página propia.
- Aviso de ofertas (nov 2026): franja bajo la cabecera en todas las páginas menos `/ofertas/` con el número de mínimos reales de hoy (`N_MINIMOS_HOY`). Del 14 nov al 1 dic añade "Black Friday" (`_es_temporada_black_friday`). Si no hay mínimos, no sale.

- Códigos de descuento (nov 2026): `data/codigos_descuento.json` (a mano) → `cargar_codigos_descuento()` → `{{ codigo_tienda(tienda) }}` debajo del botón de la tienda en categorías, portada, comparativas, producto, ofertas, fichas de tienda y HSN vs MyProtein. Solo códigos que da el programa de afiliación (las condiciones de Awin de MyProtein prohíben otros) y siempre con fecha de fin visible: enseñar uno caducado puede costar la expulsión. El build no los muestra fuera de fechas y un JS en `base.html` los quita si la fecha ya pasó aunque no haya build. MyProtein no da códigos exclusivos (respuesta de su affiliate manager, 11 nov 2026): se usa el genérico de Awin MYPCODE (10 %, hasta 31/1/2027). Cuando caduque, mirar en Awin → Herramientas → Mis ofertas → códigos descuento de anunciantes adheridos.

- Black Friday (nov 2026): `black_friday.py` compara cada producto (mismo ID, misma tienda, en €) con lo que costaba ANTES de noviembre (`REFERENCIA_FIN` = 1 nov): precio habitual = mediana de 90 días, mínimo previo = mínimo de 30 días. Estados: rebaja real (< mínimo previo y ≥5 % bajo el habitual), rebajado, precio de siempre (±5 %), más caro. Referencia fija porque las tiendas empiezan antes del viernes y una ventana móvil dejaría de contar una oferta al segundo día. No usamos el "precio antes" de las tiendas (no lo scrapeamos). `/black-friday/`: cifras agregadas de las 5 tiendas SIN desglose por tienda (decisión pendiente de Javier: nombrar tiendas puede molestar a afiliados) y listados con enlace solo de afiliadas; durante la campaña (14 nov–1 dic) la franja de ofertas apunta aquí; con listados hasta 7 días después de Cyber Monday. `informe_black_friday.py [--json ruta]`: cifras del informe de prensa (subida previa a primeros de noviembre, mejor precio de la campaña, "rebaja sobre precio inflado"), global, por tienda y por tipo. Para 2027: cambiar las tres fechas de `black_friday.py`. Tests: `tests/test_black_friday.py`.

- Anomalías de precio (nov 2026): en MyProtein y, desde dic 2026, Prozis (`TIENDAS_REBAJAS_FRECUENTES`) una bajada >40 % (Regla 2) es aviso, no error, porque sus rebajas del 40-60 % son casi semanales (las de Prozis del 40 % en Navidad tumbaron dos builds y se saltaron los avisos de Telegram); en el resto de tiendas sigue siendo error. Así el job en rojo vuelve a significar que algo se ha roto.

- Rebajas verificadas a mano (nov 2026): `data/precios_verificados.json` (a mano) + `precios_verificados.py`. Una rebaja real puede caer tan bajo como el bug del precio "desde" (Black Friday 2026: creatina 1 kg de MyProtein a 12 €, -83 %) y tumbar el build, con lo que no salen los avisos de Telegram. Cada entrada lleva `id`, `tienda`, `precio` exacto y `hasta`; si coinciden los tres y no ha caducado, se saltan las Reglas 1-3 de `verificar_anomalias_precio`, el CHECK 7 bajo, el history-guard y el tope de caída de `minimos.py` y `black_friday.py`. Si la tienda cambia el precio, los checks vuelven a saltar. Comprobar siempre el precio en la web de la tienda antes de añadir una entrada.
- Ofertas / mínimos reales (nov 2026, rama ofertas-minimos): `minimos.py` decide qué productos están hoy en "mínimo real" — precio ≤ mínimo de los últimos 90 días, ≥7 % por debajo de la mediana, y a ese precio como mucho el 25 % de las observaciones (así una rebaja que se repite cada semana no cuenta). Solo compara un producto consigo mismo (mismo ID = mismo formato, misma tienda), solo en tiendas afiliadas y solo si esa tienda es la más barata; exige ≥8 fechas y ≥30 días de historial; descarta caídas >50 % e `IDS_PRECIO_SOSPECHOSO`. Además, con la rebaja tiene que quedar entre los más baratos de su tipo (`es_competitivo()`: puesto ≤ `MAX_PUESTO` = 5 y en la mitad barata, con `_posicion_categoria()` de las páginas de producto, contra todas las tiendas); sin ranking (tipo "otra", <3 comparables) no entra. Motivo: el 13 nov salió una creatina Creapure a 59,99 €/kg (28.ª de 76) cuando había monohidrato a 13,90 €/kg. En el backtest de oct-nov 2026 deja 22 de 38 avisos y casi todos son de HSN. El aviso y `/ofertas/` dicen el puesto (`puesto_texto`). `build.py` escribe `data/minimos.json` y genera `/ofertas/` (en sitemap, nav y pie); la página dice los días reales de historial de cada producto, nunca "mínimo histórico". `avisos_telegram.py` publica en el canal los mínimos nuevos (tope 3 al día, no repite un producto en 21 días salvo que baje otro 3 %, estado en `data/avisos_enviados.json`) y corre en el workflow después del build y antes del commit, solo si el build ha ido bien. Canal `@stackfit` (https://t.me/stackfit) funcionando desde el 13 nov 2026 con los secrets `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`; sin ellos no publica nada. Tests: `python -m pytest tests/test_minimos.py`. Esto no es la sección de alertas por usuario (`ENABLE_ALERTAS`, que sigue desactivada): es difusión a un canal, sin datos personales. La caja para unirse al canal es `templates/_canal.html` (páginas de producto, comparaciones; enlace en el pie; bloques propios en `/ofertas/` y `/black-friday/`); su texto no promete avisar de un producto concreto, porque el canal no lo hace.

- Variantes de HSN (dic 2026): el 23 dic HSN quitó el `<select>` de formatos. Peso, precio y stock salen ahora del JSON `initConfigurableOptions(...)` (`_extraer_config_variantes()` y `_formato_desde_config()` en `scrapers/hsn.py`; el `<select>` queda de reserva). El formato se elige por €/kg aunque esté agotado, para que el ID no cambie con el stock; el precio es el del sabor más barato con stock de ese formato. En cápsulas se elige el menor precio por toma con stock y se guardan sus tomas. **Nunca usar el precio del listado con el nombre anterior**: es el "Desde" del bote pequeño y publicó Evobasic 2 kg a 12,30 €. Una ficha ilegible conserva su último dato bueno hasta 7 días (`conservar_dato_anterior()`); si se confirma menos de la mitad de los precios se descarta el scrape entero, la tienda va con el dataset anterior y CHECK SCRAPE da error (`tiendas_en_fallback` en `scrape_stats.json`). Tests: `tests/test_hsn_variantes.py`.
- Scrapes descartados (dic 2026): `SCRAPES_DESCARTADOS` en `scrapers/base.py`, pares (tienda, fecha) guardados con precios erróneos. El build los borra del historial y `scraper.py` no los usa como dato anterior. Si se publica otro scrape malo, añadir ahí la fecha en vez de editar `data/`.
- Fecha de la web (dic 2026): `fecha_web_y_desfasadas()` en `build.py`. Es la de la tienda peor actualizada sin contar `TIENDAS_SOLO_AVISO` (Prozis caído dejaba toda la web y el lastmod del sitemap en el 10 de diciembre); las que van por detrás se avisan aparte con su fecha ("Prozis: precios del 10 de diciembre").

- Tiendas retiradas (dic 2026): `TIENDAS_RETIRADAS` en `scrapers/base.py`. Prozis fuera porque no hay afiliación y su web bloquea el scraper a ratos (publicábamos precios de hace semanas). `scraper.py` no la scrapea ni la recupera del dataset anterior, y el build quita sus productos de los datasets guardados; el historial de precios se conserva. Sus 2 comparaciones están en `"retirados"` de `data/comparaciones.json` y redirigen a su categoría. Para quitar otra comparación a propósito, moverla ahí y añadir la redirección en `data/redirecciones.json`: el CHECK 4 descuenta los pares retirados nuevos y no da error porque baje el sitemap. **Para recuperar Prozis**: sacarla de `TIENDAS_RETIRADAS`, devolver los 2 pares a `"pares"` y quitar sus redirecciones, y volver a poner en `scrape-and-build.yml` el paso `playwright install chromium --with-deps` (solo lo usaba Prozis).

### Roto o pendiente

- **GitHub Actions**: timeout del job subido a 90 min (nov 2026; un run normal dura 40-47 min). El paso de build tiene `continue-on-error: true` — si build.py sale con error (ej. pares degradados), el workflow commitea y pushea igualmente, y después falla el job para generar notificación.
- **`añadir_afiliados.py`**: staged y listo, pero con MyProtein ya integrado en build.py tiene menos relevancia. Aún podría usarse para Prozis y Nutritienda si se aprueban.

### Decisiones tomadas que no se revisan sin pedir

- Stack estático (no migrar a SSR/SPA).
- Solo se añaden tiendas con afiliación activa (Awin u otro programa). Hivital añadida en oct 2026 (Awin, MID 20039). No añadir tiendas sin afiliación hasta estabilizar tráfico.
- Categoría perfumes / cualquier comparador paralelo: **no**. Ya se descartó.

## Deuda técnica conocida

- **IDs de producto con "desconocida"**: hay productos legacy cuyos IDs internos contienen "desconocida" (antes del fix de marca de mayo 2026). Ejemplos: `evobasic-whey-2kg-desconocida`, `evocreatine-500g-desconocida`. Los IDs internos se preservan para no romper el historial de precios. Las URLs públicas de comparación ya no usan el ID — usan el campo `slug_publico` (limpio, sin "desconocida"). Las URLs viejas (con ID) están en `data/redirecciones.json` y el build genera páginas meta-refresh para ellas.
- **`slug_publico`**: campo de cada producto en `products.json` y en `productos_web`. Se genera en `build.py::convertir_a_schema_web()` a partir de `nombre_normalizado` + `marca` (con marca ya corregida), sin "desconocida", sin cortes a mitad de palabra (límite 60 chars por fronteras de token). Es la base de las URLs de comparación desde la rama `limpieza-seo`. Si se detectan colisiones, se añade sufijo `-2`, `-3`, etc.
- **`data/comparaciones.json`**: lista fija de 57 pares aprobados (Grupo A de GSC + Grupo B natural + PROD-MISSING recuperados + CTR-404). El build genera comparaciones exclusivamente a partir de este fichero, no por combinatoria. Para añadir/quitar un par hay que editar este fichero. **2 pares irrecuperables**: ambos implican Gold Standard 2000g ON y BiotechUSA Iso Whey Zero (ya no existen como SKUs actuales). El build falla con sys.exit(1) si algún ID no resuelve a un producto del catálogo.
- **Comparaciones irrecuperables — fallback de scan (oct 2026)**: si el fallback de `_old_by_id` falla (products.json ya sobreescrito por un build anterior fallido), `build.py::_slugs_comparaciones_existentes_para_ids()` escanea `docs/comparar/` buscando directorios cuyo nombre contenga la raíz del ID (sin último token). Las páginas encontradas se añaden a `_slugs_degradados` para que `limpiar_comparar_dir()` las preserve. `n_comparaciones` en CHECK 4 se cuenta como páginas regeneradas + páginas preservadas.
- **`data/redirecciones.json`**: 116 redirecciones desde URLs viejas (ID-based) hacia nuevas URLs (slug_publico). El build genera páginas meta-refresh para estas rutas; no van en el sitemap.
- **`protein_subtype` incompleto**: el campo solo está bien relleno en HSN. En MyProtein, Prozis y Nutritienda la mayoría de productos cae en `sin_subtipo`. Además, los isolados e hidrolizados de HSN (Evolate, Evohydro) están clasificados dentro de `whey` en vez de en su subtipo correspondiente. Antes de crear subcategorías por tipo de proteína hay que clasificar bien el subtipo en las cuatro tiendas.
- **€/kg en MyProtein**: scraper ahora elige el formato con mejor €/kg (sep 2026). Antes cogía el de menor peso (a menudo una muestra), lo que daba €/kg desorbitados. Con el fix se muestra el formato más económico por kg.
- **check 7 monodosis**: productos <100g con €/kg alto generan aviso (print), no error. Productos ≥100g siguen siendo error. Razón: monodosis legítimas (10g sachets) tienen €/kg alto por definición.
- **check 8b slugs**: avisa siempre que un `slug_publico` desaparezca respecto al build anterior — significa URL pública cambiada. Sin umbral de porcentaje. Los slugs se guardan en `data/build_stats.json`.
- **check precio_fresco**: error si algún producto MyProtein tiene `_precio_fresco != True` en `precios[]` de `productos_web`. El flag lo setea el scraper, persiste en el dataset (columna `_precio_fresco` de `guardar_dataset`), pasa por `matching.py` y lo limpia `build.py` después de los checks. Si el scraper falla al fetchear un detalle, el producto usa el precio del listing como fallback y el check lo detecta.

## Pending / ideas en la nevera

- Proyecto paralelo de estadísticas de fútbol como práctica de análisis de datos (independiente de StackFit, en el mismo perfil de GitHub o repo aparte).
- Histórico de precios agregado como ángulo de prensa para outreach (ver más abajo).
- Reactivar OAuth de `get_token.py` en el proyecto del blog `musculoresultados.blogspot.com` (n8n + Groq + Blogger API), bloqueado por refresco de token.

## outreach/

Carpeta nueva con automatización de outreach a creadores y medios fitness españoles. Genera drafts personalizados con Groq usando datos de `data/products.json`, los deja en `outreach/borradores/` para que Javier los revise antes de enviar.

Subcomandos: `drafts`, `followup`, `status`, `mark`. Ver `outreach/README.md`.

Si trabajas aquí: **nunca añadas envío automático real sin pedir.** El diseño es deliberadamente "human in the loop".

## Cómo trabaja Javier

- Comunicación en **español**, tono directo y casual, sin floritura literaria.
- Respuestas **breves y aterrizadas**. Nada de "¡Qué pregunta tan interesante!" ni preámbulos.
- Empuja propuestas concretas. Si una idea tiene un trade-off real, dilo claro antes de implementar.
- Está aprendiendo. Cuando hagas algo no trivial, explica **por qué** brevemente, no solo el qué.
- Le interesa Data Science / ML como salida profesional. Si un cambio se cruza con eso (análisis de datos del propio catálogo, modelos, etc.), márcalo.
- Está en exámenes de Cálculo II ahora mismo (mayo 2026). No es contexto del repo pero puede afectar disponibilidad / ritmo de revisión.

## Scrapers: nunca uses scripts de merge parciales

Para scrapear una sola tienda (cuando un scraper está roto o hay que forzar un refresh) usa siempre `python scraper.py`, no scripts de merge sueltos. Los scripts de merge copian los productos de las otras tiendas desde el dataset anterior con su `fecha_scraping` original. El resultado es un fichero con nombre de hoy pero precios de hace días en las tiendas no scrapeadas, y ninguna guardia lo detecta porque al menos una tienda sí tiene datos frescos. En el incidente de sep 2026 esto propagó fechas del 7 de sep durante once días sin que la web lo mostrara.

`scraper.py` ya gestiona el caso de un scraper roto: si una tienda devuelve 0 productos activa el tienda-level fallback internamente, preserva la `fecha_scraping` real, y el check de `checks.py` alertará si la tienda lleva más de 7 días sin datos frescos.

## Commits

- Nunca commitear `docs/` ni `data/` en cambios manuales de código. La web solo la regenera el workflow de GitHub Actions con datos recién scrapeados. Si hace falta reconstruir en local, hacer antes `git pull` y comprobar que el dataset más reciente en `datasets/` es de hoy o de ayer.

## Antes de hacer cambios grandes

1. Lee la sección **Decisiones tomadas que no se revisan**.
2. Si el cambio toca scrapers, prueba localmente con un solo producto antes de tocar la suite.
3. Si toca `build.py` o templates, corre el build completo y revisa que `docs/` siga teniendo las ~240 páginas de comparación.
4. Si toca afiliación, **no toques los IDs activos** sin confirmación explícita.

## Comandos típicos

```bash
# Build local
python build.py

# Correr un scraper individual
python scrapers/hsn.py

# Servir docs/ local para revisar
python -m http.server 8000 -d docs

# Outreach
cd outreach && python outreach.py status
```

## Mantenimiento de este fichero

Actualizar CLAUDE.md al cerrar una sesión cuando:
- Se cierra un bug o se mueve algo de "Roto" a "Funciona".
- Se toma una decisión técnica con impacto futuro (añadir a "Decisiones tomadas" o "Deuda técnica").
- Cambia una convención de código o de commits.

No documentar cada cambio menor (refactors pequeños, tweaks de CSS, ajustes de copy). El historial de git cubre eso.
