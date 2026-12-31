"""Gera a base SINTÉTICA de treino do classificador (dados de demonstração, não são chamados reais).

Cada categoria combina aberturas, problemas e detalhes escritos à mão. A semente é fixa, então
`python -m app.ml.dataset` sempre gera o mesmo CSV em data/demo/tickets_train.csv.

A avaliação usa outro arquivo, data/demo/tickets_eval.csv, escrito à mão com frases diferentes
das usadas aqui. Ver docs/model_report.md para a forma como esse conjunto foi usado.
"""

import csv
import random
from pathlib import Path

TRAIN_PATH = Path(__file__).resolve().parents[2] / "data" / "demo" / "tickets_train.csv"

OPENINGS = [
    "", "Olá,", "Bom dia,", "Boa tarde,", "Boa noite,", "Oi, tudo bem?", "Prezados,", "Preciso de ajuda.",
    "Pessoal,", "Por favor,",
]

PROBLEMS: dict[str, list[str]] = {
    "billing": [
        "a fatura deste mês veio com valor maior que o contratado",
        "fui cobrado duas vezes no cartão",
        "paguei o boleto e o sistema ainda mostra a conta em aberto",
        "quero a segunda via do boleto",
        "não recebi a nota fiscal do último pagamento",
        "apareceu uma taxa que eu não reconheço na minha fatura",
        "o débito automático não foi feito e agora tem juros",
        "preciso mudar a data de vencimento da fatura",
        "quero parcelar a fatura em atraso",
        "o valor do reajuste não foi informado",
        "pedi reembolso e o dinheiro não voltou",
        "o pix que fiz não foi reconhecido no pagamento",
        "a mensalidade veio duplicada e quero o estorno",
        "preciso da nota fiscal com os dados da empresa",
        "quero receber a cobrança por e-mail",
        "o pagamento no cartão ficou como pendente",
        "cobraram multa por atraso mas paguei em dia",
        "não entendi os valores cobrados neste mês",
        "o desconto combinado não apareceu no boleto",
        "a cobrança continua vindo depois do pagamento",
    ],
    "technical": [
        "a internet está caindo várias vezes por dia",
        "o sistema mostra erro 500 quando salvo um pedido",
        "o aplicativo fecha sozinho ao abrir o relatório",
        "a conexão está muito lenta desde ontem",
        "o roteador fica com a luz vermelha piscando",
        "a integração com a API parou de responder",
        "não consigo enviar arquivos, dá erro de timeout",
        "o site está fora do ar para todos aqui da empresa",
        "a impressora fiscal não comunica com o sistema",
        "depois da atualização o painel não carrega os gráficos",
        "o e-mail corporativo não está sincronizando",
        "a sincronização do estoque está travada",
        "o modem reinicia sozinho e o wi-fi some",
        "a velocidade da internet está bem abaixo do contratado",
        "o aplicativo trava no celular durante o carregamento",
        "nenhuma máquina do escritório abre o sistema",
        "aparece tela branca quando tento exportar o arquivo",
        "o certificado do site dá erro no navegador",
        "a impressão de etiquetas parou depois da atualização",
        "o webhook parou de enviar as notificações",
        "o relatório não gera e mostra mensagem de falha",
    ],
    "account": [
        "não consigo fazer login na minha conta",
        "esqueci a senha e o e-mail de recuperação não chega",
        "minha conta foi bloqueada depois de várias tentativas",
        "preciso trocar o e-mail cadastrado",
        "quero adicionar um novo usuário para minha equipe",
        "o código de verificação em duas etapas não chega no celular",
        "preciso remover o acesso de um funcionário que saiu",
        "quero alterar o titular da conta",
        "minha sessão expira a cada poucos minutos",
        "aparece que meu usuário não tem permissão para acessar o módulo",
        "digito a senha correta e o sistema diz que está errada",
        "quero cadastrar outra pessoa da equipe para usar a conta",
        "o sistema desconecta minha sessão o tempo todo",
        "recebi aviso de acesso suspeito na minha conta",
        "perdi o celular com o autenticador de dois fatores",
        "quero mudar o nome do responsável pelo cadastro",
        "meu acesso foi suspenso sem aviso",
        "o link de redefinição de senha expirou",
        "preciso dar acesso de administrador a um colega",
    ],
    "cancellation": [
        "quero cancelar o meu contrato",
        "gostaria de encerrar a assinatura no fim do mês",
        "como faço para cancelar o plano sem multa",
        "não quero mais o serviço, por favor cancelem",
        "solicito o cancelamento e a devolução proporcional",
        "vou mudar de cidade e preciso encerrar o contrato",
        "quero desistir da compra dentro do prazo de sete dias",
        "por favor não renovem a assinatura anual",
        "vamos descontinuar o uso do sistema",
        "desejo encerrar definitivamente a minha conta",
        "decidimos parar de usar o serviço e encerrar o contrato",
        "quero rescindir o contrato e saber o valor da multa",
        "a empresa vai fechar e precisamos cancelar tudo",
        "mudei para fora da área atendida e quero encerrar",
        "quero parar de ser cobrado e sair do plano",
    ],
    "sales": [
        "quero saber o preço do plano empresarial",
        "vocês têm desconto para pagamento anual",
        "gostaria de contratar mais licenças",
        "quero fazer upgrade do meu plano",
        "preciso de uma proposta comercial para cinquenta usuários",
        "vocês atendem a minha região",
        "quais são as diferenças entre os planos",
        "quero agendar uma demonstração do sistema",
        "existe período de teste gratuito",
        "gostaria de contratar o serviço de implantação",
        "queremos ampliar o contrato para outras filiais",
        "quanto custa o módulo adicional de relatórios",
        "tenho interesse em ser revendedor",
        "vocês fazem preço especial para instituições",
        "quero testar o produto antes de assinar",
        "preciso de um orçamento com treinamento da equipe",
        "quero contratar mais espaço de armazenamento",
    ],
    "complaint": [
        "estou muito insatisfeito com o atendimento",
        "já abri três chamados e ninguém resolveu",
        "o atendente foi grosseiro comigo",
        "prometeram retorno em 24 horas e ninguém ligou",
        "o técnico não apareceu na visita agendada",
        "é um absurdo esperar uma semana por uma resposta",
        "vou registrar reclamação no Procon se não resolverem",
        "a qualidade do serviço piorou muito",
        "fui mal atendido na loja",
        "estou pagando por um serviço que não recebo",
        "o atendimento de vocês é péssimo",
        "nunca fui tão mal tratado por uma empresa",
        "já expliquei o mesmo problema para vários atendentes",
        "desligaram a ligação no meio do atendimento",
        "vou reclamar no Reclame Aqui",
        "estou decepcionado com a empresa",
        "fui ignorado depois de abrir o chamado",
        "quero falar com o gerente sobre o descaso",
    ],
}

DETAILS: dict[str, list[str]] = {
    "billing": [
        "Segue o número do pedido para conferência.", "Preciso disso resolvido antes do vencimento.",
        "Podem verificar o meu histórico de pagamentos?", "O comprovante está em anexo.", "",
    ],
    "technical": [
        "Já reiniciei tudo e continua igual.", "Isso está parando a nossa operação.",
        "O problema começou depois das 14h.", "Testei em outro computador e acontece o mesmo.", "",
    ],
    "account": [
        "Meu usuário é o mesmo de sempre.", "Preciso acessar ainda hoje.", "Já tentei pelo aplicativo também.", "",
    ],
    "cancellation": [
        "Quero saber se existe multa.", "Aguardo o protocolo do cancelamento.",
        "Por favor confirmem por e-mail.", "",
    ],
    "sales": [
        "Somos uma empresa de 20 funcionários.", "Aguardo o contato de um consultor.",
        "Podem enviar por e-mail?", "",
    ],
    "complaint": [
        "Quero falar com um supervisor.", "Espero uma solução definitiva.",
        "Isso é inaceitável.", "",
    ],
}


def generate(per_category: int = 260, seed: int = 42) -> list[tuple[str, str]]:
    rng = random.Random(seed)
    rows: list[tuple[str, str]] = []
    for category, problems in PROBLEMS.items():
        seen: set[str] = set()
        attempts = 0
        while len(seen) < per_category and attempts < per_category * 50:
            attempts += 1
            parts = (rng.choice(OPENINGS), rng.choice(problems), rng.choice(DETAILS[category]))
            text = " ".join(part for part in parts if part)
            text = text[0].upper() + text[1:]
            if text not in seen:
                seen.add(text)
                rows.append((text, category))
    rng.shuffle(rows)
    return rows


def main() -> None:
    rows = generate()
    TRAIN_PATH.parent.mkdir(parents=True, exist_ok=True)
    with TRAIN_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["text", "category"])
        writer.writerows(rows)
    print(f"{len(rows)} exemplos sintéticos gravados em {TRAIN_PATH}")


if __name__ == "__main__":
    main()
