"""Roteiros da Secretaria: Iniciação, Elevação e Exaltação.

São os passos administrativos de cada cerimônia (proposta, sindicância, escrutínio, documentos, taxas,
sessão, comunicação ao GOB…). Cada Loja pode reescrever o texto do seu jeito. O conteúdo ritualístico
não fica aqui: ele segue os rituais oficiais do Grande Oriente do Brasil.

Formato do texto: uma linha "## Título" abre uma etapa; as linhas "- ..." abaixo dela são os itens.
O mapa (organograma) de cada cerimônia é desenhado a partir dessas etapas.
"""
import re

TIPOS = {
    "iniciacao": {"titulo": "Iniciação", "campo": "roteiro_iniciacao", "mapa": True,
                  "resumo": "do candidato proposto até o Aprendiz registrado no GOB"},
    "elevacao": {"titulo": "Elevação", "campo": "roteiro_elevacao", "mapa": True,
                 "resumo": "do Aprendiz ao Companheiro"},
    "exaltacao": {"titulo": "Exaltação", "campo": "roteiro_exaltacao", "mapa": True,
                  "resumo": "do Companheiro ao Mestre"},
}

PADRAO = {
    "iniciacao": """## 1. Proposta do candidato
- Um Mestre Maçom do quadro (padrinho) apresenta a proposta de admissão, com os dados do candidato.
- O Venerável Mestre recebe a proposta e a encaminha à Secretaria.
- A Secretaria abre a pasta do candidato e registra a data.

## 2. Leitura em sessão
- A proposta é lida em sessão, conforme o Regulamento.
- O Venerável Mestre nomeia os sindicantes, sem divulgar os nomes ao candidato.

## 3. Sindicância
- Os sindicantes visitam o candidato e a família e verificam referências.
- Cada sindicante entrega o parecer por escrito, no prazo definido pela Loja.
- A Secretaria junta os pareceres à pasta do candidato.

## 4. Escrutínio
- Os pareceres são lidos em sessão.
- A Loja vota o ingresso em escrutínio secreto, conforme a legislação do GOB.
- A Secretaria registra o resultado em ata.

## 5. Documentos e taxas
- Receber do candidato os documentos pessoais, as certidões e as fotos exigidos pelo GOB.
- Preencher a ficha cadastral e os formulários do GOB.
- A Tesouraria lança e recebe a joia e as taxas de iniciação.

## 6. Comunicação ao GOB
- Enviar ao Grande Oriente o processo do candidato aprovado, pelo sistema oficial.
- Aguardar a autorização/placet para a iniciação.

## 7. Preparação da sessão
- Marcar a data da Sessão Magna de Iniciação na Agenda do sistema.
- Convocar os Irmãos e confirmar os oficiais de cada cargo.
- Combinar com o padrinho a chegada e o acompanhamento do candidato.

## 8. Sessão Magna de Iniciação
- Realizar a cerimônia conforme o Ritual oficial do Rito adotado pela Loja.
- Registrar a sessão em ata e lançar a presença no sistema.

## 9. Registro do novo Aprendiz
- Cadastrar o Irmão no sistema (Secretaria › Irmãos) e lançar a Iniciação no Controle de graus.
- Comunicar a iniciação ao GOB para emissão do CIM e da documentação.
- Lançar as mensalidades do novo Irmão na Tesouraria.

## 10. Instrução
- Designar o Irmão responsável pela instrução do Aprendiz.
- Acompanhar a frequência e as instruções até a Elevação.
""",
    "elevacao": """## 1. Requisitos cumpridos (RGF, art. 35)
- Tempo mínimo: 12 meses frequentando Lojas do GOB.
- Frequência de pelo menos 50% das sessões ordinárias da própria Loja.
- Sessões de instrução do grau concluídas (o artigo não fixa número).
- Redução do interstício só com autorização do Grão-Mestre Geral (Constituição do GOB, art. 77, XIV).

## 2. Pedido do instrutor
- O responsável pela instrução maçônica do Aprendiz pede o exame do obreiro.

## 3. Trabalho escrito
- O Aprendiz apresenta trabalho escrito sobre a doutrina do grau.
- A Comissão de Admissão e Graus analisa o trabalho.

## 4. Exame em Loja
- A Loja aplica o questionário sobre o grau e faz as arguições orais.

## 5. Votação
- O obreiro cobre o Templo e a Loja vota em sessão de Companheiro.
- Aprovado pela maioria dos presentes: segue para a cerimônia.
- Reprovado: novo pedido só após 2 meses e mais de 3 sessões de instrução.

## 6. Cerimônia em Sessão Magna
- Marcar a data na Agenda, em outra sessão, e convocar os Irmãos (RGF, art. 37).
- Realizar a cerimônia conforme o Ritual oficial do Rito adotado pela Loja.
- A Loja pode conferir o grau a Maçom de outra Loja do mesmo Rito, se esta pedir (art. 39).

## 7. Comunicação e registro
- Enviar ao Grande Oriente o Comunicado de Colação de Grau, assinado pelo Venerável Mestre e pelo Secretário, com CIM (não precisa de Placet).
- Lançar a Elevação em Secretaria › Controle de graus (o grau do Irmão é atualizado sozinho).
- Registrar a sessão em ata.
""",
    "exaltacao": """## 1. Requisitos cumpridos (RGF, art. 36)
- Tempo mínimo: 6 meses frequentando Lojas do GOB.
- Frequência de pelo menos 50% das sessões ordinárias da própria Loja.
- No mínimo 4 sessões de instrução do grau (cada Loja faz pelo menos 2 sessões de instrução de Mestre por ano, art. 38).
- Redução do interstício só com autorização do Grão-Mestre Geral (Constituição do GOB, art. 77, XIV).

## 2. Pedido do instrutor
- O responsável pela instrução maçônica do Companheiro pede o exame do obreiro.

## 3. Trabalho escrito
- O Companheiro apresenta trabalho escrito sobre a doutrina do grau.
- A Comissão de Admissão e Graus analisa o trabalho.

## 4. Exame em Loja
- A Loja aplica o questionário sobre o grau e faz as arguições orais.

## 5. Votação
- O obreiro cobre o Templo e a Loja vota em sessão de Mestre.
- Aprovado pela maioria dos presentes: segue para a cerimônia.
- Reprovado: novo pedido só após 2 meses e mais de 3 sessões de instrução.

## 6. Cerimônia em Sessão Magna
- Marcar a data na Agenda, em outra sessão, e convocar os Irmãos (RGF, art. 37).
- Realizar a cerimônia conforme o Ritual oficial do Rito adotado pela Loja.
- A Loja pode conferir o grau a Maçom de outra Loja do mesmo Rito, se esta pedir (art. 39).

## 7. Comunicação e registro
- Enviar ao Grande Oriente o Comunicado de Colação de Grau, assinado pelo Venerável Mestre e pelo Secretário, com CIM (não precisa de Placet).
- Lançar a Exaltação em Secretaria › Controle de graus (o grau do Irmão é atualizado sozinho).
- Registrar a sessão em ata.
""",
}


def texto(loja, tipo):
    return (getattr(loja, TIPOS[tipo]["campo"]) or "").strip() or PADRAO[tipo]


def etapas(conteudo):
    """'## 1. Título' + '- itens' -> [{"numero": "1", "titulo": "...", "itens": [...]}]. Texto solto vira item."""
    lista = []
    for linha in conteudo.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        if linha.startswith("#"):
            titulo = linha.lstrip("#").strip()
            achou = re.match(r"^(\d+)[.)]\s*(.+)$", titulo)
            lista.append({"numero": achou.group(1) if achou else "", "titulo": achou.group(2) if achou else titulo,
                          "itens": []})
        else:
            if not lista:
                lista.append({"numero": "", "titulo": "", "itens": []})
            lista[-1]["itens"].append(re.sub(r"^[-*•]\s*", "", linha))
    return lista
