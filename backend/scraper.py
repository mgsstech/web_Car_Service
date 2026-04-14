"""
Scraper multi-plataforma: Webmotors · OLX Autos · iCarros · MercadoLivre Carros
Todos os parâmetros são opcionais — busca livre por valor, ano, km, câmbio, cor.
"""

import asyncio
import re
from typing import Optional
from playwright.async_api import async_playwright


# ─── HELPERS ─────────────────────────────────────────────────────────────────

def _num(texto: str) -> Optional[float]:
    if not texto:
        return None
    try:
        nums = re.sub(r"[^\d]", "", str(texto))
        return float(nums) if nums else None
    except Exception:
        return None

def _ano(texto: str) -> Optional[int]:
    m = re.search(r"\b(19|20)\d{2}\b", str(texto))
    return int(m.group()) if m else None

def _normalizar(a: dict) -> dict:
    """Garante campos mínimos em todos os anúncios."""
    return {
        "titulo":     a.get("titulo", "Sem título").strip(),
        "preco":      a.get("preco") or 0,
        "preco_str":  a.get("preco_str", ""),
        "km":         a.get("km"),
        "ano":        a.get("ano"),
        "cambio":     a.get("cambio", ""),
        "cor":        a.get("cor", ""),
        "local":      a.get("local", "Não informado").strip(),
        "link":       a.get("link", ""),
        "qtd_fotos":  a.get("qtd_fotos", 0),
        "plataforma": a.get("plataforma", ""),
    }


# ─── WEBMOTORS ───────────────────────────────────────────────────────────────

async def _scrape_webmotors(page, marca, modelo, ano_min, ano_max,
                             preco_min, preco_max, km_max, cambio, cor, limite) -> list[dict]:
    partes = []
    if marca:  partes.append(marca.lower().replace(" ", "-"))
    if modelo: partes.append(modelo.lower().replace(" ", "-"))
    path = "/".join(partes) if partes else "carros"
    url  = f"https://www.webmotors.com.br/carros/estoque/{path}/"

    params = []
    if ano_min:   params.append(f"ano_de={ano_min}")
    if ano_max:   params.append(f"ano_ate={ano_max}")
    if preco_min: params.append(f"preco_de={int(preco_min)}")
    if preco_max: params.append(f"preco_ate={int(preco_max)}")
    if cambio:
        c = {"Manual":"manual","Automático":"automatico","CVT":"cvt","Automatizado":"automatizado"}.get(cambio,"")
        if c: params.append(f"cambio={c}")
    if params: url += "?" + "&".join(params)

    try:
        await page.goto(url, timeout=30000, wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        cards = []
        for sel in ["[class*='CardCar']","[class*='card-car']","[data-testid*='card']","article"]:
            cards = await page.query_selector_all(sel)
            if cards: break

        resultado = []
        for card in cards[:limite]:
            try:
                t_el = await card.query_selector("[class*='title'],[class*='Title'],h2,h3")
                titulo = (await t_el.inner_text()).strip() if t_el else ""
                p_el  = await card.query_selector("[class*='price'],[class*='Price'],[class*='valor']")
                p_txt = (await p_el.inner_text()).strip() if p_el else ""
                preco = _num(p_txt)
                k_el  = await card.query_selector("[class*='km'],[class*='Km'],[class*='mileage']")
                km    = int(_num(await k_el.inner_text()) or 0) or None if k_el else None
                a_el  = await card.query_selector("[class*='year'],[class*='Year'],[class*='ano']")
                ano_t = (await a_el.inner_text()) if a_el else titulo
                ano   = _ano(ano_t) or _ano(titulo)
                l_el  = await card.query_selector("[class*='location'],[class*='cidade'],[class*='city']")
                local = (await l_el.inner_text()).strip() if l_el else "Não informado"
                lk_el = await card.query_selector("a[href*='/carros/'],a[href*='webmotors']")
                href  = await lk_el.get_attribute("href") if lk_el else ""
                link  = f"https://www.webmotors.com.br{href}" if href and not href.startswith("http") else href
                imgs  = await card.query_selector_all("img")
                if titulo and preco:
                    resultado.append({"titulo":titulo,"preco":preco,"preco_str":p_txt,
                        "km":km,"ano":ano,"local":local,"link":link,
                        "qtd_fotos":len(imgs),"plataforma":"Webmotors"})
            except Exception:
                continue
        return resultado
    except Exception as e:
        print(f"[Webmotors] {e}")
        return []


# ─── OLX AUTOS ───────────────────────────────────────────────────────────────

async def _scrape_olx(page, marca, modelo, ano_min, ano_max,
                      preco_min, preco_max, km_max, cambio, cor, limite) -> list[dict]:
    q = " ".join(filter(None, [marca, modelo])) or "carros"
    url = f"https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios?q={q.replace(' ','+')}"
    if preco_min: url += f"&pe={int(preco_min)}"
    if preco_max: url += f"&ps={int(preco_max)}"

    try:
        await page.goto(url, timeout=30000, wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        cards = await page.query_selector_all("[data-lurker-detail='result_card'],[class*='AdCard'],[class*='adcard'],section[class*='sc-']")
        if not cards:
            cards = await page.query_selector_all("li[class*='sc-']")

        resultado = []
        for card in cards[:limite]:
            try:
                t_el  = await card.query_selector("h2,h3,[class*='title'],[class*='Title']")
                titulo = (await t_el.inner_text()).strip() if t_el else ""
                p_el  = await card.query_selector("[class*='price'],[class*='Price']")
                p_txt = (await p_el.inner_text()).strip() if p_el else ""
                preco = _num(p_txt)
                l_el  = await card.query_selector("[class*='location'],[class*='cidade']")
                local = (await l_el.inner_text()).strip() if l_el else "Não informado"
                a_el  = await card.query_selector("a[href*='olx.com.br']")
                link  = await a_el.get_attribute("href") if a_el else ""
                ano   = _ano(titulo)
                imgs  = await card.query_selector_all("img")
                if titulo and preco:
                    resultado.append({"titulo":titulo,"preco":preco,"preco_str":p_txt,
                        "km":None,"ano":ano,"local":local,"link":link,
                        "qtd_fotos":len(imgs),"plataforma":"OLX Autos"})
            except Exception:
                continue
        return resultado
    except Exception as e:
        print(f"[OLX] {e}")
        return []


# ─── ICARROS ─────────────────────────────────────────────────────────────────

async def _scrape_icarros(page, marca, modelo, ano_min, ano_max,
                           preco_min, preco_max, km_max, cambio, cor, limite) -> list[dict]:
    partes = []
    if marca:  partes.append(marca.lower())
    if modelo: partes.append(modelo.lower())
    path = "/".join(partes) if partes else "carros-usados"
    url  = f"https://www.icarros.com.br/ache/listaanuncios.jsp?sop=ord_2-ad_1&pag=1"
    if marca:  url += f"&mar={marca}"
    if modelo: url += f"&mod={modelo}"
    if ano_min: url += f"&anoI={ano_min}"
    if ano_max: url += f"&anoF={ano_max}"
    if preco_min: url += f"&preDe={int(preco_min)}"
    if preco_max: url += f"&preAte={int(preco_max)}"

    try:
        await page.goto(url, timeout=30000, wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        cards = await page.query_selector_all(".anuncio,.listing-item,[class*='listing'],[class*='card-anuncio']")
        if not cards:
            cards = await page.query_selector_all("article,.result")

        resultado = []
        for card in cards[:limite]:
            try:
                t_el  = await card.query_selector("h2,h3,.title,.titulo")
                titulo = (await t_el.inner_text()).strip() if t_el else ""
                p_el  = await card.query_selector(".price,.preco,[class*='price'],[class*='preco']")
                p_txt = (await p_el.inner_text()).strip() if p_el else ""
                preco = _num(p_txt)
                k_el  = await card.query_selector("[class*='km'],[class*='quilometragem']")
                km    = int(_num(await k_el.inner_text()) or 0) or None if k_el else None
                l_el  = await card.query_selector("[class*='local'],[class*='cidade'],[class*='location']")
                local = (await l_el.inner_text()).strip() if l_el else "Não informado"
                a_el  = await card.query_selector("a[href*='icarros']")
                link  = await a_el.get_attribute("href") if a_el else ""
                if link and not link.startswith("http"):
                    link = "https://www.icarros.com.br" + link
                ano   = _ano(titulo)
                imgs  = await card.query_selector_all("img")
                if titulo and preco:
                    resultado.append({"titulo":titulo,"preco":preco,"preco_str":p_txt,
                        "km":km,"ano":ano,"local":local,"link":link,
                        "qtd_fotos":len(imgs),"plataforma":"iCarros"})
            except Exception:
                continue
        return resultado
    except Exception as e:
        print(f"[iCarros] {e}")
        return []


# ─── MERCADO LIVRE ────────────────────────────────────────────────────────────

async def _scrape_mercadolivre(page, marca, modelo, ano_min, ano_max,
                                preco_min, preco_max, km_max, cambio, cor, limite) -> list[dict]:
    q = " ".join(filter(None, [marca, modelo])) or "carros usados"
    url = f"https://carros.mercadolivre.com.br/{q.replace(' ','-')}_OrderId_PRICE_NoIndex_True"
    if preco_min or preco_max:
        pmin = int(preco_min) if preco_min else "*"
        pmax = int(preco_max) if preco_max else "*"
        url += f"_PriceRange_{pmin}-{pmax}"

    try:
        await page.goto(url, timeout=30000, wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        cards = await page.query_selector_all(".ui-search-result,.poly-card,[class*='search-result']")
        if not cards:
            cards = await page.query_selector_all("li.ui-search-layout__item")

        resultado = []
        for card in cards[:limite]:
            try:
                t_el  = await card.query_selector("h2,h3,.poly-component__title,.ui-search-item__title")
                titulo = (await t_el.inner_text()).strip() if t_el else ""
                p_el  = await card.query_selector(".poly-price__current,.price-tag-fraction,[class*='price']")
                p_txt = (await p_el.inner_text()).strip() if p_el else ""
                preco = _num(p_txt)
                l_el  = await card.query_selector(".poly-component__location,.ui-search-item__location")
                local = (await l_el.inner_text()).strip() if l_el else "Não informado"
                a_el  = await card.query_selector("a[href*='mercadolivre'],a[href*='mercadolibre']")
                link  = await a_el.get_attribute("href") if a_el else ""
                ano   = _ano(titulo)
                imgs  = await card.query_selector_all("img")
                if titulo and preco:
                    resultado.append({"titulo":titulo,"preco":preco,"preco_str":p_txt,
                        "km":None,"ano":ano,"local":local,"link":link,
                        "qtd_fotos":len(imgs),"plataforma":"MercadoLivre"})
            except Exception:
                continue
        return resultado
    except Exception as e:
        print(f"[MercadoLivre] {e}")
        return []


# ─── ORQUESTRADOR MULTI-PLATAFORMA ───────────────────────────────────────────

SCRAPERS = {
    "webmotors":    _scrape_webmotors,
    "olx":          _scrape_olx,
    "icarros":      _scrape_icarros,
    "mercadolivre": _scrape_mercadolivre,
}

async def buscar_todas_plataformas(
    marca:      Optional[str]   = None,
    modelo:     Optional[str]   = None,
    versao:     Optional[str]   = None,
    ano_min:    Optional[int]   = None,
    ano_max:    Optional[int]   = None,
    preco_min:  Optional[float] = None,
    preco_max:  Optional[float] = None,
    km_max:     Optional[int]   = None,
    cambio:     Optional[str]   = None,
    cor:        Optional[str]   = None,
    plataformas: list[str]      = None,
    limite:     int             = 10,
) -> list[dict]:
    """
    Busca em paralelo em todas as plataformas selecionadas.
    Todos os filtros são opcionais — busca livre funciona sem marca/modelo.
    """
    if plataformas is None:
        plataformas = list(SCRAPERS.keys())

    # query base para busca livre
    q_modelo = " ".join(filter(None, [marca, modelo, versao]))

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox","--disable-dev-shm-usage","--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )

        tarefas = []
        for nome in plataformas:
            fn = SCRAPERS.get(nome)
            if fn:
                page = await context.new_page()
                tarefas.append(fn(page, marca, modelo, ano_min, ano_max,
                                  preco_min, preco_max, km_max, cambio, cor, limite))

        resultados_brutos = await asyncio.gather(*tarefas, return_exceptions=True)
        await browser.close()

    todos = []
    for res in resultados_brutos:
        if isinstance(res, list):
            for a in res:
                n = _normalizar(a)
                # Pós-filtros locais (km_max, cor) que nem toda URL suporta
                if km_max and n["km"] and n["km"] > km_max:
                    continue
                if cor and n["cor"] and cor.lower() not in n["cor"].lower():
                    continue
                if n["preco"] > 0:
                    todos.append(n)

    # Remove duplicatas pelo título+preço
    vistos = set()
    unicos = []
    for a in todos:
        chave = f"{a['titulo'][:40]}_{a['preco']}"
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(a)

    return unicos


# ─── MOCK (para testes sem scraping) ─────────────────────────────────────────

def gerar_mock_anuncios(
    busca: str,
    valor_fipe: float,
    n: int = 12,
    plataformas: list[str] = None,
) -> list[dict]:
    import random
    if plataformas is None:
        plataformas = ["Webmotors","OLX Autos","iCarros","MercadoLivre"]

    cambios = ["Manual","Manual","Automático","Automático","CVT"]
    cores   = ["Branco","Preto","Prata","Cinza","Vermelho","Azul","Branco Pérola"]
    cidades = ["São Paulo/SP","Campinas/SP","Guarulhos/SP","Belo Horizonte/MG",
               "Curitiba/PR","Porto Alegre/RS","Ribeirão Preto/SP"]

    anuncios = []
    for i in range(n):
        var   = random.uniform(0.62, 1.06)
        preco = round(valor_fipe * var, -2)
        km    = random.randint(8000, 185000)
        ano   = random.choice([2018,2019,2020,2021,2022,2023,2024])
        fotos = random.randint(4, 18)
        plat  = plataformas[i % len(plataformas)]
        cam   = random.choice(cambios)
        cor   = random.choice(cores)
        cid   = random.choice(cidades)
        anuncios.append({
            "titulo":    f"{busca} {ano} {cam}",
            "preco":     preco,
            "preco_str": f"R$ {int(preco):,}".replace(",", "."),
            "km":        km,
            "ano":       ano,
            "cambio":    cam,
            "cor":       cor,
            "local":     cid,
            "link":      f"https://exemplo.com.br/anuncio/{i+1}",
            "qtd_fotos": fotos,
            "plataforma": plat,
        })
    return anuncios
