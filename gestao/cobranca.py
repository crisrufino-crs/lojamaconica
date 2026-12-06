"""Prancha de notificação para regularização de débitos (Art. 49 do Regulamento Geral da Federação - GOB).

O sistema encontra os Irmãos cotizantes do quadro com mensalidade em atraso há 3 meses ou mais, monta a Prancha
de cada um com o período e o valor em atraso e, só depois que o Tesoureiro autoriza, envia por e-mail
(individual, pessoal e confidencial) e guarda uma cópia numerada.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from email.utils import parseaddr

from django.conf import settings
import re
from html import escape

from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import EmailEnviado, Irmao, Lancamento, PranchaCobranca

MESES_ATRASO = 3
REENVIO_DIAS = 30  # quem recebeu Prancha há menos de 30 dias fica desmarcado (ainda está no prazo)
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


def meses_antes(dia, meses):
    ano, mes = divmod(dia.year * 12 + dia.month - 1 - meses, 12)
    mes += 1
    ultimo = [31, 29 if ano % 4 == 0 and (ano % 100 or ano % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mes - 1]
    return date(ano, mes, min(dia.day, ultimo))


def _mes(d):
    return f"{MESES[d.month - 1]}/{d.year}"


def _moeda(valor):
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def nome_da_loja(loja):
    """Nome sem o "A∴R∴L∴S∴" do começo (a carta já escreve "A∴ R∴ L∴ S∴ [NOME DA LOJA]")."""
    return re.sub(r"^\s*A\W*R\W*L\W*S\W*(?=\w)", "", loja.nome or "").strip() or loja.nome


def nome_simples(loja):
    """Nome para o remetente do e-mail, sem símbolos (alguns provedores, como o iCloud, recusam)."""
    texto = re.sub(r"[^\w\s'.\-ºª]", "", nome_da_loja(loja).replace("`", "'")).strip()
    texto = " ".join(p.title() if p.isupper() and len(p) > 2 else p for p in texto.split())
    return f"Loja {texto} nº {loja.numero}" if loja.numero else f"Loja {texto}"


def html_da_carta(texto):
    paragrafos = [escape(p).replace("\n", "<br>") for p in texto.strip().split("\n\n")]
    corpo = "".join(f'<p style="margin:0 0 14px">{p}</p>' for p in paragrafos)
    return ('<!doctype html><html lang="pt-BR"><body style="margin:0;background:#f4f4f4">'
            '<div style="max-width:680px;margin:0 auto;background:#ffffff;padding:32px 36px;'
            'font:15px/1.6 Georgia,\'Times New Roman\',serif;color:#1b2638">' + corpo + '</div></body></html>')


def data_extenso(d):
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _periodo(lancs):
    referencias = [l.competencia or l.vencimento for l in lancs]
    inicio, fim = min(referencias), max(referencias)
    periodo = _mes(inicio) if (inicio.year, inicio.month) == (fim.year, fim.month) else f"{_mes(inicio)} a {_mes(fim)}"
    return periodo + f" ({len(lancs)} {'lançamento' if len(lancs) == 1 else 'lançamentos'} em aberto)"


def inadimplentes(loja, hoje=None):
    """Irmãos que recebem a carta:
    - cotizantes do quadro com débito vencido há MESES_ATRASO meses ou mais (automático);
    - e os que o Tesoureiro marcou como inadimplentes, com o que estiver vencido ou com o período/valor informados.
    """
    hoje = hoje or timezone.localdate()
    limite = meses_antes(hoje, MESES_ATRASO)
    abertos = (Lancamento.objects.filter(loja=loja, tipo="R", status="aberto", irmao__isnull=False,
                                         vencimento__lt=hoje, irmao__situacao__in=Irmao.NO_QUADRO)
               .select_related("irmao").order_by("vencimento"))
    por_irmao = defaultdict(list)
    for lanc in abertos:
        por_irmao[lanc.irmao].append(lanc)
    for irmao in Irmao.objects.filter(loja=loja, inadimplente_marcado=True):
        por_irmao.setdefault(irmao, [])
    ultimas = {p["irmao"]: p["ultima"] for p in PranchaCobranca.objects.filter(loja=loja)
               .values("irmao").annotate(ultima=Max("enviada_em"))}
    lista = []
    for irmao, lancs in por_irmao.items():
        marcado = irmao.inadimplente_marcado
        if not marcado and (not irmao.cotizante or lancs[0].vencimento > limite):
            continue  # atraso menor que 3 meses (ou não paga nesta Loja) e não foi marcado
        if irmao.inadimplencia_valor is not None or not lancs:
            periodo = irmao.inadimplencia_periodo or (_periodo(lancs) if lancs else "a informar")
            total = irmao.inadimplencia_valor if irmao.inadimplencia_valor is not None else Decimal("0")
        else:
            periodo = irmao.inadimplencia_periodo or _periodo(lancs)
            total = sum((l.valor for l in lancs), Decimal("0"))
        ultima = ultimas.get(irmao.pk)
        recente = bool(ultima and (timezone.now() - ultima).days < REENVIO_DIAS)
        lista.append({"irmao": irmao, "lancamentos": lancs, "total": total, "periodo": periodo,
                      "desde": lancs[0].vencimento if lancs else None, "ultima": ultima, "recente": recente,
                      "marcado": marcado})
    return sorted(lista, key=lambda d: d["irmao"].nome)


def nome_tesoureiro(loja, usuario=None):
    """Quem assina: o Irmão com o cargo de Tesoureiro no quadro; senão quem autorizou o envio."""
    irmao = (Irmao.objects.filter(loja=loja, situacao__in=Irmao.NO_QUADRO, cargo__istartswith="tes")
             .order_by("nome").first())
    if irmao:
        return irmao.nome
    if usuario is not None:
        if getattr(usuario, "irmao", None):
            return usuario.irmao.nome
        return usuario.get_full_name() or usuario.username
    return "[NOME DO TESOUREIRO]"


def proximo_numero(loja, ano):
    ultimo = PranchaCobranca.objects.filter(loja=loja, ano=ano).aggregate(m=Max("numero"))["m"] or 0
    return ultimo + 1


CAMPOS = [  # o que o sistema preenche em cada carta
    ("[NOME DO IRMÃO]", "nome do Irmão que recebe a carta"),
    ("[PERÍODO]", "meses em atraso, ex.: julho/2026 a novembro/2026 (5 lançamentos em aberto)"),
    ("[VALOR]", "valor total do débito, ex.: R$ 750,00"),
    ("[NÚMERO DA PRANCHA]", "número dado no envio, ex.: 001/2026"),
    ("[NOME DA LOJA]", "nome da Loja"),
    ("[NÚMERO]", "número da Loja"),
    ("[ORIENTE]", "cidade do Oriente da Loja"),
    ("[DATA]", "data do envio por extenso, ex.: 6 de dezembro de 2026"),
    ("[NOME DO TESOUREIRO]", "Irmão com o cargo de Tesoureiro"),
]

TEXTO_PADRAO = """PRANCHA DE NOTIFICAÇÃO PARA REGULARIZAÇÃO DE DÉBITOS MAÇÔNICOS

À Glória do Grande Arquiteto do Universo
A∴ R∴ L∴ S∴ [NOME DA LOJA] – Nº [NÚMERO]
Jurisdicionada ao Grande Oriente do Brasil

Prancha nº: [NÚMERO DA PRANCHA]
Assunto: Regularização de obrigações financeiras
Caráter: Pessoal e confidencial

Ao Querido Ir∴ [NOME DO IRMÃO]

Prezado e Querido Irmão,

Receba nossas fraternais saudações.

A Tesouraria desta Augusta e Respeitável Loja Simbólica, no cumprimento de suas atribuições regimentais e em observância ao disposto no Art. 49 do Regulamento Geral da Federação, vem, por meio desta Prancha, cientificá-lo acerca da existência de pendências financeiras relativas às suas contribuições maçônicas.

Considerando que o referido dispositivo estabelece que o Obreiro cotizante em atraso de três meses deverá ser convidado, por Prancha do Tesoureiro, a saldar seus débitos no prazo de 30 (trinta) dias, solicitamos fraternalmente a regularização das seguintes pendências:

Período em atraso: [PERÍODO]
Valor total do débito: [VALOR]
Prazo para regularização: 30 (trinta) dias, contados do recebimento desta comunicação.

Compreendemos que circunstâncias adversas podem surgir ao longo da caminhada de cada Irmão. Nesse sentido, caso esteja enfrentando dificuldades de ordem pessoal, familiar, profissional ou financeira que impossibilitem o cumprimento de suas obrigações, solicitamos que entre em contato com esta Tesouraria, apresentando suas considerações, para que possam ser encaminhadas à apreciação da Loja, nos termos da legislação maçônica.

Cumpre esclarecer que, transcorrido o prazo estabelecido sem a regularização do débito, o Tesoureiro deverá cientificar a Loja, conforme determina o § 1º do Art. 49, podendo esta, diante de circunstâncias excepcionais, deliberar em Sessão de Finanças sobre a possibilidade de relevação da dívida.

Não havendo deliberação favorável ou pagamento na forma prevista na legislação, poderão ser adotadas as medidas administrativas estabelecidas nos §§ 3º e 4º do referido artigo, inclusive a suspensão dos direitos maçônicos e a comunicação aos órgãos competentes.

Ressaltamos que a presente comunicação não possui caráter punitivo, constituindo medida administrativa e preventiva, destinada a assegurar o cumprimento das disposições regulamentares, preservar a harmonia de nossa Oficina e proporcionar ao Irmão a oportunidade de regularizar sua situação.

Nossa intenção é preservar os vínculos de fraternidade que nos unem, pautando nossas ações pelos princípios da compreensão, da solidariedade, da responsabilidade e do respeito mútuo, valores fundamentais de nossa Sublime Ordem.

Certos de sua atenção e compreensão, permanecemos à disposição para os esclarecimentos necessários.

Receba nosso fraterno e Tríplice Abraço.

Or∴ de [ORIENTE], [DATA], E∴ V∴

Ir∴ [NOME DO TESOUREIRO]
Tesoureiro
A∴ R∴ L∴ S∴ [NOME DA LOJA] – Nº [NÚMERO]
"""


def texto_modelo(loja):
    return (loja.texto_carta_inadimplencia or "").strip() or TEXTO_PADRAO


def montar_texto(loja, item, numero, ano, tesoureiro, hoje=None):
    hoje = hoje or timezone.localdate()
    valores = {
        "[NÚMERO DA PRANCHA]": f"{numero:03d}/{ano}" if numero else f"____/{ano}",  # antes de [NÚMERO]
        "[NOME DO IRMÃO]": item["irmao"].nome, "[PERÍODO]": item["periodo"], "[VALOR]": _moeda(item["total"]),
        "[NOME DA LOJA]": nome_da_loja(loja), "[NÚMERO]": str(loja.numero or ""), "[ORIENTE]": loja.oriente or "__________________",
        "[DATA]": data_extenso(hoje), "[NOME DO TESOUREIRO]": tesoureiro,
    }
    texto = texto_modelo(loja)
    for campo, valor in valores.items():
        texto = texto.replace(campo, valor)
    return texto


def enviar(loja, itens, usuario=None, hoje=None):
    """Numera, envia por e-mail (um para cada Irmão) e guarda as Pranchas. Só chamar com autorização do Tesoureiro.

    Devolve {"enviadas": [PranchaCobranca], "sem_email": [nomes], "falhas": [nomes]}.
    """
    hoje = hoje or timezone.localdate()
    tesoureiro = nome_tesoureiro(loja, usuario)
    remetente = parseaddr(settings.DEFAULT_FROM_EMAIL)[1] or settings.DEFAULT_FROM_EMAIL
    nome_remetente = f"Tesouraria - {nome_simples(loja)}"
    resultado = {"enviadas": [], "sem_email": [], "falhas": []}
    conexao = get_connection()
    for item in itens:
        irmao = item["irmao"]
        email = (irmao.email or "").strip()
        if not email:
            resultado["sem_email"].append(irmao.nome)
            continue
        with transaction.atomic():
            numero = proximo_numero(loja, hoje.year)
            texto = montar_texto(loja, item, numero, hoje.year, tesoureiro, hoje)
            mensagem = EmailMultiAlternatives(
                subject=f"Prancha nº {numero:03d}/{hoje.year} - Tesouraria da {nome_simples(loja)}",
                body=texto, from_email=f'"{nome_remetente}" <{remetente}>', to=[email],
                reply_to=[loja.email] if loja.email else None)
            mensagem.attach_alternative(html_da_carta(texto), "text/html")
            try:
                ok = conexao.send_messages([mensagem])
            except Exception:  # serviço de e-mail fora do ar ou recusou: não numera nem grava
                ok = 0
            if not ok:
                resultado["falhas"].append(irmao.nome)
                transaction.set_rollback(True)
                continue
            prancha = PranchaCobranca.objects.create(
                loja=loja, numero=numero, ano=hoje.year, irmao=irmao, periodo=item["periodo"], valor=item["total"],
                email=email, texto=texto, autorizada_por=usuario)
            EmailEnviado.objects.create(loja=loja, assunto=mensagem.subject, corpo=texto, publico=f"Ir∴ {irmao.nome}",
                                        total=1, destinatarios=email, enviado_por=usuario)
            resultado["enviadas"].append(prancha)
    return resultado
