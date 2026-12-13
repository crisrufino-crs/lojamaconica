"""Formulário de Indicação de Candidato do GOB (págs. 1 e 2) e ficha de Sindicância (pág. 3).

- ler(): extrai os dados da proposta preenchida pelo candidato (o próprio .docx do GOB ou o PDF gerado dele);
- proposta_docx() / sindicancia_docx(): devolvem os formulários oficiais preenchidos, prontos para o SGS.

Os campos do .docx do GOB são "campos de formulário" do Word, sempre na mesma ordem; os quadrinhos Sim/Não são
caixas de seleção. Por isso a leitura e o preenchimento seguem a ordem do formulário oficial.
"""
import io
import re
import unicodedata
import zipfile
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "modelos_gob"
# imagens da ficha de sindicância que têm outro nome dentro da Indicação
MIDIA_COMPARTILHADA = {"word/media/image1.png": "word/media/image2.png", "word/media/image2.png": "word/media/image3.png"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
MAX_BYTES = 15 * 1024 * 1024

# (chave, rótulo) dos 64 campos de texto, na ordem do formulário (págs. 1 e 2)
CAMPOS = [
    ("loja", "Loja Maçônica"), ("loja_numero", "Nº da Loja"),
    ("nome", "Nome"), ("nascimento", "Nascimento"), ("naturalidade", "Naturalidade"), ("naturalidade_uf", "UF (naturalidade)"),
    ("nacionalidade", "Nacionalidade"), ("cpf", "CPF"), ("rg", "RG"), ("rg_orgao", "Órgão expedidor com UF"),
    ("telefone", "Telefone fixo"), ("celular", "Celular"), ("email", "E-mail"), ("instrucao", "Grau de instrução"),
    ("endereco", "Endereço"), ("numero", "Número"), ("bairro", "Bairro"), ("cidade", "Cidade"), ("uf", "UF"),
    ("cep", "CEP"), ("tipo_sanguineo", "Tipo sanguíneo"), ("pai", "Nome do pai"), ("mae", "Nome da mãe"),
    ("estado_civil", "Estado civil"), ("data_casamento", "Data de casamento"),
    ("esposa", "Nome da esposa"), ("esposa_nascimento", "Nascimento da esposa"),
    ("filho1", "Filho(a) 1"), ("filho1_nascimento", "Nascimento filho(a) 1"),
    ("filho2", "Filho(a) 2"), ("filho2_nascimento", "Nascimento filho(a) 2"),
    ("filho3", "Filho(a) 3"), ("filho3_nascimento", "Nascimento filho(a) 3"),
    ("filho4", "Filho(a) 4"), ("filho4_nascimento", "Nascimento filho(a) 4"),
    ("filho5", "Filho(a) 5"), ("filho5_nascimento", "Nascimento filho(a) 5"),
    ("profissao", "Profissão"), ("empregador", "Empregador"), ("emp_endereco", "Endereço do empregador"),
    ("emp_bairro", "Bairro (empregador)"), ("emp_cidade", "Cidade (empregador)"), ("emp_uf", "UF (empregador)"),
    ("emp_cep", "CEP (empregador)"), ("emp_telefone", "Telefone (empregador)"),
    ("data_pag1", "Data (pág. 1)"),
    ("nome_pag2", "Nome (pág. 2)"), ("renda", "Renda líquida mensal (R$)"), ("esposa_trabalha_onde", "Onde a esposa trabalha"),
    ("frequencia_porque", "Frequência: por quê?"), ("mora_familia_porque", "Não mora com a família: por quê?"),
    ("ref1_nome", "Referência 1 - nome"), ("ref1_telefone", "Referência 1 - telefone"),
    ("ref2_nome", "Referência 2 - nome"), ("ref2_telefone", "Referência 2 - telefone"),
    ("ref3_nome", "Referência 3 - nome"), ("ref3_telefone", "Referência 3 - telefone"),
    ("loja_anterior", "Loja a qual pretendia pertencer"), ("loja_anterior_cidade", "Cidade (proposta anterior)"),
    ("loja_anterior_uf", "UF (proposta anterior)"),
    ("opiniao_maconaria", "Opinião sobre a Maçonaria"), ("espera_maconaria", "O que espera da Maçonaria"),
    ("opiniao_familia", "Opinião sobre a família no contexto social"), ("data_pag2", "Data (pág. 2)"),
]
# (chave, pergunta, opção 1, opção 2) dos 21 pares de quadrinhos, na ordem do formulário
QUADROS = [
    ("autoriza_sindicancia", "Autoriza sindicâncias sobre sua vida?", "Sim", "Não"),
    ("nao_pratica_contraria", "Não pertence a instituição contrária aos princípios da Maçonaria?", "Sim", "Não"),
    ("nao_inquerito", "Não responde a inquérito administrativo (se funcionário público)?", "Sim", "Não"),
    ("servico_militar", "Está quite com o serviço militar (exceto maiores de 45 anos)?", "Sim", "Não"),
    ("lgpd", "De acordo com a Política de Privacidade do GOB (LGPD)?", "Sim", "Não"),
    ("esposa_trabalha", "A esposa trabalha?", "Sim", "Não"),
    ("informado_horario", "Foi informado do horário e frequência das reuniões?", "Sim", "Não"),
    ("pode_frequentar", "Poderá frequentar com assiduidade?", "Sim", "Não"),
    ("informado_financeiro", "Foi informado dos compromissos financeiros?", "Sim", "Não"),
    ("condicoes_financeiras", "Tem condições de assumir os compromissos financeiros?", "Sim", "Não"),
    ("ser_supremo", "Acredita em um Ser Supremo?", "Sim", "Não"),
    ("religiao", "Professa alguma religião?", "Sim", "Não"),
    ("entidade", "Participa de entidade cultural, religiosa, filantrópica etc.?", "Sim", "Não"),
    ("mora_familia", "Mora com sua família?", "Sim", "Não"),
    ("ref1_macom", "Referência 1 é maçom?", "Sim", "Não"),
    ("ref2_macom", "Referência 2 é maçom?", "Sim", "Não"),
    ("ref3_macom", "Referência 3 é maçom?", "Sim", "Não"),
    ("proposta_anterior", "Já preencheu proposta de admissão antes?", "Sim", "Não"),
    ("esposa_acordo", "A esposa está de acordo com o ingresso?", "Sim", "Não"),
    ("familia_resultado", "Resultado da conversa em família", "Positivo", "Negativo"),
    ("compromete_principios", "Compromete-se a observar os princípios da Ordem?", "Sim", "Não"),
]
GRUPOS = [  # para a tela de conferência
    ("Dados do candidato", ["loja", "loja_numero", "nome", "nascimento", "naturalidade", "naturalidade_uf", "nacionalidade",
                            "cpf", "rg", "rg_orgao", "telefone", "celular", "email", "instrucao", "tipo_sanguineo"]),
    ("Endereço", ["endereco", "numero", "bairro", "cidade", "uf", "cep"]),
    ("Família", ["pai", "mae", "estado_civil", "data_casamento", "esposa", "esposa_nascimento",
                 "filho1", "filho1_nascimento", "filho2", "filho2_nascimento", "filho3", "filho3_nascimento",
                 "filho4", "filho4_nascimento", "filho5", "filho5_nascimento"]),
    ("Profissão", ["profissao", "empregador", "emp_endereco", "emp_bairro", "emp_cidade", "emp_uf", "emp_cep",
                   "emp_telefone", "renda", "esposa_trabalha_onde"]),
    ("Informações do candidato", ["frequencia_porque", "mora_familia_porque", "ref1_nome", "ref1_telefone",
                                  "ref2_nome", "ref2_telefone", "ref3_nome", "ref3_telefone", "loja_anterior",
                                  "loja_anterior_cidade", "loja_anterior_uf", "opiniao_maconaria", "espera_maconaria",
                                  "opiniao_familia", "data_pag1", "data_pag2"]),
]
LONGOS = {"opiniao_maconaria", "espera_maconaria", "opiniao_familia"}
ROTULO = dict(CAMPOS)


class ErroFormulario(Exception):
    pass


# ---------- .docx: percorre os campos de texto e os quadrinhos na ordem do documento ----------
def _abrir(caminho_ou_bytes):
    from lxml import etree
    dados = caminho_ou_bytes if isinstance(caminho_ou_bytes, bytes) else Path(caminho_ou_bytes).read_bytes()
    arq = zipfile.ZipFile(io.BytesIO(dados))
    return arq, etree.fromstring(arq.read("word/document.xml"))


def _campos_texto(raiz):
    """Lista de listas de <w:t> do resultado de cada campo FORMTEXT, na ordem."""
    campos, atual, dentro = [], None, False
    for el in raiz.iter():
        if el.tag == W + "fldChar":
            tipo = el.get(W + "fldCharType")
            if tipo == "begin":
                ff = el.find(W + "ffData")
                atual = {"texto": ff is not None and ff.find(W + "textInput") is not None, "ts": [], "runs": []}
                dentro = False
            elif tipo == "separate" and atual is not None:
                dentro = True
            elif tipo == "end" and atual is not None:
                if atual["texto"]:
                    campos.append(atual)
                atual, dentro = None, False
        elif dentro and atual is not None:
            if el.tag == W + "r":
                atual["runs"].append(el)
            elif el.tag == W + "t":
                atual["ts"].append(el)
    return campos


def _quadros(raiz):
    """[(elemento w14:checked, <w:t> que mostra ☐/☒)] na ordem."""
    lista = []
    for sdt in raiz.iter(W + "sdt"):
        caixa = sdt.find(f"{W}sdtPr/{W14}checkbox")
        if caixa is None:
            continue
        marcado = caixa.find(W14 + "checked")
        texto = next(iter(sdt.find(W + "sdtContent").iter(W + "t")), None)
        lista.append((marcado, texto))
    return lista


def _limpo(texto):
    return re.sub(r"\s+", " ", (texto or "").replace(" ", " ").replace(" ", " ")).strip()


def ler_docx(dados):
    _, raiz = _abrir(dados)
    textos = _campos_texto(raiz)
    if len(textos) < len(CAMPOS):
        raise ErroFormulario("Este Word não é o Formulário de Indicação de Candidato do GOB (págs. 1 e 2).")
    resultado = {chave: _limpo("".join(t.text or "" for t in textos[i]["ts"])) for i, (chave, _) in enumerate(CAMPOS)}
    caixas = _quadros(raiz)
    for i, (chave, _, um, dois) in enumerate(QUADROS):
        if 2 * i + 1 >= len(caixas):
            break
        sim = caixas[2 * i][0] is not None and caixas[2 * i][0].get(W14 + "val") in ("1", "true")
        nao = caixas[2 * i + 1][0] is not None and caixas[2 * i + 1][0].get(W14 + "val") in ("1", "true")
        resultado[chave] = um if sim and not nao else dois if nao and not sim else ""
    return resultado


# ---------- PDF: texto do formulário impresso em PDF a partir do Word ----------
MARCADO = "☒☑■✓✔✗✘Xx"


def _sem_acento(t):
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()


# rótulos do formulário, na ordem, para recortar o texto do PDF (um por campo de CAMPOS)
ROTULOS_PDF = [
    r"Loja Ma[çc][ôo]nica:", r"N[ºo°]\s*:", r"Nome:", r"Nasc\. em:", r"Naturalidade:", r"UF:", r"Nacionalidade:",
    r"CPF:", r"RG:", r"[ÓO]rg[ãa]o Expedidor com UF:", r"Telefone Fixo:", r"Celular:", r"e-mail:",
    r"Grau de Instru[çc][ãa]o:", r"Endere[çc]o:", r"N\.", r"Bairro:", r"Cidade:", r"UF:", r"CEP:",
    r"Tipo Sangu[íi]neo:", r"Nome do Pai:", r"Nome da M[ãa]e:", r"Estado Civil:", r"Data de casamento:",
    r"Nome da Esposa:", r"Nasc\. em:", r"Nome do Filho\(a\):", r"Nasc\. em:", r"Nome do Filho\(a\):", r"Nasc\. em:",
    r"Nome do Filho\(a\):", r"Nasc\. em:", r"Nome do Filho\(a\):", r"Nasc\. em:", r"Nome do Filho\(a\):", r"Nasc\. em:",
    r"Profiss[ãa]o:", r"Empregador:", r"Endere[çc]o:", r"Bairro:", r"Cidade:", r"UF:", r"CEP:", r"Telefone:",
    r"Data:", r"Nome:", r"Qual a renda l[íi]quida mensal do candidato\?\s*R\$", r"Onde\?", r"Por qu[êe]\?",
    r"Em caso negativo, por qu[êe]\?", r"Nome:", r"Telefone:", r"Nome:", r"Telefone:", r"Nome:", r"Telefone:",
    r"Loja a qual pretendia pertencer:", r"Cidade:", r"UF:", r"Qual a sua opini[ãa]o sobre a Ma[çc]onaria:",
    r"O que voc[êe] espera da Ma[çc]onaria:", r"Qual a sua opini[ãa]o sobre a fam[íi]lia no contexto social\?", r"Data:",
]
# textos que aparecem entre os campos e não fazem parte dos valores
_RUIDO = re.compile(
    r"(Autoriza que os membros.*|Declara .*|Declaro .*|Formul[áa]rio de.*|\(Art\. .*|•.*|.*\?\s*$|"
    r"de-privacidade.*|.*LGPD.*|.*armazenamento e tratamento.*|.*certid[õo]es negativas.*|.*n[íi]vel nacional.*|Assinatura do Candidato|DOCUMENTOS EXIGIDOS.*|INFORMA[ÇC][ÕO]ES DO CANDIDATO|"
    r"A esposa trabalha\?.*|Foi informado.*|Poder[áa] frequentar.*|Est[áa] em condi[çc][õo]es.*|Acredita em.*|"
    r"Professa alguma.*|Participa de alguma.*|O candidato mora.*|Refer[êe]ncias Pessoais:?|Ma[çc]om:.*|"
    r"J[áa] preencheu.*|Se casado.*|O seu desejo.*|Compromete-se.*|Revis[ãa]o:.*|P[áa]gina \d+ de \d+|"
    r"GRANDE ORIENTE DO BRASIL|Indica[çc][ãa]o de Candidato|DADOS DO CANDIDATO|[☐☒☑■]\s*(Sim|N[ãa]o|SIM|N[ÃA]O|Positivo|Negativo))",
    re.IGNORECASE)


def _quadros_pdf(texto):
    """Lê '☒ Sim ☐ Não' na ordem. Devolve a lista de respostas (opção marcada ou '')."""
    respostas = []
    for m in re.finditer(r"([☐☒☑■])\s*(Sim|SIM|Positivo)\s*([☐☒☑■])\s*(N[ãa]o|N[ÃA]O|Negativo)", texto):
        um, dois = m.group(1) != "☐", m.group(3) != "☐"
        respostas.append(m.group(2).title() if um and not dois else
                         ("Negativo" if m.group(4) == "Negativo" else "Não") if dois and not um else "")
    return respostas


def ler_pdf(dados):
    try:
        from pypdf import PdfReader
        texto = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(dados)).pages)
    except Exception as erro:
        raise ErroFormulario(f"Não consegui ler este PDF ({erro.__class__.__name__}).") from erro
    if len(re.sub(r"\s", "", texto)) < 200 or not re.search(r"Nome do Pai", texto, re.I):
        raise ErroFormulario("Este PDF parece ser uma foto ou digitalização (sem texto). Envie o arquivo Word (.docx) "
                             "preenchido pelo candidato ou um PDF gerado direto do Word.")
    plano = texto.replace(" ", " ").replace(" ", " ")
    resultado, pos = {}, 0
    achados = []
    for rotulo in ROTULOS_PDF:
        m = re.compile(rotulo, re.IGNORECASE).search(plano, pos)
        if not m:
            achados.append(None)
            continue
        achados.append(m)
        pos = m.end()
    for i, (chave, _) in enumerate(CAMPOS):
        m = achados[i]
        if m is None:
            resultado[chave] = ""
            continue
        fim = next((a.start() for a in achados[i + 1:] if a is not None), len(plano))
        linhas = []
        for linha in plano[m.end():fim].split("\n"):
            if _RUIDO.fullmatch(linha.strip()):
                continue
            linha = _RUIDO.sub(" ", linha).strip()
            if linha and not linha.endswith("?"):
                linhas.append(linha)
        valor = _limpo(" ".join(linhas))
        if chave.startswith("data") or chave.endswith("nascimento"):
            data = re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", valor)
            valor = data.group(0) if data else valor[:20]
        resultado[chave] = valor
    respostas = _quadros_pdf(plano)
    for i, (chave, *_r) in enumerate(QUADROS):
        resultado[chave] = respostas[i] if i < len(respostas) else ""
    return resultado


def ler(arquivo):
    """Lê a proposta enviada (.docx do GOB ou PDF gerado dele)."""
    if arquivo.size > MAX_BYTES:
        raise ErroFormulario("O arquivo passa de 15 MB.")
    dados = arquivo.read()
    if dados[:2] == b"PK":
        try:
            return ler_docx(dados)
        except zipfile.BadZipFile as erro:
            raise ErroFormulario("Arquivo Word inválido.") from erro
    if dados[:5] == b"%PDF-":
        return ler_pdf(dados)
    raise ErroFormulario("Envie a proposta em PDF ou no Word (.docx) do Formulário de Indicação do GOB.")


# ---------- preenchimento dos formulários oficiais ----------
def _por_texto(campo, valor):
    ts = campo["ts"]
    if not ts:
        if not campo["runs"]:
            return
        from lxml import etree
        t = etree.SubElement(campo["runs"][0], W + "t")
        ts = [t]
    ts[0].text = valor or " " * 5
    ts[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for t in ts[1:]:
        t.text = ""


def _marcar(caixa, sim):
    marcado, texto = caixa
    if marcado is not None:
        marcado.set(W14 + "val", "1" if sim else "0")
    if texto is not None:
        texto.text = "☒" if sim else "☐"


def _modelo(modelos, qual):
    """Bytes do modelo do GOB: o enviado pela Loja (Secretaria › Iniciação) ou o que vem com o sistema."""
    if modelos and modelos.get(qual):
        return modelos[qual]
    arquivo = PASTA / ("indicacao_pag1e2.docx" if qual == "indicacao" else "sindicancia_pag3.docx")
    if arquivo.exists():
        return arquivo.read_bytes()
    raise ErroFormulario("Os modelos do GOB ainda não foram enviados. Em Secretaria › Iniciação, envie os arquivos "
                         "Word do GOB (Indicação de Candidato págs. 1 e 2 e Sindicância pág. 3).")


def tipo_de_modelo(dados):
    """Diz se um .docx é o modelo de Indicação (págs. 1 e 2) ou de Sindicância (pág. 3), pelos campos que tem."""
    try:
        _, raiz = _abrir(dados)
    except Exception:
        return None
    n = len(_campos_texto(raiz))
    if n >= len(CAMPOS):
        return "indicacao"
    if 3 <= n < len(CAMPOS):
        return "sindicancia"
    return None


def _salvar(arq, raiz, base=None):
    from lxml import etree
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for item in arq.infolist():
            conteudo = arq.read(item.filename)
            if item.filename == "word/document.xml":
                conteudo = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif not conteudo and not item.filename.endswith("/"):
                # a ficha de sindicância guarda vazias as partes iguais às da Indicação (timbre, selo, estilos)
                with zipfile.ZipFile(io.BytesIO(base or _modelo(None, "indicacao"))) as z_base:
                    conteudo = z_base.read(MIDIA_COMPARTILHADA.get(item.filename, item.filename))
            z.writestr(item, conteudo)
    return saida.getvalue()


def proposta_docx(dados, modelos=None):
    arq, raiz = _abrir(_modelo(modelos, "indicacao"))
    for (chave, _), campo in zip(CAMPOS, _campos_texto(raiz)):
        _por_texto(campo, dados.get(chave, ""))
    caixas = _quadros(raiz)
    for i, (chave, _, um, dois) in enumerate(QUADROS):
        if 2 * i + 1 < len(caixas):
            _marcar(caixas[2 * i], dados.get(chave) == um)
            _marcar(caixas[2 * i + 1], dados.get(chave) == dois)
    return _salvar(arq, raiz)


def sindicancia_docx(dados, modelos=None):
    """Ficha de sindicância (pág. 3) com Loja, Nº e nome do candidato; o resto é do sindicante."""
    arq, raiz = _abrir(_modelo(modelos, "sindicancia"))
    campos = _campos_texto(raiz)
    for campo, valor in zip(campos, [dados.get("loja", ""), dados.get("loja_numero", ""), dados.get("nome", "")]):
        _por_texto(campo, valor)
    return _salvar(arq, raiz, base=(modelos or {}).get("indicacao"))


def nome_arquivo(texto):
    base = unicodedata.normalize("NFKD", texto or "candidato").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9 ._-]", "", base).strip()[:60] or "candidato"


def pacote_sgs(dados, sindicantes=3, modelos=None):
    """ZIP com a proposta preenchida (págs. 1 e 2) e as fichas de sindicância (pág. 3), uma por sindicante."""
    nome = nome_arquivo(dados.get("nome"))
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"1 - Indicacao de Candidato (pag 1 e 2) - {nome}.docx", proposta_docx(dados, modelos))
        ficha = sindicancia_docx(dados, modelos)
        for n in range(1, sindicantes + 1):
            z.writestr(f"{n + 1} - Sindicancia {n} (pag 3) - {nome}.docx", ficha)
    return saida.getvalue()
