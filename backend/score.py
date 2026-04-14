"""
Motor de score de oportunidade de compra.

REGRA CENTRAL DE FIPE:
  - Busca com modelo definido  → valor_fipe vem da consulta real ao modelo
  - Busca livre (sem modelo)   → cada anúncio consulta sua própria FIPE pelo título
  - Se FIPE não for encontrada → score só por qualidade, margem fica como None (não exibida)

Nunca usa valor estimado (preco_max * 1.15) como base de margem.
"""

from dataclasses import dataclass, field
from typing import Optional
import re


@dataclass
class Anuncio:
    titulo:        str
    preco:         float
    preco_str:     str
    km:            Optional[int]
    ano:           Optional[int]
    cambio:        str
    cor:           str
    local:         str
    link:          str
    qtd_fotos:     int
    plataforma:    str
    valor_fipe:    Optional[float] = None   # None = FIPE não encontrada
    fipe_fonte:    str             = ""     # "modelo_selecionado" | "titulo_anuncio" | "nao_encontrada"
    score:         float           = 0.0
    margem_pct:    Optional[float] = None   # None = não calculável
    classificacao: str             = ""
    justificativa: str             = ""
    detalhes_score: dict           = field(default_factory=dict)


# ─── EXTRAÇÃO DE MODELO DO TÍTULO ─────────────────────────────────────────────

# Palavras-chave de modelos conhecidos → chave de busca na FIPE
MODELOS_CONHECIDOS = {
    # Volkswagen
    "POLO":       "Polo",
    "GOL":        "Gol",
    "VIRTUS":     "Virtus",
    "T-CROSS":    "T-Cross",
    "TIGUAN":     "Tiguan",
    "SAVEIRO":    "Saveiro",
    # Hyundai
    "HB20":       "HB20",
    "HB20S":      "HB20S",
    "CRETA":      "Creta",
    "IX35":       "ix35",
    # Chevrolet
    "ONIX":       "Onix",
    "TRACKER":    "Tracker",
    "CRUZE":      "Cruze",
    "S10":        "S10",
    "SPIN":       "Spin",
    # Fiat
    "ARGO":       "Argo",
    "MOBI":       "Mobi",
    "CRONOS":     "Cronos",
    "TORO":       "Toro",
    "STRADA":     "Strada",
    "UNO":        "Uno",
    "PALIO":      "Palio",
    # Toyota
    "COROLLA":    "Corolla",
    "HILUX":      "Hilux",
    "YARIS":      "Yaris",
    "RAV4":       "RAV4",
    "SW4":        "SW4",
    # Honda
    "CIVIC":      "Civic",
    "HRV":        "HR-V",
    "HR-V":       "HR-V",
    "FIT":        "Fit",
    "CITY":       "City",
    # Jeep
    "RENEGADE":   "Renegade",
    "COMPASS":    "Compass",
    # Renault
    "KWID":       "Kwid",
    "SANDERO":    "Sandero",
    "DUSTER":     "Duster",
    "LOGAN":      "Logan",
    "CAPTUR":     "Captur",
    # Nissan
    "KICKS":      "Kicks",
    "MARCH":      "March",
    "FRONTIER":   "Frontier",
    # Ford
    "KA":         "Ka",
    "RANGER":     "Ranger",
    "ECOSPORT":   "EcoSport",
    # Mitsubishi
    "OUTLANDER":  "Outlander",
    "ECLIPSE":    "Eclipse Cross",
    # Caoa Chery / GWM
    "TIGGO":      "Tiggo",
    "HAVAL":      "Haval",
}

def extrair_modelo_do_titulo(titulo: str) -> Optional[str]:
    """
    Tenta identificar o modelo do veículo pelo título do anúncio.
    Retorna a chave de busca para a FIPE ou None.
    """
    titulo_up = titulo.upper()
    for chave, modelo_fipe in MODELOS_CONHECIDOS.items():
        # Busca palavra inteira (evita "POLO" dentro de "MONOPOLIO")
        if re.search(r'\b' + re.escape(chave) + r'\b', titulo_up):
            return modelo_fipe
    return None

def extrair_ano_do_titulo(titulo: str) -> Optional[int]:
    """Extrai o primeiro ano válido do título."""
    m = re.search(r'\b(20\d{2})\b', titulo)
    return int(m.group(1)) if m else None


# ─── FILTROS ELIMINATÓRIOS ────────────────────────────────────────────────────

def aplicar_filtros_eliminatorios(anuncio: dict) -> tuple[bool, str]:
    preco = anuncio.get("preco", 0)
    fotos = anuncio.get("qtd_fotos", 0)

    if not preco or preco <= 0:
        return False, "Sem preço informado"
    if fotos < 5:
        return False, f"Poucas fotos ({fotos})"

    return True, ""


# ─── SCORE MARGEM FIPE (peso 40%) ────────────────────────────────────────────

def score_margem_fipe(preco: float, valor_fipe: float) -> tuple[float, float]:
    """Retorna (score_0_40, margem_pct). Só chamado quando FIPE é real."""
    if not valor_fipe or valor_fipe <= 0:
        return 20.0, 0.0

    margem = (valor_fipe - preco) / valor_fipe * 100

    if margem >= 25:   score = 40
    elif margem >= 20: score = 36
    elif margem >= 15: score = 30
    elif margem >= 10: score = 22
    elif margem >= 5:  score = 14
    elif margem >= 0:  score = 6
    else:              score = max(0, 6 + margem * 0.3)

    return round(score, 1), round(margem, 1)


# ─── SCORE QUALIDADE (peso 35%) ──────────────────────────────────────────────

def score_qualidade(anuncio: dict) -> tuple[float, dict]:
    pontos = 0
    bd = {}

    fotos = anuncio.get("qtd_fotos", 0)
    p_f = 12 if fotos >= 15 else 9 if fotos >= 10 else 6 if fotos >= 7 else 3
    pontos += p_f
    bd["fotos"] = p_f

    km = anuncio.get("km")
    if km is not None:
        p_k = 13 if km <= 30000 else 10 if km <= 60000 else 6 if km <= 100000 else 2 if km <= 150000 else 0
    else:
        p_k = 4
    pontos += p_k
    bd["km"] = p_k

    p_i = 0
    if anuncio.get("ano"):           p_i += 3
    if anuncio.get("local","") not in ("", "Não informado"): p_i += 3
    if len(anuncio.get("titulo","")) > 15: p_i += 4
    pontos += p_i
    bd["informacoes"] = p_i

    return round(min(pontos, 35), 1), bd


# ─── SCORE CONTEXTO (peso 25%) ───────────────────────────────────────────────

def score_contexto(anuncio: dict) -> tuple[float, dict]:
    pontos = 0
    bd = {}

    import datetime
    ano = anuncio.get("ano")
    if ano:
        idade = datetime.date.today().year - ano
        p_a = 15 if idade <= 2 else 12 if idade <= 4 else 8 if idade <= 6 else 4 if idade <= 10 else 1
    else:
        p_a = 5
    pontos += p_a
    bd["idade"] = p_a

    local = anuncio.get("local", "").upper()
    p_l = 10 if any(uf in local for uf in ["SP","PR","SC","RS","MG"]) else 5
    pontos += p_l
    bd["localizacao"] = p_l

    return round(min(pontos, 25), 1), bd


# ─── CLASSIFICAÇÃO E JUSTIFICATIVA ───────────────────────────────────────────

def classificar(score: float) -> str:
    if score >= 70:   return "Oportunidade forte"
    elif score >= 50: return "Vale negociar"
    elif score >= 35: return "Abaixo do ideal"
    else:             return "Evitar"


def gerar_justificativa(
    margem: Optional[float],
    fipe_fonte: str,
    anuncio: dict,
) -> str:
    partes = []

    # Margem — só exibe se FIPE é real
    if margem is not None and fipe_fonte in ("modelo_selecionado", "titulo_anuncio"):
        if margem >= 5:
            partes.append(f"{margem:.1f}% abaixo da FIPE")
        elif margem >= 0:
            partes.append(f"próximo da FIPE ({margem:.1f}%)")
        else:
            partes.append(f"{abs(margem):.1f}% acima da FIPE")
    else:
        partes.append("FIPE não identificada · score por qualidade")

    km = anuncio.get("km")
    if km is not None:
        if km <= 40000:
            partes.append(f"km baixo ({km:,} km)".replace(",", "."))
        elif km > 100000:
            partes.append(f"km alto ({km:,} km)".replace(",", "."))

    if anuncio.get("cambio"):
        partes.append(anuncio["cambio"])
    if anuncio.get("cor"):
        partes.append(anuncio["cor"])
    if anuncio.get("local") and anuncio["local"] != "Não informado":
        partes.append(anuncio["local"])

    return " · ".join(partes)


# ─── PIPELINE POR ANÚNCIO ─────────────────────────────────────────────────────

def calcular_score(
    anuncio_dict: dict,
    valor_fipe_fixo: Optional[float],   # None = busca livre
    fipe_fonte_fixo: str,               # "modelo_selecionado" ou ""
) -> Optional["Anuncio"]:
    """
    Calcula score de um único anúncio.
    - Se valor_fipe_fixo é informado (busca com modelo), usa direto.
    - Se None (busca livre), tenta resolver FIPE pelo título (síncrono via cache).
    Retorna None se eliminado pelos filtros.
    """
    aprovado, _ = aplicar_filtros_eliminatorios(anuncio_dict)
    if not aprovado:
        return None

    preco = anuncio_dict["preco"]

    # Determina FIPE e fonte
    valor_fipe  = valor_fipe_fixo
    fipe_fonte  = fipe_fonte_fixo

    # Em busca livre, tenta identificar modelo pelo título (cache em memória)
    if valor_fipe is None:
        modelo_titulo = extrair_modelo_do_titulo(anuncio_dict.get("titulo", ""))
        if modelo_titulo and modelo_titulo in _FIPE_CACHE:
            valor_fipe = _FIPE_CACHE[modelo_titulo]
            fipe_fonte = "titulo_anuncio"
        else:
            fipe_fonte = "nao_encontrada"

    # Score
    if valor_fipe and valor_fipe > 0:
        s_fipe, margem = score_margem_fipe(preco, valor_fipe)
    else:
        s_fipe, margem = 20.0, None   # neutro, sem margem real

    s_qual, bq = score_qualidade(anuncio_dict)
    s_ctx,  bc = score_contexto(anuncio_dict)
    score_total = round(s_fipe + s_qual + s_ctx, 1)

    return Anuncio(
        titulo      = anuncio_dict.get("titulo", ""),
        preco       = preco,
        preco_str   = anuncio_dict.get("preco_str", f"R$ {preco:,.0f}"),
        km          = anuncio_dict.get("km"),
        ano         = anuncio_dict.get("ano"),
        cambio      = anuncio_dict.get("cambio", ""),
        cor         = anuncio_dict.get("cor", ""),
        local       = anuncio_dict.get("local", ""),
        link        = anuncio_dict.get("link", ""),
        qtd_fotos   = anuncio_dict.get("qtd_fotos", 0),
        plataforma  = anuncio_dict.get("plataforma", ""),
        valor_fipe  = valor_fipe,
        fipe_fonte  = fipe_fonte,
        score       = score_total,
        margem_pct  = margem,
        classificacao = classificar(score_total),
        justificativa = gerar_justificativa(margem, fipe_fonte, anuncio_dict),
        detalhes_score = {
            "margem_fipe": s_fipe,
            "qualidade":   s_qual,
            "contexto":    s_ctx,
            "fipe_fonte":  fipe_fonte,
            "breakdown_qualidade": bq,
            "breakdown_contexto":  bc,
        },
    )


# ─── CACHE FIPE EM MEMÓRIA ────────────────────────────────────────────────────
# Preenchido pelo main.py após consultas assíncronas à API FIPE.
# Chave: nome do modelo (ex: "Polo"), valor: preço FIPE float.

_FIPE_CACHE: dict[str, float] = {}

def popular_cache_fipe(modelo: str, valor: float):
    """Registra um valor FIPE no cache para uso síncrono no scoring."""
    _FIPE_CACHE[modelo] = valor

def limpar_cache_fipe():
    _FIPE_CACHE.clear()


# ─── PIPELINE COMPLETO (lista de anúncios) ───────────────────────────────────

def processar_anuncios(
    anuncios_raw:   list[dict],
    valor_fipe_fixo: Optional[float],
    fipe_fonte_fixo: str,
    margem_minima:  float = 0.0,
) -> list[Anuncio]:
    """
    Processa lista de anúncios e retorna ranking por score.

    margem_minima só é aplicada quando FIPE é real (modelo_selecionado ou titulo_anuncio).
    Em busca livre sem FIPE identificada, todos passam (score por qualidade).
    """
    resultado = []

    for a in anuncios_raw:
        anuncio = calcular_score(a, valor_fipe_fixo, fipe_fonte_fixo)
        if anuncio is None:
            continue

        # Aplica filtro de margem mínima APENAS quando a FIPE é confiável
        if anuncio.fipe_fonte in ("modelo_selecionado", "titulo_anuncio"):
            if anuncio.margem_pct is not None and anuncio.margem_pct < margem_minima:
                continue

        resultado.append(anuncio)

    resultado.sort(key=lambda x: x.score, reverse=True)
    return resultado
