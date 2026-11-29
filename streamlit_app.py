"""Gestor de Imóveis – versão web/telemóvel (avaliação de investimento)."""
import csv
import ocr
import io

import pandas as pd
import streamlit as st

import calc
import market
from calc import eur, pct

st.set_page_config(page_title="Gestor de Imóveis", page_icon="🏠", layout="centered")

TIPOS_IMT = {"Habitação secundária / investimento": "secundaria", "Habitação própria permanente": "hpp",
             "Revenda (isenção art.º 7 CIMT)": "isento", "Outros (6,5%)": "outros"}
DEFAULTS = dict(distrito="Porto", concelho="", freguesia="", rua="", tipo_imovel="Apartamento",
                tipologia="T2", area=80.0, andar="2", elevador=False, varanda=False, garagem=False,
                mobilado=False, estado="Usado - estado médio", preco=0.0,
                tipo_imt="Habitação secundária / investimento",
                mediacao=0.0, ltv=0.0, juro=4.0, prazo=30, meses=12, obras="", link="",
                calc=False, ov={}, cond_mes=0.0, seguro_real=0.0)
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
for i in range(len(calc.COMPONENTES)):
    st.session_state.setdefault("nivel_%d" % i, calc.SEGUE)
S = st.session_state

BTN = "Guardar e recalcular"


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
    S["ov"] = {}
    S["msg"] = ("success", "Importado de %s: %s. Confira os campos e carregue em «%s»." % (
        d.get("fonte", "link"), d.get("titulo", "")[:80], BTN))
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
st.caption("Avalie um investimento. Em cada separador, carregue em «%s» para atualizar os cálculos." % BTN)
banner = st.container()

t_dados, t_mercado, t_custos, t_result, t_export = st.tabs(
    [":material/edit_note: Dados", ":material/query_stats: Mercado", ":material/payments: Custos",
     ":material/insights: Resultados", ":material/ios_share: Exportar"])

# ---------------------------------------------------------------- DADOS
with t_dados:
    st.info("**Como usar:** 1) preencha os dados e carregue em «%s» · 2) no separador Mercado, confirme e ajuste "
            "renda e venda · 3) em Custos, altere valores se quiser · 4) veja os Resultados e exporte. "
            "Sem crédito, deixe *Financiamento* = 0." % BTN, icon=":material/help:")
    with st.container(border=True):
        st.text_input("Link de um anúncio (só Imovirtual)", key="link", placeholder="https://www.imovirtual.com/…")
        st.button("Importar anúncio", on_click=importar, icon=":material/download:", width="stretch")
        if "msg" in S:
            kind, text = S.pop("msg")
            getattr(st, kind)(text)

    with st.form("f_dados"):
        st.subheader("Imóvel")
        st.selectbox("Distrito", market.DISTRITOS, key="distrito")
        st.text_input("Concelho", key="concelho")
        c1, c2 = st.columns(2)
        c1.selectbox("Tipo", ["Apartamento", "Moradia"], key="tipo_imovel")
        c2.selectbox("Tipologia", calc.TIPOLOGIAS, key="tipologia")
        c1.number_input("Área útil (m²)", min_value=10.0, step=1.0, key="area")
        c1.caption("Use a área ÚTIL (não a bruta).")
        c2.number_input("Preço de compra (€)", min_value=0.0, step=5000.0, key="preco")
        st.selectbox("Estado geral", calc.ESTADOS, key="estado",
                     help="O estado define as obras estimadas (€/m²) e o valor de mercado atual.")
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
            st.text_input("Obras €/m² (vazio = automático)", key="obras",
                          help="Estimativa de obras por m². Com estado «Bom» ou «Novo» é 0 €. "
                               "Se souber o valor real, escreva-o aqui.")
            st.number_input("Condomínio mensal real (€) – 0 = estimar", min_value=0.0, step=5.0, key="cond_mes",
                            help="Se o anúncio indica as despesas de condomínio, escreva aqui o valor mensal. "
                                 "Será usado o valor real em vez da estimativa (0,60 €/m²/mês).")
            st.number_input("Seguro anual real (€) – 0 = estimar", min_value=0.0, step=10.0, key="seguro_real",
                            help="Se souber o valor do seguro, escreva-o aqui. Caso contrário usa-se 0,05% do preço "
                                 "(mínimo 80 €).")
        if st.form_submit_button(BTN, type="primary", icon=":material/refresh:", width="stretch"):
            S["calc"] = True

extras = S.get("extras_tmp", [])
S["elevador"], S["varanda"] = "Elevador" in extras, "Varanda/terraço" in extras
S["garagem"], S["mobilado"] = "Garagem" in extras, "Arrendar mobilado" in extras

if not S["calc"] or S["preco"] <= 0 or not S["concelho"].strip():
    msg = "Preencha o concelho e o preço de compra no separador Dados e carregue em «%s»." % BTN
    for t in (t_mercado, t_custos, t_result, t_export):
        with t:
            st.info(msg)
    with banner:
        st.info("Ainda sem análise. " + msg)
    st.stop()

dados = pesquisar(S["distrito"], S["concelho"], S["freguesia"], S["rua"].strip(),
                  "apartamento" if S["tipo_imovel"] == "Apartamento" else "moradia", S["tipologia"], S["area"])

# ------------------------------------------------ COMPARÁVEIS MANUAIS
COLS_MAN = ["Tipo", "Local", "Área (m²)", "Preço (€)", "Link"]
S.setdefault("manuais", pd.DataFrame(columns=COLS_MAN))
S.setdefault("so_manuais", False)
with t_mercado:
    with st.expander("Adicionar comparáveis à mão (Idealista, RE/MAX, ERA…)"):
        st.caption("Copie de qualquer site anúncios parecidos com o seu. **Venda:** preço total. "
                   "**Arrendamento:** renda mensal. Entram na mediana juntamente com os anúncios automáticos.")
        S["manuais"] = st.data_editor(
            S["manuais"], num_rows="dynamic", hide_index=True, key="ed_manuais", width="stretch",
            column_config={
                "Tipo": st.column_config.SelectboxColumn("Tipo", options=["Venda", "Arrendamento"], required=True),
                "Local": st.column_config.TextColumn("Local"),
                "Área (m²)": st.column_config.NumberColumn("Área (m²)", min_value=1.0, step=1.0, required=True),
                "Preço (€)": st.column_config.NumberColumn("Preço (€)", min_value=1.0, step=100.0, required=True),
                "Link": st.column_config.LinkColumn("Link"),
            })
        imgs = st.file_uploader("Ou carregue prints dos anúncios (a app lê preço e área)",
                                type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True)
        ids = tuple(f.file_id for f in imgs)
        if imgs and S.get("img_ids") != ids:
            S["img_ids"] = ids
            novos, falhas = [], 0
            for f in imgs:
                try:
                    achados = ocr.extrair(ocr.texto_da_imagem(f.getvalue()))
                except Exception as e:  # noqa: BLE001
                    st.error("Não consegui ler «%s»: %s" % (f.name, e))
                    continue
                if not achados:
                    falhas += 1
                for a in achados:
                    novos.append({"Tipo": a["tipo"], "Local": ("%s %s" % (a["tipologia"], S["concelho"])).strip(),
                                  "Área (m²)": a["area"], "Preço (€)": a["preco"], "Link": ""})
            if falhas:
                st.warning("Em %d print(s) não encontrei preço e área. Preencha à mão na tabela." % falhas)
            if novos:
                S["manuais"] = pd.concat([S["manuais"], pd.DataFrame(novos)], ignore_index=True)
                st.session_state.pop("ed_manuais", None)
                S["msg_ocr"] = "Li %d anúncio(s) dos prints. Confirme os valores na tabela." % len(novos)
                st.rerun()
        if S.get("msg_ocr"):
            st.success(S.pop("msg_ocr"))
        S["so_manuais"] = st.checkbox(
            "Usar só os meus comparáveis (se tiver pelo menos 3 de venda)", value=S["so_manuais"],
            help="Útil para imóveis premium, em que os anúncios automáticos não são comparáveis.")


def manuais(tipo):
    out = []
    for _, r in S["manuais"].iterrows():
        try:
            if r["Tipo"] == tipo and float(r["Área (m²)"]) > 0 and float(r["Preço (€)"]) > 0:
                out.append(dict(titulo="Manual", preco=float(r["Preço (€)"]), area=float(r["Área (m²)"]),
                                quartos="", local="✎ " + str(r["Local"] or "manual"), mesma_rua=False,
                                url=r["Link"] if isinstance(r["Link"], str) else "", fonte="Manual",
                                incluir=True, nivel="comparáveis manuais"))
        except (TypeError, ValueError):
            continue
    return out


mv_, ma_ = manuais("Venda"), manuais("Arrendamento")
usar_so = S["so_manuais"] and len(mv_) >= 3


def sub(lst):
    rs = [c for c in lst if c.get("mesma_rua") and c.get("incluir", True)]
    return (rs, True) if len(rs) >= 3 else (lst, False)


lv, so_rua = sub(mv_ if usar_so else dados["comprar"] + mv_)
lr, _ = sub(ma_ if usar_so and len(ma_) >= 3 else dados["arrendar"] + ma_)
sv, sr = market.estatisticas(lv, "comprar"), market.estatisticas(lr, "arrendar")
ref_v, ref_r, _ = market.referencia(S["concelho"])
loc, val, why = market.sugerir_scores(S["concelho"], S["freguesia"], S["rua"])
fis, notas = calc.fator_localizacao_fisica(S["andar"], S["elevador"], S["varanda"], S["garagem"])

# ---------------------------------------------------------------- MERCADO
with t_mercado:
    with st.form("f_mercado"):
        st.subheader("Valores de mercado")
        c1, c2 = st.columns(2)
        neg = c1.number_input("Desconto de negociação (%)", 0.0, 30.0, 5.0,
                              help="Os anúncios mostram preços pedidos; costuma-se conseguir um desconto.")
        ine = c2.number_input("Preço de venda real – INE (€/m²)", 0.0, value=0.0, step=50.0,
                              help="Opcional. O INE publica o valor mediano das vendas efetivamente realizadas "
                                   "(€/m²) por concelho. Use-o como referência de preço REAL, ao contrário dos "
                                   "anúncios, que são preços pedidos. 0 = não usar.")
        st.caption("Onde obter: [INE – valor mediano das vendas (€/m²)]"
                   "(https://www.ine.pt/xportal/xmain?xpid=INE&xpgid=ine_indicadores&indOcorrCod=0011362&contexto=bd). "
                   "Escolha o seu concelho e o último trimestre.")
        usar_ine = ine > 0 and st.checkbox("Usar o valor do INE como €/m² de venda", value=False,
                                           help="Substitui a mediana dos anúncios (sem desconto de negociação).")
        base_v = ine if usar_ine else ((sv["mediana"] * (1 - neg / 100)) if sv else ref_v)
        m2v = c1.number_input("€/m² venda", 0.0, value=float(round(base_v)), step=50.0,
                              key="m2v_%s_%s" % (round(base_v), usar_ine),
                              help="Mediana dos anúncios de venda semelhantes, menos o desconto de negociação "
                                   "(ou o valor do INE, se escolhido).")
        m2r = c2.number_input("€/m²/mês renda", 0.0, value=float(round(sr["mediana"], 1) if sr else float(ref_r)),
                              step=0.5, key="m2r_%s" % (sr["mediana"] if sr else ref_r),
                              help="Mediana dos anúncios de arrendamento semelhantes.")
        if sv:
            fontes = ", ".join(sorted({c["fonte"] for c in lv}))
            crit = lv[0].get("nivel", "")
            st.caption("Venda: mediana %s/m² (%d anúncios%s). Arrendamento: %s." % (
                eur(sv["mediana"]), sv["n"], ", só da mesma rua" if so_rua else "",
                "%d anúncios" % sr["n"] if sr else "sem comparáveis"))
            st.caption("Fontes: %s. Critério: %s." % (fontes, crit or "—"))
            if ine > 0:
                dif = sv["mediana"] / ine - 1
                st.caption("Os preços pedidos estão %.0f%% %s do preço real do INE (%s/m²)." % (
                    abs(dif) * 100, "acima" if dif >= 0 else "abaixo", eur(ine)))
            if sv["n"] < 6 or "poucos" in crit:
                st.warning("Poucos comparáveis: o valor é pouco fiável. Confirme o €/m² à mão.")
            elif not usar_so and (not S["freguesia"] or S["freguesia"].lower() not in crit.lower()):
                st.info("Não havia comparáveis suficientes na freguesia; a pesquisa foi alargada ao concelho.")
        else:
            st.warning("Sem anúncios online: a usar valores de referência indicativos. Ajuste os €/m².")
        with st.expander("Notas de localização e valorização (1-10)"):
            st.caption("Sugestão: %s." % why)
            s_loc = st.slider("Localização (9-10 prime, 5-6 normal, 1-2 isolada)", 1, 10, loc,
                              key="sl_%d_%d" % (loc, val))
            s_val = st.slider("Valorização (8-10 forte, 5-6 estável, 1-4 estagnada)", 1, 10, val,
                              key="sv_%d_%d" % (loc, val))

        valor_mercado = m2v * S["area"] * calc.FATOR_ESTADO[S["estado"]] * fis
        venda_obras = m2v * S["area"] * fis
        renda_est = m2r * S["area"] * fis

        st.subheader("Renda, venda e custos operacionais")
        renda = st.number_input("Renda mensal (€)", 0.0, value=float(round(renda_est)), step=25.0,
                                key="renda_%d" % round(renda_est),
                                help="Calculada: €/m² de renda × área × ajuste (andar, elevador, varanda, garagem). "
                                     "Pode alterar.")
        venda = st.number_input("Valor de venda esperado (€)", 0.0, value=float(round(venda_obras, -2)),
                                step=5000.0, key="venda_%d" % round(venda_obras, -2),
                                help="Calculado: €/m² de venda × área × ajuste, supondo o imóvel já com obras "
                                     "feitas. Pode alterar.")
        vac = st.number_input("Vacância (%)", 0.0, 100.0, 8.3,
                              help="Percentagem do ano em que o imóvel fica sem inquilino. 8,3% = 1 mês por ano "
                                   "sem renda. Reduz a renda anual.")
        man = st.number_input("Manutenção (% da renda)", 0.0, 100.0, 5.0,
                              help="Reserva para pequenas reparações e desgaste, como % da renda anual "
                                   "(5% = 5 € por cada 100 € de renda).")
        med_v = st.number_input("Mediação na venda (%)", 0.0, 15.0, 5.0,
                                help="Comissão da imobiliária na venda, acrescida de IVA 23%.")
        mv = st.number_input("Imposto sobre mais-valias (%)", 0.0, 50.0, 14.0,
                             help="Taxa estimada sobre o lucro da revenda. Pessoas singulares: taxado 50% do ganho "
                                  "à taxa de IRS (por isso ~14% como valor médio indicativo). Empresas: cerca de "
                                  "21% de IRC. Pode ajustar ao seu caso.")
        st.form_submit_button(BTN, type="primary", icon=":material/refresh:", width="stretch")
    if notas:
        st.caption("Ajustes ao valor: " + ", ".join(notas))
    with st.expander("Anúncios comparáveis (venda)"):
        if lv:
            st.dataframe([{"Fonte": c["fonte"], "Local": c["local"], "Área": c["area"], "Preço": c["preco"],
                           "€/m²": round(c["preco"] / c["area"]), "Link": c.get("url", "")} for c in lv],
                         column_config={"Link": st.column_config.LinkColumn("Link")}, hide_index=True,
                         alt="Anúncios de venda comparáveis")
        else:
            st.write("Sem anúncios.")

# ---------------------------------------------------------------- CÁLCULO BASE
niveis = {k: S["nivel_%d" % i] for i, k in enumerate(calc.COMPONENTES)}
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

auto_c = calc.custos_automaticos(p)
auto_a = calc.custos_anuais_automaticos(p)
base_ov = {}
if S["cond_mes"] > 0:
    base_ov["condominio"] = S["cond_mes"] * 12
if S["seguro_real"] > 0:
    base_ov["seguro"] = S["seguro_real"]
base_c = calc.aplicar_overrides(auto_c, base_ov)
base_a = calc.aplicar_overrides(auto_a, base_ov)

INFO = {
    "imt": "IMT: imposto municipal sobre a compra. Calculado pela tabela progressiva de 2025 (continente), "
           "conforme o tipo de aquisição escolhido.",
    "selo": "Imposto do Selo: taxa legal de 0,8% sobre o preço de compra, paga na escritura.",
    "escritura": "Estimativa fixa de 750 € (escritura ~500 € + registo predial ~250 €). Os valores reais variam; "
                 "altere se tiver um orçamento.",
    "obras": "Obras = área × €/m² do estado escolhido (Bom/Novo = 0 €; Médio ≈ 350; Para recuperar ≈ 750; "
             "Ruína ≈ 1 100). Altere pelo valor de um orçamento real.",
    "imi": "IMI: estimado como preço × 65% (valor patrimonial tributário aproximado) × 0,35% (taxa mais "
           "comum). O valor real está na caderneta predial; altere se o souber.",
    "condominio": "Estimado em 0,60 €/m²/mês × 12. Se o anúncio indica o condomínio, indique-o em "
                  "Dados > Compra e financiamento (é usado o valor real).",
    "seguro": "Estimado em 0,05% do preço (mínimo 80 €/ano). Se souber o valor real, indique-o em "
              "Dados > Compra e financiamento.",
}


def ajuda(c):
    return "%s\n\nAutomático: %s (%s)." % (INFO.get(c["key"], c["formula"]), eur(c["valor"], 2), c["formula"])


# ---------------------------------------------------------------- CUSTOS (editáveis)
with t_custos:
    tot_box = st.container()
    st.caption("Os valores são calculados automaticamente (toque no «?» para ver como). "
               "Pode alterar qualquer um e carregar em «%s»." % BTN)
    with st.form("f_custos"):
        st.subheader("Custos de aquisição (€)")
        novos = {}
        for c in base_c:
            if c["key"] == "preco":
                continue
            novos[c["key"]] = (c, st.number_input(
                c["label"] + (" ✏️" if c["key"] in S["ov"] else ""), min_value=0.0, step=50.0,
                value=float(S["ov"].get(c["key"], c["valor"])), key="ov_%s_%d" % (c["key"], round(c["valor"])),
                help=ajuda(c)))
        st.subheader("Custos anuais (€/ano)")
        for c in base_a:
            novos[c["key"]] = (c, st.number_input(
                c["label"] + (" ✏️" if c["key"] in S["ov"] else ""), min_value=0.0, step=10.0,
                value=float(S["ov"].get(c["key"], c["valor"])), key="ov_%s_%d" % (c["key"], round(c["valor"])),
                help=ajuda(c)))
        if st.form_submit_button(BTN, type="primary", icon=":material/refresh:", width="stretch"):
            ov = {}
            for k, (c, v) in novos.items():
                if abs(v - c["valor"]) > 0.005:
                    ov[k] = v
            S["ov"] = ov
    if st.button("Repor valores automáticos", icon=":material/restart_alt:", width="stretch"):
        S["ov"] = {}
        for k in [k for k in S.keys() if k.startswith("ov_")]:
            del S[k]
        st.rerun()

custos = calc.aplicar_overrides(auto_c, {**base_ov, **S["ov"]})
anuais = calc.aplicar_overrides(auto_a, {**base_ov, **S["ov"]})
r = calc.calcular(p, custos, anuais)
sc = calc.pontuacao(p, r, (sv or {}).get("n", 0), valor_mercado)
preco_max = calc.preco_maximo_revenda(p) if venda > 0 else 0
anos_bruto = r["total"] / r["renda_anual"] if r["renda_anual"] > 0 else None
anos_liq = r["total"] / r["renda_liquida"] if r["renda_liquida"] > 0 else None

with tot_box:
    st.metric("Investimento total", eur(r["total"]))
    graf = {c["label"]: c["valor"] for c in custos if c["valor"] > 0 and c["key"] != "preco"}
    if graf:
        st.caption("Custos além do preço de compra (€)")
        st.bar_chart(graf, horizontal=True)

# ---------------------------------------------------------------- BANNER
cor = {"COMPRAR": "success", "COMPRAR ABAIXO DO PREÇO-ALVO": "info", "NEGOCIAR": "warning", "EVITAR": "error"}
with banner:
    getattr(st, cor.get(sc["recomendacao"], "info"))(
        "### %s\nPontuação %.0f/100 · Yield bruta %s · Margem revenda %s · ROI %s" % (
            sc["recomendacao"], sc["score"], pct(r["yield_bruta"]), pct(r["margem"]), pct(r["roi"])))

# ---------------------------------------------------------------- RESULTADOS
with t_result:
    st.button("Recalcular", icon=":material/refresh:", width="stretch", type="primary")
    a, b = st.columns(2)
    a.metric("Valor de mercado (estado atual)", eur(valor_mercado))
    b.metric("Investimento total", eur(r["total"]))
    a.metric("Renda estimada", eur(renda) + "/mês")
    b.metric("Preço máx. de compra (revenda)", eur(preco_max),
             help="Maior preço de compra que ainda deixa 20% de margem na REVENDA, com o valor de venda "
                  "esperado. Não tem a ver com rendimento do arrendamento.")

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
        st.metric("Anos para recuperar o investimento",
                  ("%.1f anos" % anos_liq).replace(".", ",") if anos_liq else "—",
                  ("só com a renda bruta: %.1f anos" % anos_bruto).replace(".", ",") if anos_bruto else None,
                  delta_color="off")
        with st.expander("O que significa?", icon=":material/info:"):
            st.write("**Fórmula:** investimento total ÷ renda líquida anual = %s ÷ %s." % (
                eur(r["total"]), eur(r["renda_liquida"])))
            st.write("O «cálculo de merceeiro»: quantos anos de renda são precisos para recuperar tudo o que "
                     "gastou. É o inverso da yield (100 ÷ yield). Abaixo de 15 anos costuma ser bom.")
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
                 ("Yield líquida %", round(r["yield_liquida"], 2)),
                 ("Anos para recuperar (renda líquida)", round(anos_liq, 1) if anos_liq else ""),
                 ("Margem revenda %", round(r["margem"], 2)), ("ROI %", round(r["roi"], 2))):
        w.writerow([k, v])
    w.writerow([])
    for c in custos:
        w.writerow([c["label"], c["valor"]])
    st.download_button("Exportar análise (CSV)", buf.getvalue().encode("utf-8-sig"), "analise_imovel.csv",
                       "text/csv", icon=":material/download:", width="stretch")
    st.caption("Os preços dos anúncios são preços pedidos; impostos e custos são estimativas.")
