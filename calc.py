"""Cálculos financeiros: impostos, custos, indicadores e pontuação."""
from __future__ import annotations

ESTADOS = ["Novo / Remodelado", "Bom estado", "Usado - estado médio", "Para recuperar", "Ruína"]

# €/m2 de obras por estado (editável no ecrã)
OBRAS_M2 = {
    "Novo / Remodelado": 0.0,
    "Bom estado": 100.0,
    "Usado - estado médio": 350.0,
    "Para recuperar": 750.0,
    "Ruína": 1100.0,
}
# Ajuste ao valor de mercado "atual" conforme o estado
FATOR_ESTADO = {
    "Novo / Remodelado": 1.08,
    "Bom estado": 1.0,
    "Usado - estado médio": 0.92,
    "Para recuperar": 0.78,
    "Ruína": 0.60,
}
TIPOLOGIAS = ["T0", "T1", "T2", "T3", "T4", "T5+"]
MOBILIARIO = {"T0": 4000, "T1": 6000, "T2": 8000, "T3": 10000, "T4": 12000, "T5+": 14000}

# (limite superior, taxa, taxa_única). Escalões "não únicos" usam parcela a abater
# calculada por continuidade. Valores OE 2025, Continente (indicativo; atualizar anualmente).
TABELAS_IMT = {
    "secundaria": [(104261, .01, False), (142618, .02, False), (194458, .05, False),
                   (324058, .07, False), (621501, .08, False), (1128287, .06, True),
                   (float("inf"), .075, True)],
    "hpp": [(104261, .0, False), (142618, .02, False), (194458, .05, False),
            (324058, .07, False), (648022, .08, False), (1128287, .06, True),
            (float("inf"), .075, True)],
}


SEGUE = "(segue o estado geral)"
NIVEIS = [SEGUE, "Bom", "A renovar", "Mau estado"]
# componente: (peso no estado geral, €/m² se "A renovar", €/m² se "Mau estado")
COMPONENTES = {
    "Cozinha": (.15, 60, 110), "Casas de banho": (.15, 50, 90),
    "Pavimentos e pinturas": (.20, 40, 80), "Janelas / caixilharia": (.12, 35, 70),
    "Instalação elétrica": (.12, 30, 60), "Canalização": (.10, 25, 50),
    "Telhado / humidades / estrutura": (.16, 60, 200),
}
ANDARES = ["Cave", "R/C", "1", "2", "3", "4", "5", "6 ou mais", "Moradia (n/a)"]


def obras_m2_detalhado(estado: str, niveis: dict) -> float | None:
    """€/m² de obras somando cada componente; None se todos seguem o estado geral."""
    if all(niveis.get(k, SEGUE) == SEGUE for k in COMPONENTES):
        return None
    base = OBRAS_M2[estado]
    total = 0.0
    for k, (peso, renovar, mau) in COMPONENTES.items():
        n = niveis.get(k, SEGUE)
        total += base * peso if n == SEGUE else renovar if n == "A renovar" else mau if n == "Mau estado" else 0.0
    return total


def fator_localizacao_fisica(andar: str, elevador: bool, varanda: bool, garagem: bool) -> tuple[float, list[str]]:
    """Ajuste ao valor/renda por andar, elevador, varanda e garagem."""
    f, notas = 1.0, []
    n = {"Cave": -1, "R/C": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6 ou mais": 6}.get(andar)
    if n is not None:
        if n < 0:
            f *= .85; notas.append("cave −15%")
        elif n == 0:
            f *= .95; notas.append("R/C −5%")
        elif n >= 3 and elevador:
            a = min(.05, .01 * (n - 2)); f *= 1 + a; notas.append("andar alto c/ elevador +%d%%" % round(a * 100))
        elif n >= 3:
            a = min(.15, .04 * (n - 2)); f *= 1 - a; notas.append("andar alto sem elevador −%d%%" % round(a * 100))
    if varanda:
        f *= 1.03; notas.append("varanda/terraço +3%")
    if garagem:
        f *= 1.05; notas.append("garagem +5%")
    return f, notas


def imt(valor: float, tipo: str = "secundaria") -> float:
    if tipo == "isento":
        return 0.0
    if tipo == "outros":  # terrenos urbanos, comércio, etc.
        return valor * 0.065
    prev_lim, prev_tax = 0.0, 0.0
    for limite, taxa, unica in TABELAS_IMT.get(tipo, TABELAS_IMT["secundaria"]):
        abater = 0.0 if unica else (taxa * prev_lim - prev_tax if prev_lim else 0.0)
        if valor <= limite:
            return max(0.0, valor * taxa - abater)
        prev_lim = limite
        prev_tax = max(0.0, limite * taxa - abater)
    return 0.0


def juros_periodo(capital: float, taxa_anual_pct: float, anos: int, meses: int) -> float:
    """Juros pagos nos primeiros `meses` de um empréstimo de prestações constantes."""
    if capital <= 0 or taxa_anual_pct <= 0 or anos <= 0 or meses <= 0:
        return 0.0
    i = taxa_anual_pct / 100 / 12
    n = anos * 12
    pmt = capital * i / (1 - (1 + i) ** -n)
    saldo, total = capital, 0.0
    for _ in range(min(meses, n)):
        j = saldo * i
        total += j
        saldo -= pmt - j
    return total


def prestacao_mensal(capital: float, taxa_anual_pct: float, anos: int) -> float:
    if capital <= 0 or anos <= 0:
        return 0.0
    i = taxa_anual_pct / 100 / 12
    n = anos * 12
    return capital / n if i == 0 else capital * i / (1 - (1 + i) ** -n)


def custos_automaticos(p: dict) -> list[dict]:
    """Custos de aquisição calculados automaticamente (key, label, valor, formula)."""
    preco = p["preco_compra"]
    area = p["area"]
    estado = p["estado"]
    tipo_imt = p.get("tipo_imt", "secundaria")
    emprestimo = preco * p.get("ltv_pct", 0) / 100
    meses = int(p.get("meses_detencao", 12))
    obras_m2 = p.get("obras_m2", OBRAS_M2[estado])
    itens = [
        ("preco", "Preço de compra", preco, "Preço de aquisição acordado"),
        ("imt", "IMT", imt(preco, tipo_imt), "Tabela de IMT 2025 aplicada ao preço (tipo: %s)" % tipo_imt),
        ("selo", "Imposto do Selo (0,8%)", preco * 0.008, "0,8% × preço de compra"),
        ("escritura", "Escritura + registos", 750.0, "Estimativa: escritura ~500 € + registo predial ~250 €"),
        ("mediacao_compra", "Mediação na compra",
         preco * p.get("mediacao_compra_pct", 0) / 100 * 1.23, "% mediação × preço × 1,23 (IVA)"),
        ("obras", "Obras", area * obras_m2, "Área × %.0f €/m² (estado: %s)" % (obras_m2, estado)),
        ("licencas", "Licenças / projetos",
         1500.0 if estado in ("Para recuperar", "Ruína") else 0.0,
         "Estimativa: 1 500 € se houver obras profundas"),
        ("certificado", "Certificado energético", 200.0, "Estimativa média de mercado"),
        ("mobiliario", "Mobiliário",
         float(MOBILIARIO.get(p.get("tipologia", "T2"), 8000)) if p.get("mobilado") else 0.0,
         "Valor por tipologia, só se arrendar mobilado"),
        ("avaliacao", "Avaliação bancária + comissões", 400.0 if emprestimo > 0 else 0.0,
         "Estimativa, só com empréstimo"),
        ("juros", "Juros do empréstimo (período de detenção)",
         juros_periodo(emprestimo, p.get("taxa_juro_pct", 4.0), int(p.get("prazo_anos", 30)), meses),
         "Juros dos primeiros %d meses (prestações constantes)" % meses),
    ]
    return [dict(key=k, label=l, valor=round(v, 2), formula=f) for k, l, v, f in itens]


def custos_anuais_automaticos(p: dict) -> list[dict]:
    preco = p["preco_compra"]
    area = p["area"]
    itens = [
        ("imi", "IMI anual", preco * 0.65 * 0.0035, "Preço × 65% (VPT estimado) × 0,35%"),
        ("condominio", "Condomínio anual", max(20.0, 0.6 * area) * 12, "≈0,60 €/m²/mês × 12"),
        ("seguro", "Seguro anual", max(80.0, preco * 0.0005), "0,05% do preço (mín. 80 €)"),
    ]
    return [dict(key=k, label=l, valor=round(v, 2), formula=f) for k, l, v, f in itens]


def aplicar_overrides(itens: list[dict], overrides: dict) -> list[dict]:
    out = []
    for it in itens:
        it = dict(it)
        it["auto"] = it["valor"]
        ov = overrides.get(it["key"])
        it["editado"] = ov is not None
        if ov is not None:
            it["valor"] = float(ov)
        out.append(it)
    return out


def classifica_yield_bruta(y: float) -> str:
    if y < 4:
        return "Fraco (< 4%)"
    if y < 5:
        return "Aceitável (4%–5%)"
    if y < 6:
        return "Bom (5%–6%)"
    return "Muito bom (> 6%)"


def calcular(p: dict, custos: list[dict], custos_anuais: list[dict]) -> dict:
    total = sum(c["valor"] for c in custos)
    d = {c["key"]: c["valor"] for c in custos}
    anuais = {c["key"]: c["valor"] for c in custos_anuais}
    emprestimo = d["preco"] * p.get("ltv_pct", 0) / 100
    capital_proprio = p.get("capital_proprio") or (total - emprestimo)
    renda_anual = p.get("renda_mensal", 0.0) * 12

    yb = renda_anual / total * 100 if total else 0.0
    vacancia = renda_anual * p.get("vacancia_pct", 8.3) / 100
    manutencao = renda_anual * p.get("manutencao_pct", 5.0) / 100
    custos_op = anuais["imi"] + anuais["condominio"] + anuais["seguro"] + vacancia + manutencao
    renda_liq = renda_anual - custos_op
    yl = renda_liq / total * 100 if total else 0.0

    venda = p.get("valor_venda", 0.0)
    meses = p.get("meses_detencao", 12)
    com_venda = venda * p.get("mediacao_venda_pct", 5.0) / 100 * 1.23
    detencao = meses / 12 * (anuais["imi"] + anuais["condominio"] + anuais["seguro"])
    lucro_bruto = venda - com_venda - detencao - total
    imposto = max(0.0, lucro_bruto) * p.get("imposto_mais_valias_pct", 14.0) / 100
    lucro_liq = lucro_bruto - imposto
    margem = lucro_bruto / total * 100 if total else 0.0
    roi = lucro_liq / capital_proprio * 100 if capital_proprio else 0.0

    taxa, prazo = p.get("taxa_juro_pct", 4.0), int(p.get("prazo_anos", 30))
    juros_ano = juros_periodo(emprestimo, taxa, prazo, 12)
    roi_arr = (renda_liq - juros_ano) / capital_proprio * 100 if capital_proprio else 0.0

    return dict(
        total=total, emprestimo=emprestimo, capital_proprio=capital_proprio,
        renda_anual=renda_anual, yield_bruta=yb, yield_bruta_class=classifica_yield_bruta(yb),
        vacancia=vacancia, manutencao=manutencao, custos_operacionais=custos_op,
        imi=anuais["imi"], condominio=anuais["condominio"], seguro=anuais["seguro"],
        renda_liquida=renda_liq, yield_liquida=yl,
        venda=venda, comissao_venda=com_venda, custos_detencao=detencao,
        lucro_bruto=lucro_bruto, imposto=imposto, lucro_liquido=lucro_liq,
        margem=margem, bom_revenda=margem > 20, roi=roi, roi_arrendamento=roi_arr,
        prestacao=prestacao_mensal(emprestimo, taxa, prazo), juros_ano1=juros_ano,
    )


def preco_maximo_revenda(p: dict, margem_alvo: float = 20.0) -> float:
    """Maior preço de compra que ainda garante a margem alvo (bisseção, custos automáticos)."""
    lo, hi = 0.0, max(p["valor_venda"], 1.0)
    for _ in range(50):
        mid = (lo + hi) / 2
        q = dict(p, preco_compra=mid, capital_proprio=None)
        r = calcular(q, aplicar_overrides(custos_automaticos(q), {}),
                     aplicar_overrides(custos_anuais_automaticos(q), {}))
        if r["margem"] >= margem_alvo:
            lo = mid
        else:
            hi = mid
    return lo


def pontuacao(p: dict, r: dict, n_comparaveis: int, valor_mercado: float) -> dict:
    """Pontuação 0-100 segundo os pesos do README."""
    desconto = (valor_mercado - p["preco_compra"]) / valor_mercado * 100 if valor_mercado > 0 else 0.0
    f_cond = {"Novo / Remodelado": 100, "Bom estado": 85, "Usado - estado médio": 60,
              "Para recuperar": 35, "Ruína": 15}[p["estado"]]
    clamp = lambda v: max(0.0, min(100.0, v))
    fatores = [
        ("Localização", p.get("score_localizacao", 6) * 10, .25),
        ("Desconto ao valor de mercado", clamp(50 + desconto * 5), .20),
        ("Yield bruta", clamp(r["yield_bruta"] / 7 * 100), .15),
        ("ROI (revenda)", clamp(30 + r["roi"] * 2), .15),
        ("Liquidez do mercado", clamp(n_comparaveis * 4 + 20), .10),
        ("Potencial de valorização", p.get("score_valorizacao", 5) * 10, .10),
        ("Estado do imóvel", f_cond, .05),
    ]
    total = sum(v * w for _, v, w in fatores)
    rec = ("COMPRAR" if total >= 75 else "COMPRAR ABAIXO DO PREÇO-ALVO" if total >= 62
           else "NEGOCIAR" if total >= 48 else "EVITAR")
    return dict(score=total, recomendacao=rec, fatores=fatores, desconto=desconto)


def eur(v: float, dec: int = 0) -> str:
    return f"{v:,.{dec}f}".replace(",", " ").replace(".", ",") + " €"


def pct(v: float, dec: int = 2) -> str:
    return f"{v:.{dec}f}".replace(".", ",") + " %"
