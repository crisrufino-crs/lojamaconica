"""Conferência com o Quadro de Obreiros do GOB-SP (página "Minha Loja" do sistema Gestão de Lojas / Conecta).

O Secretário salva a página do GOB-SP em PDF (ou copia o texto dela) e envia aqui. O sistema lê cada obreiro
(CIM, nome, grau, cargo, vínculo, datas), encontra o Irmão correspondente no cadastro, mostra as diferenças e,
depois da confirmação, atualiza os campos: vínculo (Cotizante/Filiado e a Loja nº), grau, cargo, CIM e datas.
"""
import difflib
import io
import re
import unicodedata
from datetime import date, datetime

from django.db import transaction
from django.utils import timezone

from . import servicos
from .models import Grau, HistoricoGrau, Irmao, LojaCoirma

MAX_BYTES = 10 * 1024 * 1024

CARGOS = {  # abreviação usada pelo GOB-SP -> nome por extenso
    "vm": "Venerável Mestre", "1vig": "1º Vigilante", "2vig": "2º Vigilante", "secr": "Secretário",
    "sec": "Secretário", "tes": "Tesoureiro", "chanc": "Chanceler", "orad": "Orador", "dest": "Deputado Estadual",
    "mc": "Mestre de Cerimônias", "hosp": "Hospitaleiro", "exp": "Experto", "cobint": "Cobridor Interno",
    "cobext": "Cobridor Externo", "1diac": "1º Diácono", "2diac": "2º Diácono", "mban": "Mestre de Banquetes",
    "porest": "Porta-Estandarte", "porband": "Porta-Bandeira", "porespada": "Porta-Espada", "arq": "Arquiteto",
    "bibl": "Bibliotecário", "mharm": "Mestre de Harmonia", "dfed": "Deputado Federal", "vmh": "Venerável de Honra",
}
GRAU_TEXTO = dict(Irmao.GRAUS_GOB)
VINCULO_TEXTO = dict(Irmao.VINCULOS)

_DATA = r"(\d{2}/\d{2}/\d{4}|[-–—])"
_LINHA = re.compile(
    r"(?<!\d)(?P<cim>\d{3,8})\s+(?P<nome>[^\d]+?)\s+(?P<grau>AM|CM|MM|MI|M\.?I\.?|M\.?M\.?|C\.?M\.?|A\.?M\.?)\s+"
    r"(?P<cargo>\S+?)\s+(?P<vinculo>Cotizante|Isento|Art\.?\s*27|Filiado(?:\s*[·•.\-–—]?\s*n[º°o.]?\s*(?P<loja>\d+))?)\s+"
    + _DATA + r"\s+" + _DATA + r"\s+" + _DATA, re.IGNORECASE)
_LIXO = re.compile(r"^.*(Gestão de Lojas|gobsp\.com\.br|^\s*CIM\s+NOME\s+GRAU).*$", re.IGNORECASE | re.MULTILINE)
_RESUMO = {"membros ativos": "ativos", "aprendizes": "AM", "companheiros": "CM", "mestres": "MM",
           "m. instalados": "MI", "cotizantes": "cotizante", "filiados": "filiado", "isentos": "isento", "art. 27": "art27"}


class ErroGOB(Exception):
    pass


def chave(texto):
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.lower())


def _palavras(texto):
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return [p for p in re.findall(r"[a-z]+", sem_acento) if p not in ("de", "da", "do", "das", "dos", "e")]


def _data(texto):
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def cargo_por_extenso(sigla):
    sigla = (sigla or "").strip()
    if sigla in ("-", "–", "—", ""):
        return ""
    return CARGOS.get(re.sub(r"^(\d)o", r"\1", chave(sigla)), sigla)  # "1ºVig" -> "1ovig" -> "1vig"


def ler_arquivo(arquivo):
    """Texto de um PDF (página do GOB-SP salva em PDF) ou de um arquivo de texto."""
    if arquivo.size > MAX_BYTES:
        raise ErroGOB("O arquivo passa de 10 MB. Salve só a página “Minha Loja” do GOB-SP em PDF.")
    conteudo = arquivo.read()
    if conteudo[:5] == b"%PDF-":
        try:
            from pypdf import PdfReader
            leitor = PdfReader(io.BytesIO(conteudo))
            return "\n".join(pagina.extract_text() or "" for pagina in leitor.pages)
        except Exception as erro:  # PDF corrompido, protegido etc.
            raise ErroGOB(f"Não consegui ler este PDF ({erro.__class__.__name__}). "
                          "Abra a página do GOB-SP, use Imprimir › Salvar como PDF e envie de novo.") from erro
    for codificacao in ("utf-8", "latin-1"):
        try:
            return conteudo.decode(codificacao)
        except UnicodeDecodeError:
            continue
    raise ErroGOB("Envie o PDF da página “Minha Loja” do GOB-SP.")


def interpretar(texto):
    """Lê o texto da página do GOB-SP. Devolve {"obreiros": [...], "resumo": {...}, "emitido": "dd/mm/aaaa"}."""
    texto = (texto or "").replace("\xa0", " ")
    resumo = {}
    plano = re.sub(r"\s+", " ", texto)
    for rotulo, campo in _RESUMO.items():
        achou = re.search(r"(\d+)\s+" + re.escape(rotulo).replace(r"\ ", r"\s*") + r"(?![a-z])", plano, re.IGNORECASE)
        if achou:
            resumo[campo] = int(achou.group(1))
    emitido = re.search(r"emitido em (\d{2}/\d{2}/\d{4})", plano)
    limpo = _LIXO.sub(" ", texto)
    obreiros, vistos = [], set()
    for m in _LINHA.finditer(limpo):
        grau = re.sub(r"[^A-Z]", "", m.group("grau").upper())
        vinculo_bruto = chave(m.group("vinculo"))
        vinculo = ("filiado" if vinculo_bruto.startswith("filiado") else "art27" if vinculo_bruto.startswith("art")
                   else vinculo_bruto)
        cim = m.group("cim")
        if cim in vistos:
            continue
        vistos.add(cim)
        obreiros.append({
            "cim": cim, "nome": re.sub(r"\s+", " ", m.group("nome")).strip(), "grau": grau,
            "cargo_sigla": m.group("cargo") if m.group("cargo") not in "-–—" else "",
            "cargo": cargo_por_extenso(m.group("cargo")), "vinculo": vinculo, "loja": m.group("loja") or "",
            "iniciacao": _iso(m.group(7)), "elevacao": _iso(m.group(8)), "exaltacao": _iso(m.group(9))})
    if not obreiros:
        raise ErroGOB("Não encontrei o Quadro de Obreiros neste arquivo. Envie o PDF da página “Minha Loja” do "
                      "sistema Gestão de Lojas do GOB-SP (a que tem as colunas CIM, Nome, Grau, Cargo, Vínculo…).")
    return {"obreiros": obreiros, "resumo": resumo, "emitido": emitido.group(1) if emitido else ""}


def _iso(texto):
    d = _data(texto)
    return d.isoformat() if d else ""


def _br(iso):
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def _encontrar(irmaos, obreiro, usados):
    """Irmão do cadastro que corresponde ao obreiro do GOB-SP: pelo CIM; senão pelo nome."""
    cim = obreiro["cim"].lstrip("0")
    for i in irmaos:
        if i.pk not in usados and re.sub(r"\D", "", i.cim or "").lstrip("0") == cim:
            return i, "CIM"
    alvo = chave(obreiro["nome"])
    for i in irmaos:
        if i.pk not in usados and chave(i.nome) == alvo:
            return i, "nome"
    # nome parecido: todas as palavras do GOB no nome do cadastro (ou o contrário), ou grafia quase igual
    p_gob = set(_palavras(obreiro["nome"]))
    melhor, nota = None, 0
    for i in irmaos:
        if i.pk in usados:
            continue
        p_cad = set(_palavras(i.nome))
        if not p_cad or not p_gob:
            continue
        mesma_ponta = _palavras(i.nome)[0] == _palavras(obreiro["nome"])[0]
        contido = mesma_ponta and (p_gob <= p_cad or p_cad <= p_gob) and min(len(p_cad), len(p_gob)) >= 2
        razao = difflib.SequenceMatcher(None, chave(i.nome), alvo).ratio()
        pontos = 1.0 if contido else razao
        if pontos > nota:
            melhor, nota = i, pontos
    if melhor and nota >= 0.88:
        return melhor, "nome parecido"
    return None, ""


def conferir(loja, dados):
    """Compara o quadro do GOB-SP com o cadastro. Não grava nada."""
    irmaos = list(Irmao.objects.filter(loja=loja).select_related("grau"))
    historico = {}
    for h in HistoricoGrau.objects.filter(loja=loja).select_related("grau"):
        historico.setdefault(h.irmao_id, {})[h.grau.ordem] = h.data
    coirmas = {re.sub(r"\D", "", c.numero or ""): c.nome for c in LojaCoirma.objects.filter(loja=loja) if c.numero}
    graus = {s: servicos.grau_da_sigla(loja, s) for s in GRAU_TEXTO}
    usados, linhas = set(), []
    for o in dados["obreiros"]:
        irmao, como = _encontrar(irmaos, o, usados)
        mudancas = []
        if irmao:
            usados.add(irmao.pk)
            h = historico.get(irmao.pk, {})
            novo_grau = graus.get(o["grau"])
            comparar = [
                ("CIM", irmao.cim or "", o["cim"]),
                ("Vínculo", irmao.get_vinculo_display(), VINCULO_TEXTO[o["vinculo"]]),
                ("Loja nº do vínculo", irmao.loja_vinculo, o["loja"]),
                ("Grau", str(irmao.grau or ""), str(novo_grau or GRAU_TEXTO[o["grau"]])),
                ("Cargo", irmao.cargo, o["cargo"]),
                ("Iniciação", _br(irmao.data_iniciacao.isoformat()) if irmao.data_iniciacao else "", _br(o["iniciacao"])),
                ("Elevação", h[2].strftime("%d/%m/%Y") if 2 in h else "", _br(o["elevacao"])),
                ("Exaltação", h[3].strftime("%d/%m/%Y") if 3 in h else "", _br(o["exaltacao"])),
                ("Paga mensalidade aqui", "Sim" if irmao.cotizante else "Não",
                 {"cotizante": "Sim", "filiado": "Não", "isento": "Não"}.get(o["vinculo"], "Sim" if irmao.cotizante else "Não")),
            ]
            mudancas = [{"campo": c, "de": de, "para": para} for c, de, para in comparar
                        if para and chave(de) != chave(para)]
        linhas.append({**o, "pk": irmao.pk if irmao else None, "nome_cadastro": irmao.nome if irmao else "",
                       "como": como, "mudancas": mudancas, "grau_texto": GRAU_TEXTO[o["grau"]],
                       "vinculo_texto": VINCULO_TEXTO[o["vinculo"]] + (f" · Loja nº {o['loja']}" if o["loja"] else ""),
                       "loja_nome": coirmas.get(o["loja"], ""),
                       "situacao": irmao.get_situacao_display() if irmao else "",
                       "fora_do_quadro": bool(irmao and not irmao.no_quadro)})
    ausentes = [{"pk": i.pk, "nome": i.nome, "cim": i.cim, "situacao": i.get_situacao_display(),
                 "vinculo": i.vinculo_texto} for i in irmaos if i.no_quadro and i.pk not in usados]
    contagem = {"cotizante": 0, "filiado": 0, "isento": 0, "art27": 0}
    for o in dados["obreiros"]:
        contagem[o["vinculo"]] += 1
    return {"linhas": linhas, "ausentes": ausentes, "resumo": dados.get("resumo", {}), "emitido": dados.get("emitido", ""),
            "total": len(linhas), "encontrados": sum(1 for l in linhas if l["pk"]),
            "novos": sum(1 for l in linhas if not l["pk"]),
            "com_mudanca": sum(1 for l in linhas if l["pk"] and l["mudancas"]), "contagem": contagem}


@transaction.atomic
def gravar(loja, conferencia, incluir_novos=True):
    """Aplica o quadro do GOB-SP no cadastro. Devolve {"atualizados": n, "incluidos": n, "sem_mudanca": n}."""
    hoje = timezone.localdate()
    graus = {s: servicos.grau_da_sigla(loja, s) for s in GRAU_TEXTO}
    resultado = {"atualizados": 0, "incluidos": 0, "sem_mudanca": 0}
    for l in conferencia["linhas"]:
        irmao = Irmao.objects.filter(loja=loja, pk=l["pk"]).first() if l["pk"] else None
        if irmao is None:
            if not incluir_novos:
                continue
            irmao = Irmao(loja=loja, nome=l["nome"], situacao="ativo")
            resultado["incluidos"] += 1
        elif l["mudancas"]:
            resultado["atualizados"] += 1
        else:
            resultado["sem_mudanca"] += 1
        irmao.cim = l["cim"]
        irmao.vinculo, irmao.loja_vinculo, irmao.grau_gob = l["vinculo"], l["loja"], l["grau"]
        if l["cargo"] or l["cargo_sigla"] == "":
            irmao.cargo = l["cargo"]
        if l["vinculo"] == "cotizante":
            irmao.cotizante = True
        elif l["vinculo"] in ("filiado", "isento"):
            irmao.cotizante = False
        if l["iniciacao"]:
            irmao.data_iniciacao = date.fromisoformat(l["iniciacao"])
        if graus.get(l["grau"]):
            irmao.grau = graus[l["grau"]]
        irmao.conferido_gob_em = hoje
        irmao.save()
        # Controle de graus: iniciação, elevação e exaltação como no GOB-SP (corrige a data se estiver diferente)
        for ordem, campo, descricao in ((1, "iniciacao", "Iniciação"), (2, "elevacao", "Elevação"),
                                        (3, "exaltacao", "Exaltação")):
            if not l[campo]:
                continue
            grau = graus.get(["AM", "CM", "MM"][ordem - 1])
            if grau is None:
                continue
            quando = date.fromisoformat(l[campo])
            registro = HistoricoGrau.objects.filter(irmao=irmao, grau=grau).first()
            if registro is None:
                HistoricoGrau.objects.create(loja=loja, irmao=irmao, grau=grau, data=quando,
                                             observacao=f"{descricao} (GOB-SP)")
            elif registro.data != quando:
                registro.data = quando
                registro.save(update_fields=["data"])
        # o grau do GOB-SP manda (inclusive Mestre Instalado, que não tem data no quadro)
        if graus.get(l["grau"]) and irmao.grau_id != graus[l["grau"]].pk:
            irmao.grau = graus[l["grau"]]
            irmao.save(update_fields=["grau"])
    return resultado
