"""
API principal — Agente de Busca de Carros MVP v1.2

Lógica de FIPE:
  Cenário A — modelo selecionado:
    → consulta FIPE real uma vez → valor_fipe_fixo aplicado a todos os anúncios
    → margem calculada e exibida para todos

  Cenário B — busca livre (sem modelo):
    → extrai modelos únicos dos títulos dos anúncios retornados
    → consulta FIPE para cada modelo encontrado (em paralelo, com cache)
    → cada anúncio usa a FIPE do SEU modelo
    → anúncios sem modelo reconhecido: score só por qualidade, margem não exibida
    → barra de referência mostra "múltiplos modelos" ao invés de um valor único
"""

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import os
import asyncio
import traceback

from fipe import encontrar_melhor_fipe
from scraper import buscar_todas_plataformas, gerar_mock_anuncios
from score import (
    processar_anuncios,
    extrair_modelo_do_titulo,
    extrair_ano_do_titulo,
    popular_cache_fipe,
    limpar_cache_fipe,
)

app = FastAPI(title="Agente Busca Carros MVP", version="1.2.0")

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


# ─── SCHEMAS ─────────────────────────────────────────────────────────────────

class BuscarRequest(BaseModel):
    marca:        Optional[str]   = None
    modelo:       Optional[str]   = None
    versao:       Optional[str]   = None
    ano_min:      Optional[int]   = None
    ano_max:      Optional[int]   = None
    preco_min:    Optional[float] = None
    preco_max:    Optional[float] = None
    km_max:       Optional[int]   = None
    cambio:       Optional[str]   = None
    cor:          Optional[str]   = None
    estado:       Optional[str]   = None
    margem_minima: float          = 5.0
    plataformas:  list[str]       = ["webmotors","olx","icarros","mercadolivre"]
    limite:       int             = 10
    usar_mock:    bool            = False


class FipeInfo(BaseModel):
    modelo:        str
    valor:         float
    valor_str:     str
    mes_referencia: str


class AnuncioResponse(BaseModel):
    titulo:        str
    preco:         float
    preco_str:     str
    km:            Optional[int]
    ano:           Optional[int]
    cambio:        Optional[str]
    cor:           Optional[str]
    local:         str
    link:          str
    qtd_fotos:     int
    plataforma:    str
    valor_fipe:    Optional[float]   # None = FIPE não encontrada
    fipe_fonte:    str               # "modelo_selecionado" | "titulo_anuncio" | "nao_encontrada"
    score:         float
    margem_pct:    Optional[float]   # None = não calculável
    classificacao: str
    justificativa: str
    detalhes_score: dict


class BuscarResponse(BaseModel):
    busca:                      str
    modo_fipe:                  str      # "modelo_fixo" | "por_anuncio" | "sem_fipe"
    fipe_referencia:            Optional[FipeInfo]   # preenchido só no modo_fixo
    fipes_encontradas:          list[FipeInfo]       # preenchido no modo por_anuncio
    plataformas_consultadas:    list[str]
    total_anuncios_encontrados: int
    total_aprovados:            int
    resultados:                 list[AnuncioResponse]


# ─── HELPERS ─────────────────────────────────────────────────────────────────

async def _consultar_fipes_em_paralelo(
    modelos: list[str],
    ano_ref: Optional[int] = None,
) -> dict[str, dict]:
    """
    Consulta FIPE para uma lista de modelos em paralelo.
    Retorna dict: modelo → fipe_data
    """
    async def _consultar_um(modelo: str) -> tuple[str, Optional[dict]]:
        try:
            data = await encontrar_melhor_fipe(modelo, ano_ref)
            return modelo, data
        except Exception:
            return modelo, None

    tarefas = [_consultar_um(m) for m in modelos]
    resultados = await asyncio.gather(*tarefas)
    return {m: d for m, d in resultados if d is not None}


# ─── ENDPOINTS ───────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"status": "API rodando", "docs": "/docs"}


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "1.2.0"}


@app.get("/api/fipe")
async def consultar_fipe(modelo: str, ano: Optional[int] = None):
    resultado = await encontrar_melhor_fipe(modelo, ano)
    if not resultado:
        raise HTTPException(404, detail=f"'{modelo}' não encontrado na FIPE")
    return resultado


@app.post("/api/buscar", response_model=BuscarResponse)
async def buscar_oportunidades(req: BuscarRequest):
    try:
        limpar_cache_fipe()

        busca_label = " ".join(filter(None, [req.marca, req.modelo, req.versao])) or "Busca livre"
        ano_ref     = req.ano_min or req.ano_max

        # ── CENÁRIO A: modelo informado → FIPE fixa ───────────────────────────
        if req.modelo:
            fipe_data = await encontrar_melhor_fipe(req.modelo, ano_ref)
            if not fipe_data:
                raise HTTPException(404, detail=f"'{req.modelo}' não encontrado na FIPE.")

            valor_fipe_fixo = fipe_data["valor_fipe"]
            fipe_fonte_fixo = "modelo_selecionado"
            modo_fipe       = "modelo_fixo"
            popular_cache_fipe(req.modelo, valor_fipe_fixo)

            fipe_referencia = FipeInfo(
                modelo        = fipe_data.get("modelo", req.modelo),
                valor         = valor_fipe_fixo,
                valor_str     = fipe_data["valor_fipe_str"],
                mes_referencia= fipe_data.get("mes_referencia", ""),
            )
            fipes_encontradas = []

        # ── CENÁRIO B: busca livre → FIPE por anúncio ─────────────────────────
        else:
            valor_fipe_fixo = None
            fipe_fonte_fixo = ""
            modo_fipe       = "por_anuncio"
            fipe_referencia = None
            fipes_encontradas = []

        # ── SCRAPING ─────────────────────────────────────────────────────────
        if req.usar_mock:
            anuncios_raw = gerar_mock_anuncios(
                busca    = busca_label,
                valor_fipe = valor_fipe_fixo or 80000,
                n        = req.limite * len(req.plataformas),
                plataformas = [
                    {"webmotors":"Webmotors","olx":"OLX Autos",
                     "icarros":"iCarros","mercadolivre":"MercadoLivre"}.get(p, p)
                    for p in req.plataformas
                ],
            )
        else:
            anuncios_raw = await buscar_todas_plataformas(
                marca    = req.marca,
                modelo   = req.modelo,
                versao   = req.versao,
                ano_min  = req.ano_min,
                ano_max  = req.ano_max,
                preco_min= req.preco_min,
                preco_max= req.preco_max,
                km_max   = req.km_max,
                cambio   = req.cambio,
                cor      = req.cor,
                plataformas = req.plataformas,
                limite   = req.limite,
            )

        total_encontrados = len(anuncios_raw)

        # ── CENÁRIO B: consulta FIPE por modelo extraído dos títulos ──────────
        if modo_fipe == "por_anuncio" and anuncios_raw:
            # Coleta modelos únicos dos títulos
            modelos_unicos: dict[str, Optional[int]] = {}
            for a in anuncios_raw:
                m = extrair_modelo_do_titulo(a.get("titulo", ""))
                if m and m not in modelos_unicos:
                    modelos_unicos[m] = extrair_ano_do_titulo(a.get("titulo", "")) or ano_ref

            # Consulta FIPE em paralelo para todos os modelos encontrados
            if modelos_unicos:
                fipes_map = await _consultar_fipes_em_paralelo(
                    list(modelos_unicos.keys()),
                    ano_ref,
                )

                # Popula cache e monta lista de FIPEs encontradas
                for modelo_nome, fipe_data in fipes_map.items():
                    popular_cache_fipe(modelo_nome, fipe_data["valor_fipe"])
                    fipes_encontradas.append(FipeInfo(
                        modelo        = fipe_data.get("modelo", modelo_nome),
                        valor         = fipe_data["valor_fipe"],
                        valor_str     = fipe_data["valor_fipe_str"],
                        mes_referencia= fipe_data.get("mes_referencia", ""),
                    ))

            if not fipes_encontradas:
                modo_fipe = "sem_fipe"

        # ── SCORING ───────────────────────────────────────────────────────────
        anuncios_processados = processar_anuncios(
            anuncios_raw     = anuncios_raw,
            valor_fipe_fixo  = valor_fipe_fixo,
            fipe_fonte_fixo  = fipe_fonte_fixo,
            margem_minima    = req.margem_minima,
        )

        resultados = [
            AnuncioResponse(
                titulo        = a.titulo,
                preco         = a.preco,
                preco_str     = a.preco_str,
                km            = a.km,
                ano           = a.ano,
                cambio        = a.cambio,
                cor           = a.cor,
                local         = a.local,
                link          = a.link,
                qtd_fotos     = a.qtd_fotos,
                plataforma    = a.plataforma,
                valor_fipe    = a.valor_fipe,
                fipe_fonte    = a.fipe_fonte,
                score         = a.score,
                margem_pct    = a.margem_pct,
                classificacao = a.classificacao,
                justificativa = a.justificativa,
                detalhes_score= a.detalhes_score,
            )
            for a in anuncios_processados
        ]

        return BuscarResponse(
            busca                      = busca_label,
            modo_fipe                  = modo_fipe,
            fipe_referencia            = fipe_referencia,
            fipes_encontradas          = fipes_encontradas,
            plataformas_consultadas    = req.plataformas,
            total_anuncios_encontrados = total_encontrados,
            total_aprovados            = len(resultados),
            resultados                 = resultados,
        )

    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, detail=f"Erro interno: {str(e)}")
