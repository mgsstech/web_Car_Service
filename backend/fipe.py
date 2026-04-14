"""
Módulo FIPE — consulta valor de referência via API pública
API: https://deividfortuna.github.io/fipe/
"""

import httpx
import asyncio
from typing import Optional


FIPE_BASE = "https://parallelum.com.br/fipe/api/v1/carros"


async def buscar_marcas() -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{FIPE_BASE}/marcas")
        r.raise_for_status()
        return r.json()


async def buscar_modelos(codigo_marca: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{FIPE_BASE}/marcas/{codigo_marca}/modelos")
        r.raise_for_status()
        data = r.json()
        return data.get("modelos", [])


async def buscar_anos(codigo_marca: str, codigo_modelo: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{FIPE_BASE}/marcas/{codigo_marca}/modelos/{codigo_modelo}/anos"
        )
        r.raise_for_status()
        return r.json()


async def buscar_valor_fipe(
    codigo_marca: str, codigo_modelo: str, codigo_ano: str
) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{FIPE_BASE}/marcas/{codigo_marca}/modelos/{codigo_modelo}/anos/{codigo_ano}"
        )
        r.raise_for_status()
        data = r.json()
        # Converte "R$ 52.000,00" -> 52000.0
        valor_str = data.get("Valor", "R$ 0")
        valor_num = float(
            valor_str.replace("R$", "").replace(".", "").replace(",", ".").strip()
        )
        return {
            "codigo_fipe": data.get("CodigoFipe"),
            "marca": data.get("Marca"),
            "modelo": data.get("Modelo"),
            "ano_modelo": data.get("AnoModelo"),
            "combustivel": data.get("Combustivel"),
            "valor_fipe": valor_num,
            "valor_fipe_str": valor_str.strip(),
            "mes_referencia": data.get("MesReferencia"),
        }


async def encontrar_melhor_fipe(modelo_texto: str, ano: Optional[int] = None) -> Optional[dict]:
    """
    Busca automática: dado um texto como 'HB20 2021', encontra o melhor
    match na tabela FIPE e retorna o valor.
    Retorna None se não encontrar.
    """
    modelo_upper = modelo_texto.upper()

    marcas = await buscar_marcas()

    # Palavras-chave de marca conhecidas para otimizar busca
    MARCAS_CONHECIDAS = {
        "HYUNDAI": ["HB20", "CRETA", "TUCSON", "IX35", "ELANTRA"],
        "VOLKSWAGEN": ["GOL", "POLO", "VIRTUS", "T-CROSS", "TIGUAN", "SAVEIRO", "FOX", "VOYAGE"],
        "CHEVROLET": ["ONIX", "TRACKER", "CRUZE", "S10", "COBALT", "SPIN"],
        "FIAT": ["ARGO", "MOBI", "CRONOS", "TORO", "STRADA", "UNO", "PALIO"],
        "FORD": ["KA", "FIESTA", "ECOSPORT", "RANGER", "FOCUS"],
        "RENAULT": ["KWID", "SANDERO", "LOGAN", "DUSTER", "CAPTUR"],
        "TOYOTA": ["COROLLA", "HILUX", "YARIS", "RAV4", "SW4"],
        "HONDA": ["CIVIC", "HRV", "FIT", "CITY", "WR-V"],
        "NISSAN": ["KICKS", "MARCH", "VERSA", "FRONTIER"],
        "JEEP": ["RENEGADE", "COMPASS", "WRANGLER"],
    }

    # Identifica marca provável pelo modelo
    marca_alvo = None
    for marca_nome, modelos_lista in MARCAS_CONHECIDAS.items():
        for m in modelos_lista:
            if m in modelo_upper:
                marca_alvo = marca_nome
                break
        if marca_alvo:
            break

    # Filtra marcas candidatas
    marcas_candidatas = []
    for marca in marcas:
        nome = marca.get("nome", "").upper()
        if marca_alvo and marca_alvo in nome:
            marcas_candidatas = [marca]
            break
        elif not marca_alvo:
            marcas_candidatas.append(marca)

    if not marcas_candidatas:
        marcas_candidatas = marcas

    for marca in marcas_candidatas[:5]:  # limita a 5 para não sobrecarregar
        try:
            modelos = await buscar_modelos(str(marca["codigo"]))
            for modelo in modelos:
                nome_modelo = modelo.get("nome", "").upper()
                # Verifica se o modelo pesquisado está contido no nome
                palavras = [p for p in modelo_upper.split() if not p.isdigit() and len(p) > 2]
                if all(p in nome_modelo for p in palavras):
                    # Encontrou o modelo — busca anos
                    anos = await buscar_anos(str(marca["codigo"]), str(modelo["codigo"]))
                    if not anos:
                        continue

                    # Filtra por ano se fornecido
                    anos_filtrados = anos
                    if ano:
                        anos_filtrados = [a for a in anos if str(ano) in a.get("nome", "")]
                    if not anos_filtrados:
                        anos_filtrados = anos[:1]  # pega o mais recente

                    codigo_ano = anos_filtrados[0]["codigo"]
                    valor = await buscar_valor_fipe(
                        str(marca["codigo"]), str(modelo["codigo"]), codigo_ano
                    )
                    return valor
        except Exception:
            continue

    return None


if __name__ == "__main__":
    async def test():
        resultado = await encontrar_melhor_fipe("HB20", 2021)
        print(resultado)

    asyncio.run(test())
