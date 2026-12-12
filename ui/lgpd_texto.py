"""Texto do aviso de LGPD mostrado antes do envio à API de visão."""


def texto_lgpd(provedor: str = "") -> str:
    """O aviso cita o provedor que de fato vai receber a ficha."""

    if provedor == "gemini":
        destino = "a **API externa do Google Gemini** (Google AI Studio)"
        negativo = "o Google Gemini"
    elif provedor == "anthropic":
        destino = "a **API externa da Anthropic**"
        negativo = "a Anthropic"
    else:
        destino = "uma **API externa** (Google Gemini ou Anthropic)"
        negativo = "essas APIs"
    return f"""
**Aviso de proteção de dados (LGPD)**

A ficha de remoção contém dados pessoais e pode conter dado de saúde: nome do paciente,
idade, unidades, horários, hodômetro e anotações da equipe.

A leitura automática envia o documento para {destino}.
O conteúdo sai deste computador ou servidor e é processado por um
terceiro. Só continue se a empresa tiver base legal para esse envio.

O modo demonstração, o carregamento dos exemplos e a digitação manual **não enviam**
a ficha para {negativo}.

As chaves de API ficam só em variável de ambiente. Elas não são gravadas no banco nem
no config.json. Os PDFs e as imagens salvos são apagados depois do prazo de retenção.
O relatório da auditoria permanece, porque é o registro operacional do faturamento.

Não copie dados de paciente para e-mail, mensagem ou planilha solta.
""".strip()


TEXTO_LGPD = texto_lgpd("")
