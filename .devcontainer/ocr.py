"""Lê prints de anúncios (OCR) e extrai preço, área, tipologia e tipo (venda/arrendamento)."""
import os
import re
import shutil
import subprocess
import tempfile


def texto_da_imagem(dados):
    """Devolve o texto de uma imagem (bytes). Usa Tesseract; se não existir, tenta RapidOCR."""
    if shutil.which("tesseract"):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "img.png")
            with open(f, "wb") as fh:
                fh.write(dados)
            langs = ["por+eng", "eng"]
            for lg in langs:
                r = subprocess.run(["tesseract", f, "stdout", "-l", lg, "--psm", "11"],
                                   capture_output=True, timeout=90)
                if r.returncode == 0 and r.stdout.strip():
                    return r.stdout.decode("utf-8", "ignore")
    try:
        from rapidocr_onnxruntime import RapidOCR
        res, _ = RapidOCR()(dados)
        return "\n".join(x[1] for x in (res or []))
    except Exception:  # noqa: BLE001
        raise RuntimeError("Leitor de imagens indisponível neste servidor.")


def _num(s):
    s = re.sub(r"[ \u00a0.]", "", s).replace(",", ".")
    return float(s)


def extrair(texto):
    """Devolve lista de dicts {tipo, preco, area, tipologia} encontrados no texto."""
    t = texto.replace("\u20ac", "€")
    precos = []
    for m in re.finditer(r"(\d{1,3}(?:[ \u00a0.]\d{3})+|\d{3,7})(?:,\d{1,2})?\s*€\s*(/\s*m[eê]s)?", t, re.I):
        try:
            v = _num(m.group(0).split("€")[0])
        except ValueError:
            continue
        if v >= 200:
            precos.append((v, bool(m.group(2))))
    if not precos:  # o OCR por vezes perde o símbolo €
        for m in re.finditer(r"(?<![\d.,])(\d{1,3}(?:[ \u00a0.]\d{3})+|\d{4,7})(?![\d.,]*\s*(?:m\s*[²2]|%))", t):
            v = _num(m.group(1))
            if v >= 200:
                precos.append((v, False))
    areas = []
    for m in re.finditer(r"(\d{2,4}(?:[.,]\d{1,2})?)\s*m\s*[²2]", t, re.I):
        v = _num(m.group(1))
        if 10 <= v <= 2000:
            areas.append(v)
    tip = re.search(r"\bT\s?([0-9])\b", t, re.I)
    arr_txt = bool(re.search(r"arrend|alug|/\s*m[eê]s|por m[eê]s", t, re.I))
    # remove €/m² (preço por m²) quando o preço total aparece também
    out = []
    n = min(len(precos), len(areas))
    for i in range(n):
        p, mensal = precos[i]
        arr = mensal or (arr_txt and p < 20000)
        out.append(dict(tipo="Arrendamento" if arr else "Venda", preco=p, area=areas[i],
                        tipologia="T" + tip.group(1) if tip else ""))
    return out
