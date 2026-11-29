"""Pesquisa de imóveis comparáveis na internet (Imovirtual) e estimativa de mercado."""
from __future__ import annotations

import html
import json
import re
import statistics
import time
import unicodedata

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36",
    "Accept-Language": "pt-PT,pt;q=0.9",
}
ROOMS = {"T0": "ZERO", "T1": "ONE", "T2": "TWO", "T3": "THREE", "T4": "FOUR", "T5+": "FIVE"}
ROOMS_ORDER = ["ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN"]

DISTRITOS = ["Aveiro", "Beja", "Braga", "Bragança", "Castelo Branco", "Coimbra", "Évora", "Faro", "Guarda",
             "Leiria", "Lisboa", "Portalegre", "Porto", "Santarém", "Setúbal", "Viana do Castelo",
             "Vila Real", "Viseu", "Açores", "Madeira"]

# Valores indicativos (€/m2 venda, €/m2/mês renda) usados só se a pesquisa online falhar.
REFERENCIA = {
    "lisboa": (5200, 21), "porto": (3500, 15), "cascais": (4800, 20), "oeiras": (4200, 18),
    "amadora": (3000, 15), "sintra": (2800, 13), "loures": (2700, 13), "almada": (2700, 13),
    "setubal": (2100, 11), "braga": (2200, 11), "coimbra": (2200, 10), "faro": (3000, 13),
    "loule": (3800, 15), "portimao": (3300, 14), "lagos": (4300, 17), "funchal": (3300, 14),
    "vila nova de gaia": (2700, 13), "matosinhos": (3100, 14), "aveiro": (2400, 11),
    "leiria": (1900, 9), "guimaraes": (1800, 9), "viseu": (1700, 8), "evora": (1900, 9),
}
REFERENCIA_PT = (2300, 11)


def slug(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", txt.lower()).strip("-")


def _next_data(html: str) -> dict | None:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else None


def _fetch_page(url: str) -> tuple[list[dict], int]:
    r = requests.get(url, headers=HEADERS, timeout=25)
    if r.status_code != 200:
        return [], 0
    d = _next_data(r.text)
    if not d:
        return [], 0
    try:
        sa = d["props"]["pageProps"]["data"]["searchAds"]
        return sa.get("items") or [], int((sa.get("pagination") or {}).get("totalPages", 1))
    except (KeyError, TypeError):
        return [], 0


def _price(it: dict) -> float | None:
    tp = it.get("totalPrice") or {}
    v = tp.get("value") if isinstance(tp, dict) else None
    return float(v) if v else None


def _loc(it: dict) -> str:
    loc = it.get("location") or {}
    try:
        addr = loc.get("address") or {}
        parts = [addr.get("street", {}) and addr["street"].get("name"),
                 (addr.get("city") or {}).get("name")]
        parts = [x for x in parts if x]
        if parts:
            return ", ".join(parts)
    except AttributeError:
        pass
    return it.get("locationLabel", {}).get("value", "") if isinstance(it.get("locationLabel"), dict) else ""


def _imovirtual(distrito, concelho, freguesia, operacao, tipo_imovel, paginas, rua, log) -> list[dict]:
    """Anúncios do Imovirtual para um local (freguesia ou concelho)."""
    base = "https://www.imovirtual.com/pt/resultados/%s/%s" % (operacao, tipo_imovel)
    partes = [slug(distrito), slug(concelho)] + ([slug(freguesia)] if freguesia else [])
    cam = "/".join(partes)
    try:
        itens, total_pages = _fetch_page("%s/%s?viewType=listing" % (base, cam))
        for pg in range(2, min(total_pages, paginas) + 1):
            itens += _fetch_page("%s/%s?viewType=listing&page=%d" % (base, cam, pg))[0]
    except requests.RequestException as e:
        log("Imovirtual indisponível: %s" % e)
        return []
    out = []
    for it in itens:
        preco, ar = _price(it), it.get("areaInSquareMeters")
        if not preco or not ar:
            continue
        local = _loc(it)
        rua_ok = bool(rua.strip()) and slug(rua) in slug(local + " " + (it.get("title") or ""))
        out.append(dict(
            titulo=(it.get("title") or "")[:90], preco=preco, area=float(ar),
            quartos=it.get("roomsNumber") or "", local=("★ " if rua_ok else "") + local, mesma_rua=rua_ok,
            url="https://www.imovirtual.com/pt/anuncio/%s" % it.get("slug", ""),
            fonte="Imovirtual", incluir=True,
        ))
    return out


def _sapo(concelho, freguesia, operacao, tipo_imovel, paginas, rua, log) -> list[dict]:
    """Anúncios do Casa SAPO (HTML público) para um local."""
    verbo = "comprar" if operacao == "comprar" else "alugar"
    tipo = "apartamentos" if tipo_imovel == "apartamento" else "moradias"
    cam = "/".join([slug(concelho)] + ([slug(freguesia)] if freguesia else []))
    out = []
    for pg in range(1, paginas + 1):
        url = "https://casa.sapo.pt/%s-%s/%s/%s" % (verbo, tipo, cam, "" if pg == 1 else "?pn=%d" % pg)
        try:
            r = requests.get(url, headers=HEADERS, timeout=25)
            if r.status_code == 429:  # limite de pedidos: espera e tenta uma vez
                time.sleep(4)
                r = requests.get(url, headers=HEADERS, timeout=25)
        except requests.RequestException as e:
            log("Casa SAPO indisponível: %s" % e)
            break
        if r.status_code != 200:
            break
        time.sleep(0.7)
        blocos = r.text.split('class="property-info-content"')[1:]
        if not blocos:
            break
        for b in blocos:
            def campo(nome):
                m = re.search(r'class="%s">(.*?)</div>' % nome, b, re.S)
                return html.unescape(_txt(m.group(1))).replace("\xa0", " ") if m else ""
            tit, local, feats = campo("property-type"), campo("property-location"), campo("property-features-text")
            preco_txt = campo("property-price-value")
            pm = re.search(r"([\d.\s]+)\s*€", preco_txt)
            am = re.search(r"([\d.,]+)\s*m²", feats)
            if not pm or not am:
                continue
            try:
                preco = float(re.sub(r"[^\d]", "", pm.group(1)))
                ar = float(am.group(1).replace(".", "").replace(",", "."))
            except ValueError:
                continue
            qm = re.search(r"T(\d)", tit)
            um = re.search(r'href="[^"]*?(?:&amp;|&|\?)l=([^"]+?)(?:\?g3pid[^"]*)?"', b)
            rua_ok = bool(rua.strip()) and slug(rua) in slug(local)
            out.append(dict(
                titulo=tit[:90], preco=preco, area=ar,
                quartos=ROOMS_ORDER[min(int(qm.group(1)), 10)] if qm else "",
                local=("★ " if rua_ok else "") + local, mesma_rua=rua_ok,
                url=um.group(1) if um else "https://casa.sapo.pt", fonte="Casa SAPO", incluir=True,
            ))
    return out


MIN_COMPARAVEIS = 6


def pesquisar(distrito: str, concelho: str, freguesia: str, operacao: str, tipo_imovel: str,
              tipologia: str, area: float, paginas: int = 3, log=print, rua: str = "") -> list[dict]:
    """operacao: 'comprar' | 'arrendar'; tipo_imovel: 'apartamento' | 'moradia'.

    Pesquisa por níveis (freguesia -> concelho) em várias fontes e só alarga quando há
    poucos comparáveis. Cada anúncio devolvido traz 'nivel' (critério usado)."""
    rooms = ROOMS.get(tipologia)

    def filtra(lista, tip, tol):
        res = []
        for c in lista:
            if tip and rooms and c["quartos"] and c["quartos"] != rooms:
                continue
            if area and not (area * (1 - tol) <= c["area"] <= area * (1 + tol)):
                continue
            res.append(c)
        return res

    niveis = ([freguesia] if freguesia else []) + [""]
    cache: dict[str, list[dict]] = {}

    def anuncios(freg):
        if freg not in cache:
            todos = _imovirtual(distrito, concelho, freg, operacao, tipo_imovel, paginas, rua, log)
            todos += _sapo(concelho, freg, operacao, tipo_imovel, paginas, rua, log)
            vistos, unicos = set(), []
            for c in todos:  # remove duplicados entre fontes (mesmo preço e área)
                k = (round(c["preco"]), round(c["area"]))
                if k not in vistos:
                    vistos.add(k)
                    unicos.append(c)
            cache[freg] = unicos
        return cache[freg]

    # do mais semelhante para o mais lato: só alarga quando há poucos comparáveis
    criterios = [(f, True, t) for t in (.25, .4) for f in niveis] + [(f, False, .4) for f in niveis]
    for freg, tip, tol in criterios:
        sel = filtra(anuncios(freg), tip, tol)
        if len(sel) >= MIN_COMPARAVEIS:
            desc = "%s · %s, área ±%d%%" % (freg or concelho, "mesma tipologia" if tip else "qualquer tipologia", tol * 100)
            log("Fontes: %s – %d comparáveis (%s)" % (", ".join(sorted({c["fonte"] for c in sel})), len(sel), desc))
            for c in sel:
                c["nivel"] = desc
            return sel
    ultimo = next((cache[f] for f in niveis if cache.get(f)), [])
    if not ultimo:
        return []
    sel = filtra(ultimo, False, .6) or ultimo
    log("Poucos comparáveis (%d) – resultado com baixa confiança." % len(sel))
    for c in sel:
        c["nivel"] = "%s · poucos comparáveis" % concelho
    return sel


def estatisticas(comps: list[dict], operacao: str) -> dict | None:
    """€/m2 (venda) ou €/m2/mês (renda) após remover outliers."""
    vals = [c["preco"] / c["area"] for c in comps if c.get("incluir", True) and c["area"] > 0]
    if len(vals) < 3:
        return dict(n=len(vals), mediana=statistics.median(vals), media=statistics.mean(vals),
                    minimo=min(vals), maximo=max(vals)) if vals else None
    vals.sort()
    q1, q3 = vals[len(vals) // 4], vals[(3 * len(vals)) // 4]
    iqr = q3 - q1
    vals = [v for v in vals if q1 - 1.5 * iqr <= v <= q3 + 1.5 * iqr] or vals
    return dict(n=len(vals), mediana=statistics.median(vals), media=statistics.mean(vals),
                minimo=min(vals), maximo=max(vals))


SCORES = {  # concelho: (localização, valorização) – opinião indicativa
    "lisboa": (9, 8), "porto": (8, 8), "cascais": (8, 7), "oeiras": (8, 7), "amadora": (6, 6), "sintra": (6, 6),
    "loures": (5, 6), "odivelas": (6, 6), "almada": (6, 7), "seixal": (5, 6), "barreiro": (5, 6), "setubal": (6, 6),
    "braga": (7, 7), "coimbra": (7, 6), "faro": (7, 7), "loule": (8, 8), "portimao": (7, 7), "lagos": (8, 7),
    "funchal": (7, 7), "vila nova de gaia": (7, 7), "matosinhos": (7, 7), "maia": (7, 6), "gondomar": (5, 5),
    "aveiro": (7, 7), "leiria": (6, 6), "guimaraes": (6, 6), "viseu": (6, 6), "evora": (6, 6), "mafra": (6, 6),
    "vila franca de xira": (5, 6),
}
ZONAS_PRIME = ["baixa", "centro", "chiado", "avenidas", "foz", "boavista", "cedofeita", "ribeira", "campo de ourique",
               "estrela", "belem", "parque das nacoes", "alvalade", "saldanha", "principe real", "misericordia",
               "santo ildefonso", "aldoar", "lapa", "avenida da liberdade"]
ZONAS_EMERGENTES = ["alcantara", "marvila", "beato", "santos", "intendente", "bonfim", "campanha", "lordelo",
                    "braco de prata", "olivais", "campolide", "arroios", "paranhos", "matosinhos"]


def _txt(html_frag: str) -> str:
    t = re.sub(r"<br\s*/?>|</p>|</li>", "\n", html_frag or "")
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def _estado_de_texto(txt: str, ano: int | None = None) -> str | None:
    t = unicodedata.normalize("NFKD", txt.lower()).encode("ascii", "ignore").decode()
    if re.search(r"\bruina\b|ruinas", t):
        return "Ruína"
    if re.search(r"para recuperar|para remodelar|para renovar|para reconstruir|a necessitar de obras|"
                 r"necessita de obras|precisa de obras|para restaurar|a recuperar", t):
        return "Para recuperar"
    if re.search(r"remodelad|renovad|totalmente reabilitad|reabilitad|recem|nova construcao|construcao nova|"
                 r"\bnovo\b|\bnova\b|a estrear|em construcao", t):
        return "Novo / Remodelado"
    if re.search(r"bom estado|bem conservad|excelente estado|muito bom estado|impecavel|conservad", t):
        return "Bom estado"
    if ano and ano >= 2015:
        return "Bom estado"
    return None


def _tipologia(txt: str, quartos: int | None = None) -> str | None:
    m = re.search(r"\bT\s?(\d)\b", txt, re.I)
    if m:
        n = int(m.group(1))
        return "T5+" if n >= 5 else "T%d" % n
    if quartos is not None:
        return "T5+" if quartos >= 5 else "T%d" % quartos
    return None


def importar_url(url: str) -> dict:
    """Lê um anúncio (Imovirtual com detalhe; outros sites em modo genérico) e devolve os campos do formulário."""
    url = url.strip()
    if not re.match(r"https?://", url, re.I):
        url = "https://" + url
    r = requests.get(url, headers=HEADERS, timeout=25)
    if r.status_code != 200:
        if r.status_code in (401, 403, 429):
            raise ValueError("Este site bloqueia a leitura automática (erro %d). Use um link do Imovirtual ou "
                             "preencha manualmente." % r.status_code)
        raise ValueError("O site respondeu com o erro %d. Confirme o link." % r.status_code)
    html = r.text
    out: dict = {"url": url}
    d = _next_data(html)
    ad = ((d or {}).get("props") or {}).get("pageProps", {}).get("ad") if d else None
    descricao = ""
    if ad:
        tg = ad.get("target") or {}
        titulo = ad.get("title") or ""
        descricao = _txt(ad.get("description") or "")
        out["titulo"] = titulo
        out["operacao"] = "arrendar" if str(tg.get("OfferType", "")).lower().startswith("arrend") or \
            "arrendar" in url.lower() or "arrendamento" in url.lower() else "comprar"
        try:
            out["preco"] = float(tg.get("Price") or (ad.get("characteristics") or [{}])[0].get("value"))
        except (TypeError, ValueError):
            pass
        try:
            out["area"] = float(str(tg.get("Area")).replace(",", "."))
        except (TypeError, ValueError):
            pass
        quartos = None
        try:
            quartos = int((tg.get("Rooms_num") or [None])[0]) - 1
        except (TypeError, ValueError):
            pass
        out["tipologia"] = _tipologia(titulo + " " + descricao[:400]) or _tipologia("", max(quartos, 0) if quartos is not None else None)
        out["tipo_imovel"] = "Moradia" if str(tg.get("ProperType", "")).lower().startswith(("moradia", "house")) \
            else "Apartamento"
        locs = {l.get("locationLevel"): l.get("name") for l in
                ((ad.get("location") or {}).get("reverseGeocoding") or {}).get("locations", [])}
        out["distrito"] = locs.get("district")
        out["concelho"] = locs.get("council")
        par = locs.get("parish") or ""
        out["freguesia"] = locs.get("neighborhood") or par if len(par) > 40 else (par or locs.get("neighborhood"))
        rua = (((ad.get("location") or {}).get("address") or {}).get("street") or {}).get("name")
        if rua:
            out["rua"] = rua
        fl = (tg.get("Floor_no") or [""])[0]
        if fl:
            m = re.search(r"floor_(\d+)", fl)
            if "ground" in fl:
                out["andar"] = "R/C"
            elif "cellar" in fl or "basement" in fl:
                out["andar"] = "Cave"
            elif m:
                out["andar"] = "6 ou mais" if int(m.group(1)) >= 6 else m.group(1)
            elif "higher" in fl:
                out["andar"] = "6 ou mais"
        extras = " ".join(tg.get("Extras_types") or [])
        out["elevador"] = "lift" in extras
        out["varanda"] = bool(re.search(r"balcony|terrace|garden", extras)) or \
            bool(re.search(r"varanda|terra[cç]o", descricao, re.I))
        out["garagem"] = bool(re.search(r"garage|parking", extras)) or \
            bool(re.search(r"garagem|estacionamento", descricao, re.I))
        out["mobilado"] = bool(re.search(r"mobilad", titulo + descricao, re.I)) and \
            not re.search(r"n[aã]o mobilad|sem mobili", titulo + descricao, re.I)
        ano = None
        try:
            ano = int(tg.get("Build_year"))
        except (TypeError, ValueError):
            pass
        est = _estado_de_texto(titulo + " " + descricao, ano)
        if est is None and (tg.get("Construction_status") or [""])[0] == "to_renovation":
            est = "Para recuperar"
        out["estado"] = est
        out["ano"] = ano
        out["certificado"] = (tg.get("Energy_certificate") or [""])[0].upper() or None
        out["fonte"] = "Imovirtual"
    else:
        # modo genérico: JSON-LD, meta tags e texto
        blobs = re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I)
        txt_all = ""
        for b in blobs:
            try:
                j = json.loads(b)
            except ValueError:
                continue
            for it in (j if isinstance(j, list) else [j]):
                if not isinstance(it, dict):
                    continue
                txt_all += " " + (it.get("name") or "") + " " + (it.get("description") or "")
                of = it.get("offers")
                if isinstance(of, list) and of:
                    of = of[0]
                if isinstance(of, dict) and of.get("price") and "preco" not in out:
                    try:
                        out["preco"] = float(of["price"])
                    except (TypeError, ValueError):
                        pass
                fs = it.get("floorSize")
                if isinstance(fs, dict) and fs.get("value") and "area" not in out:
                    try:
                        out["area"] = float(str(fs["value"]).replace(",", "."))
                    except ValueError:
                        pass
                ad_ = it.get("address")
                if isinstance(ad_, dict):
                    out.setdefault("concelho", ad_.get("addressLocality"))
                    out.setdefault("rua", ad_.get("streetAddress"))
        og = re.findall(r'<meta[^>]+(?:property|name)="(?:og:title|og:description|description)"[^>]+content="([^"]*)"', html, re.I)
        m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
        titulo = (og[0] if og else (m.group(1).strip() if m else ""))
        out["titulo"] = titulo
        corpo = _txt(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I))
        texto = " ".join([titulo, " ".join(og), txt_all, corpo[:6000]])
        if "preco" not in out:
            pm = re.search(r"(\d{1,3}(?:[. \u00a0]\d{3})+|\d{4,8})\s*(?:€|eur)", texto, re.I)
            if pm:
                out["preco"] = float(re.sub(r"\D", "", pm.group(1)))
        if "area" not in out:
            am = re.search(r"(\d{2,4}(?:[,.]\d+)?)\s*m(?:²|2)", texto, re.I)
            if am:
                out["area"] = float(am.group(1).replace(",", "."))
        out["tipologia"] = _tipologia(texto)
        out["tipo_imovel"] = "Moradia" if re.search(r"moradia|vivenda", texto, re.I) and not re.search(
            r"apartamento", titulo, re.I) else "Apartamento"
        low = (url + " " + titulo).lower()
        out["operacao"] = "arrendar" if re.search(r"arrend|alug|rent", low) else "comprar"
        out["elevador"] = bool(re.search(r"elevador", texto, re.I))
        out["varanda"] = bool(re.search(r"varanda|terra[cç]o", texto, re.I))
        out["garagem"] = bool(re.search(r"garagem|estacionamento", texto, re.I))
        out["estado"] = _estado_de_texto(titulo + " " + txt_all)
        fm = re.search(r"(\d{1,2})\s*[ºo°.]?\s*andar", texto, re.I)
        if fm:
            out["andar"] = "6 ou mais" if int(fm.group(1)) >= 6 else fm.group(1)
        elif re.search(r"r/c|rés[- ]do[- ]ch[ãa]o|res-do-chao", texto, re.I):
            out["andar"] = "R/C"
        dm = re.findall(r"\b(" + "|".join(re.escape(x) for x in DISTRITOS) + r")\b", titulo + " " + url)
        if dm:
            out["distrito"] = dm[-1]
        out["fonte"] = re.sub(r"^www\.", "", re.sub(r"https?://([^/]+).*", r"\1", url))
        if "preco" not in out and "area" not in out:
            raise ValueError("Não consegui ler dados deste site. Preencha manualmente (ou use um link do Imovirtual).")
    return {k: v for k, v in out.items() if v not in (None, "")}


def sugerir_scores(concelho: str, freguesia: str, rua: str = "") -> tuple[int, int, str]:
    """Sugere (localização, valorização) e explica porquê."""
    c = slug(concelho).replace("-", " ")
    zona = slug(" ".join([freguesia, rua])).replace("-", " ")
    if c in SCORES:
        loc, val = SCORES[c]
        why = "concelho de %s" % concelho.strip().title()
    else:
        m2 = referencia(concelho)[0]
        loc, val = max(3, min(8, round(2 + m2 / 650))), 5
        why = "sem dados específicos do concelho: estimado pelo nível de preços (≈%d €/m²)" % m2
    if any(z in zona for z in ZONAS_PRIME):
        loc = min(10, loc + 1)
        why += " + zona central/prime"
    if any(z in zona for z in ZONAS_EMERGENTES):
        val = min(10, val + 1)
        why += " + zona em transformação"
    return loc, val, why


def referencia(concelho: str) -> tuple[float, float, bool]:
    r = REFERENCIA.get(slug(concelho).replace("-", " "))
    return (r[0], r[1], True) if r else (REFERENCIA_PT[0], REFERENCIA_PT[1], False)
