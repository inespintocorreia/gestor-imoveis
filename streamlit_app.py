"""Gestor de Imóveis – versão web/telemóvel (avaliação de investimento)."""
import csv
import io

import streamlit as st

import calc
import market
from calc import eur, pct

st.set_page_config(page_title="Gestor de Imóveis", page_icon="🏠", layout="centered")

TIPOS_IMT = {"Habitação secundária / investimento": "secundaria", "Habitação própria permanente": "hpp",
             "Revenda (isenção art.º 7 CIMT)": "isento", "Outros (6,5%)": "outros"}
DEFAULTS = dict(distrito="Porto", concelho="Porto", freguesia="", rua="", tipo_imovel="Apartamento",
                tipologia="T2", area=80.0, andar="2", elevador=True, varanda=False, garagem=False,
                mobilado=False, estado="Usado - estado médio", preco=200000.0,
                tipo_imt="Habitação secundária / investimento",
                mediacao=0.0, ltv=0.0, juro=4.0, prazo=30, meses=12, obras="", link="")
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
for i in range(len(calc.COMPONENTES)):
    st.session_state.setdefault("nivel_%d" % i, calc.SEGUE)
S = st.session_state


def importar():
    url = S.get("link", "").strip()
    if not url:
        return
    if "idealista" in url.lower():
        S["msg"] = ("warning", "O Idealista não permite importar anúncios automaticamente. "
                    "Preencha os campos à mão (concelho, tipologia, área, andar, estado e preço) "
                    "ou use um link do Imovirtual.")
        return
    try:
        d = market.importar_url(url)
    except Exception as e:  # noqa: BLE001
        if "403" in str(e) or "bloqueia" in str(e):
            S["msg"] = ("warning", "Este site não permite importar anúncios automaticamente. "
                        "Preencha os campos à mão ou use um link do Imovirtual.")
        else:
            S["msg"] = ("error", "Não foi possível importar este link: %s. Preencha os campos à mão." % e)
        return
    for k in ("distrito", "concelho", "freguesia", "rua", "tipologia", "tipo_imovel", "andar", "estado",
              "elevador", "varanda", "garagem", "mobilado"):
        if k in d:
            val = d[k]
            if k == "distrito":
                val = next((x for x in market.DISTRITOS if market.slug(x) == market.slug(val)), val)
            S[k] = val
    if d.get("area"):
        S["area"] = float(d["area"])
    if d.get("preco") and d.get("operacao") != "arrendar":
        S["preco"] = float(d["preco"])
    for i in range(len(calc.COMPONENTES)):
        S["nivel_%d" % i] = calc.SEGUE
    S.pop("extras_tmp", None)
    S["msg"] = ("success", "Importado de %s: %s. Confira os campos e altere o que quiser." % (
        d.get("fonte", "link"), d.get("titulo", "")[:80]))
    if d.get("operacao") == "arrendar":
        S["msg"] = ("warning", "É um anúncio de ARRENDAMENTO: indique o preço de compra.")


@st.cache_data(ttl=3600, show_spinner="A pesquisar anúncios semelhantes…")
def pesquisar(distrito, concelho, freguesia, rua, tipo, tipologia, area):
    out = {}
    for op in ("comprar", "arrendar"):
        try:
            out[op] = market.pesquisar(distrito, concelho, freguesia, op, tipo, tipologia, area,
                                       log=lambda *_: None, rua=rua)
        except Exception:  # noqa: BLE001
            out[op] = []
    return out


st.title("🏠 Gestor de Imóveis")
st.caption("Avalie um investimento. Altere qualquer campo e tudo é recalculado.")
banner = st.container()

t_dados, t_mercado, t_custos, t_result, t_export = st.tabs(
    [":material/edit_note: Dados", ":material/query_stats: Mercado", ":material/payments: Custos",
     ":material/insights: Resultados", ":material/ios_share: Exportar"])

# ---------------------------------------------------------------- DADOS
with t_dados:
    st.info("**Como usar:** 1) preencha os dados aqui (ou importe um link do Imovirtual) · "
            "2) veja o mercado e ajuste valores · 3) consulte custos e resultados · 4) exporte. "
            "Sem crédito, deixe *Financiamento* = 0.", icon=":material/help:")
    with st.container(border=True):
        st.text_input("Link de um anúncio (só Imovirtual)", key="link", placeholder="https://www.imovirtual.com/…")
        st.button("Importar anúncio", on_click=importar, icon=":material/download:", width="stretch")
        if "msg" in S:
            kind, text = S.pop("msg")
            getattr(st, kind)(text)

    st.subheader("Imóvel")
    st.selectbox("Distrito", market.DISTRITOS, key="distrito")
    st.text_input("Concelho", key="concelho")
    c1, c2 = st.columns(2)
    c1.selectbox("Tipo", ["Apartamento", "Moradia"], key="tipo_imovel")
    c2.selectbox("Tipologia", calc.TIPOLOGIAS, key="tipologia")
    c1.number_input("Área útil (m²)", min_value=10.0, step=1.0, key="area")
    c2.number_input("Preço de compra (€)", min_value=0.0, step=5000.0, key="preco")
    st.selectbox("Estado geral", calc.ESTADOS, key="estado")

    with st.expander("Mais detalhes do imóvel (rua, andar, extras)"):
        st.text_input("Freguesia / zona", key="freguesia")
        st.text_input("Rua", key="rua")
        st.selectbox("Andar", calc.ANDARES, key="andar")
        st.pills("Extras", ["Elevador", "Varanda/terraço", "Garagem", "Arrendar mobilado"],
                 selection_mode="multi", key="extras_tmp",
                 default=[n for n, k in (("Elevador", "elevador"), ("Varanda/terraço", "varanda"),
                                         ("Garagem", "garagem"), ("Arrendar mobilado", "mobilado")) if S[k]])
    with st.expander("Estado detalhado por componente"):
        for i, k in enumerate(calc.COMPONENTES):
            st.selectbox(k, calc.NIVEIS, key="nivel_%d" % i)
    with st.expander("Compra e financiamento"):
        st.selectbox("Tipo de aquisição (IMT)", list(TIPOS_IMT), key="tipo_imt")
        st.number_input("Mediação na compra (%)", min_value=0.0, max_value=10.0, key="mediacao")
        st.number_input("Financiamento (% do preço) – 0 se não houver crédito", min_value=0.0,
                        max_value=100.0, key="ltv")
        st.number_input("Taxa de juro anual (%)", min_value=0.0, key="juro")
        st.number_input("Prazo (anos)", min_value=1, max_value=50, key="prazo")
        st.number_input("Meses até vender/arrendar", min_value=1, max_value=60, key="meses")
        st.text_input("Obras €/m² (vazio = automático)", key="obras")

extras = S.get("extras_tmp", [])
S["elevador"], S["varanda"] = "Elevador" in extras, "Varanda/terraço" in extras
S["garagem"], S["mobilado"] = "Garagem" in extras, "Arrendar mobilado" in extras

if S["preco"] <= 0 or not S["concelho"].strip():
    with banner:
        st.info("Indique o concelho e o preço de compra no separador Dados.")
    st.stop()

dados = pesquisar(S["distrito"], S["concelho"], S["freguesia"], S["rua"].strip(),
                  "apartamento" if S["tipo_imovel"] == "Apartamento" else "moradia", S["tipologia"], S["area"])


def sub(lst):
    rs = [c for c in lst if c.get("mesma_rua") and c.get("incluir", True)]
    return (rs, True) if len(rs) >= 3 else (lst, False)


lv, so_rua = sub(dados["comprar"])
lr, _ = sub(dados["arrendar"])
sv, sr = market.estatisticas(lv, "comprar"), market.estatisticas(lr, "arrendar")
ref_v, ref_r, _ = market.referencia(S["concelho"])
loc, val, why = market.sugerir_scores(S["concelho"], S["freguesia"], S["rua"])

# ---------------------------------------------------------------- MERCADO
with t_mercado:
    st.subheader("Valores de mercado")
    c1, c2 = st.columns(2)
    neg = c1.number_input("Desconto de negociação (%)", 0.0, 30.0, 5.0)
    m2v = c1.number_input("€/m² venda", 0.0, value=float(round((sv["mediana"] * (1 - neg / 100)) if sv else ref_v)),
                          step=50.0, key="m2v_%s" % (sv["mediana"] if sv else ref_v))
    m2r = c2.number_input("€/m²/mês renda", 0.0, value=float(round(sr["mediana"], 1) if sr else float(ref_r)),
                          step=0.5, key="m2r_%s" % (sr["mediana"] if sr else ref_r))
    if sv:
        st.caption("Venda: mediana %s/m² (%d anúncios%s). Arrendamento: %s." % (
            eur(sv["mediana"]), sv["n"], ", só da mesma rua" if so_rua else "",
            "%d anúncios" % sr["n"] if sr else "sem comparáveis"))
    else:
        st.warning("Sem anúncios online: a usar valores de referência indicativos. Ajuste os €/m².")

    with st.expander("Notas de localização e valorização (1-10)"):
        st.caption("Sugestão: %s." % why)
        s_loc = st.slider("Localização (9-10 prime, 5-6 normal, 1-2 isolada)", 1, 10, loc,
                          key="sl_%d_%d" % (loc, val))
        s_val = st.slider("Valorização (8-10 forte, 5-6 estável, 1-4 estagnada)", 1, 10, val,
                          key="sv_%d_%d" % (loc, val))

    niveis = {k: S["nivel_%d" % i] for i, k in enumerate(calc.COMPONENTES)}
    fis, notas = calc.fator_localizacao_fisica(S["andar"], S["elevador"], S["varanda"], S["garagem"])
    valor_mercado = m2v * S["area"] * calc.FATOR_ESTADO[S["estado"]] * fis
    venda_obras = m2v * S["area"] * fis
    renda_est = m2r * S["area"] * fis

    with st.expander("Ajustar renda, venda e custos operacionais", expanded=True):
        renda = st.number_input("Renda mensal (€)", 0.0, value=float(round(renda_est)), step=25.0,
                                key="renda_%d" % round(renda_est))
        venda = st.number_input("Valor de venda esperado (€)", 0.0, value=float(round(venda_obras, -2)),
                                step=5000.0, key="venda_%d" % round(venda_obras, -2))
        vac = st.number_input("Vacância (%)", 0.0, 100.0, 8.3)
        man = st.number_input("Manutenção (% da renda)", 0.0, 100.0, 5.0)
        med_v = st.number_input("Mediação na venda (%)", 0.0, 15.0, 5.0)
        mv = st.number_input("Imposto sobre mais-valias (%)", 0.0, 50.0, 14.0)
    if notas:
        st.caption("Ajustes ao valor: " + ", ".join(notas))

    with st.expander("Anúncios comparáveis (venda)"):
        if lv:
            st.dataframe([{"Local": c["local"], "Área": c["area"], "Preço": c["preco"],
                           "€/m²": round(c["preco"] / c["area"]), "Link": c.get("url", "")} for c in lv],
                         column_config={"Link": st.column_config.LinkColumn("Link")}, hide_index=True,
                         alt="Anúncios de venda comparáveis")
        else:
            st.write("Sem anúncios.")

# ---------------------------------------------------------------- CÁLCULO
p = dict(preco_compra=S["preco"], area=S["area"], estado=S["estado"], tipologia=S["tipologia"],
         mobilado=S["mobilado"], tipo_imt=TIPOS_IMT[S["tipo_imt"]], mediacao_compra_pct=S["mediacao"],
         ltv_pct=S["ltv"], taxa_juro_pct=S["juro"], prazo_anos=int(S["prazo"]), meses_detencao=int(S["meses"]),
         score_localizacao=s_loc, score_valorizacao=s_val, titular="Individual",
         renda_mensal=renda, valor_venda=venda, vacancia_pct=vac, manutencao_pct=man,
         mediacao_venda_pct=med_v, imposto_mais_valias_pct=mv, capital_proprio=None)
if S["obras"].strip():
    try:
        p["obras_m2"] = float(S["obras"].replace(",", "."))
    except ValueError:
        pass
else:
    det = calc.obras_m2_detalhado(S["estado"], niveis)
    if det is not None:
        p["obras_m2"] = det

custos = calc.aplicar_overrides(calc.custos_automaticos(p), {})
anuais = calc.aplicar_overrides(calc.custos_anuais_automaticos(p), {})
r = calc.calcular(p, custos, anuais)
sc = calc.pontuacao(p, r, (sv or {}).get("n", 0), valor_mercado)
preco_max = calc.preco_maximo_revenda(p) if venda > 0 else 0

# ---------------------------------------------------------------- BANNER
cor = {"COMPRAR": "success", "COMPRAR ABAIXO DO PREÇO-ALVO": "info", "NEGOCIAR": "warning", "EVITAR": "error"}
with banner:
    getattr(st, cor.get(sc["recomendacao"], "info"))(
        "### %s\nPontuação %.0f/100 · Yield bruta %s · Margem revenda %s · ROI %s" % (
            sc["recomendacao"], sc["score"], pct(r["yield_bruta"]), pct(r["margem"]), pct(r["roi"])))

# ---------------------------------------------------------------- CUSTOS
with t_custos:
    st.subheader("Custos de aquisição")
    st.metric("Investimento total", eur(r["total"]))
    st.dataframe([{"Item": c["label"], "Valor": eur(c["valor"], 2)} for c in custos] +
                 [{"Item": "TOTAL", "Valor": eur(r["total"], 2)}], hide_index=True, alt="Custos de aquisição")
    graf = [c for c in custos if c["valor"] > 0 and abs(c["valor"] - S["preco"]) > 0.01]
    if graf:
        st.caption("Custos além do preço de compra (€)")
        st.bar_chart({c["label"]: c["valor"] for c in graf}, horizontal=True)
    st.subheader("Custos anuais")
    st.dataframe([{"Item": c["label"], "Valor": eur(c["valor"])} for c in anuais], hide_index=True,
                 alt="Custos anuais")

# ---------------------------------------------------------------- RESULTADOS
with t_result:
    a, b = st.columns(2)
    a.metric("Valor de mercado (estado atual)", eur(valor_mercado))
    b.metric("Investimento total", eur(r["total"]))
    a.metric("Renda estimada", eur(renda) + "/mês")
    b.metric("Preço máx. p/ margem 20%", eur(preco_max))

    st.caption("Comparação de valores (€)")
    st.bar_chart({"Preço de compra": S["preco"], "Investimento total": r["total"],
                  "Valor de mercado": valor_mercado, "Venda esperada": venda})

    st.subheader("Indicadores")
    with st.container(border=True):
        st.metric("Yield bruta", pct(r["yield_bruta"]), r["yield_bruta_class"], delta_color="off")
        with st.expander("O que significa?", icon=":material/info:"):
            st.write("**Fórmula:** renda anual ÷ preço total investido = %s ÷ %s." % (
                eur(r["renda_anual"]), eur(r["total"])))
            st.write("Quanto rende por ano a renda face ao dinheiro total gasto. "
                     "<4% fraco · 4-5% aceitável · 5-6% bom · >6% muito bom.")
    with st.container(border=True):
        st.metric("Yield líquida", pct(r["yield_liquida"]))
        with st.expander("O que significa?", icon=":material/info:"):
            st.write("**Fórmula:** (renda anual − IMI − condomínio − seguro − vacância − manutenção) ÷ "
                     "preço total = %s ÷ %s." % (eur(r["renda_liquida"]), eur(r["total"])))
            st.write("O que sobra, de facto, depois das despesas do ano.")
    with st.container(border=True):
        st.metric("Margem para revenda", pct(r["margem"]), "Bom (>20%)" if r["bom_revenda"] else "Abaixo de 20%",
                  delta_color="normal" if r["bom_revenda"] else "inverse")
        with st.expander("O que significa?", icon=":material/info:"):
            st.write("**Fórmula:** (venda − comissão − custos de detenção − investimento total) ÷ "
                     "investimento total = %s ÷ %s." % (eur(r["lucro_bruto"]), eur(r["total"])))
            st.write("Quanto ganha ao comprar, preparar e revender. Acima de 20% é um bom investimento.")
    with st.container(border=True):
        st.metric("ROI", pct(r["roi"]))
        with st.expander("O que significa?", icon=":material/info:"):
            st.write("**Fórmula:** lucro líquido ÷ capital próprio investido = %s ÷ %s." % (
                eur(r["lucro_liquido"]), eur(r["capital_proprio"])))
            st.write("Quanto rende o dinheiro seu, depois de mais-valias.")

# ---------------------------------------------------------------- EXPORTAR
with t_export:
    st.subheader("Exportar análise")
    st.write("Descarregue um ficheiro CSV (abre no Excel) para guardar ou partilhar.")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Indicador", "Valor"])
    for k, v in (("Recomendação", sc["recomendacao"]), ("Pontuação", round(sc["score"])),
                 ("Investimento total", round(r["total"], 2)), ("Yield bruta %", round(r["yield_bruta"], 2)),
                 ("Yield líquida %", round(r["yield_liquida"], 2)), ("Margem revenda %", round(r["margem"], 2)),
                 ("ROI %", round(r["roi"], 2))):
        w.writerow([k, v])
    w.writerow([])
    for c in custos:
        w.writerow([c["label"], c["valor"]])
    st.download_button("Exportar análise (CSV)", buf.getvalue().encode("utf-8-sig"), "analise_imovel.csv",
                       "text/csv", icon=":material/download:", width="stretch")
    st.caption("Os preços dos anúncios são preços pedidos; impostos e custos são estimativas.")
