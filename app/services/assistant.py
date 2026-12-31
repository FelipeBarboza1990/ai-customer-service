"""Assistente de IA do atendente: sugere resposta, resume o chamado e responde dúvidas com a base de conhecimento.

Dois provedores com a mesma interface:
- GeminiProvider: chama a API do Google Gemini (só se GEMINI_API_KEY estiver definida);
- OfflineProvider: monta o texto a partir da base de conhecimento, sem chamada externa.

Se o Gemini falhar (rede, cota, resposta vazia), o assistente usa o modo offline e informa isso na resposta.
Todo texto enviado ao Gemini passa antes por mask_pii (e-mail, CPF, CNPJ, cartão e telefone viram marcadores).
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.config import Settings
from app.models import Category, Status, Ticket
from app.services.knowledge import Match
from app.services.privacy import mask_pii

log = logging.getLogger(__name__)

CATEGORY_LABEL = {
    Category.BILLING: "Financeiro",
    Category.TECHNICAL: "Suporte técnico",
    Category.ACCOUNT: "Acesso e conta",
    Category.CANCELLATION: "Cancelamento",
    Category.SALES: "Comercial",
    Category.COMPLAINT: "Reclamação",
}
STATUS_LABEL = {
    Status.OPEN: "aberto",
    Status.IN_PROGRESS: "em atendimento",
    Status.WAITING_CUSTOMER: "aguardando cliente",
    Status.RESOLVED: "resolvido",
    Status.CLOSED: "fechado",
}

SYSTEM_PROMPT = (
    "Você é um assistente de atendimento ao cliente de uma empresa brasileira de internet e software de gestão. "
    "Escreva em português do Brasil, com tom cordial e objetivo. Use SOMENTE as informações dos artigos da base "
    "de conhecimento e do histórico do chamado. Não prometa ações, prazos, valores, estornos ou políticas que não "
    "estejam neles; se faltar informação, diga que vai verificar com a equipe. Escreva em texto simples, sem "
    "Markdown (sem asteriscos, negrito ou títulos). Os marcadores como [EMAIL] e [CPF] substituem dados pessoais: "
    "não tente adivinhá-los."
)
TRANSIENT_STATUS = {429, 500, 503}
RETRY_DELAY_SECONDS = 1.0


class AssistantError(Exception):
    """Falha do provedor externo; o serviço cai para o modo offline."""


@dataclass
class AssistantReply:
    text: str
    provider: str
    sources: list[dict] = field(default_factory=list)


class Provider(Protocol):
    name: str

    def generate(self, instruction: str, prompt: str) -> str: ...


class GeminiProvider:
    name = "gemini"
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(
        self, api_key: str, model: str, timeout: float = 15.0, thinking_level: str = "",
        client: httpx.Client | None = None,
    ):
        self.api_key = api_key
        self.model = model
        self.thinking_level = thinking_level
        self.client = client or httpx.Client(timeout=timeout)

    def generate(self, instruction: str, prompt: str) -> str:
        config: dict = {"temperature": 0.3, "maxOutputTokens": 1024}
        if self.thinking_level:
            config["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        body = {
            "systemInstruction": {"parts": [{"text": instruction}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }
        url = self.endpoint.format(model=self.model)
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        try:
            response = self.client.post(url, json=body, headers=headers)
            if response.status_code in TRANSIENT_STATUS:
                # O plano gratuito devolve 429/503 de vez em quando; uma nova tentativa costuma passar.
                time.sleep(RETRY_DELAY_SECONDS)
                response = self.client.post(url, json=body, headers=headers)
            response.raise_for_status()
            data = response.json()
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts).strip()
        except httpx.HTTPStatusError as exc:
            raise AssistantError(f"Gemini indisponível: HTTP {exc.response.status_code}") from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise AssistantError(f"Gemini indisponível: {exc.__class__.__name__}") from exc
        if not text:
            raise AssistantError("Gemini devolveu resposta vazia")
        return text


def _first_sentence(text: str, limit: int = 220) -> str:
    sentence = text.strip().split("\n")[0]
    for mark in (". ", "? ", "! "):
        if mark in sentence:
            sentence = sentence.split(mark)[0] + mark.strip()
            break
    return sentence[:limit]


def _sources(matches: list[Match]) -> list[dict]:
    return [{"id": m.id, "title": m.title, "score": m.score} for m in matches]


def _kb_context(matches: list[Match]) -> str:
    if not matches:
        return "(nenhum artigo relevante encontrado)"
    return "\n\n".join(f"Artigo {m.id} - {m.title}:\n{m.content}" for m in matches)


def _ticket_context(ticket: Ticket, max_events: int = 8) -> str:
    events = [
        f"- {e.created_at:%d/%m %H:%M} {e.type}: {mask_pii(e.message or '')}"
        for e in ticket.events[-max_events:]
        if e.message
    ]
    return (
        f"Chamado #{ticket.id} | categoria: {CATEGORY_LABEL[Category(ticket.category)]} | prioridade: "
        f"{ticket.priority} | status: {STATUS_LABEL[Status(ticket.status)]}\n"
        f"Assunto: {mask_pii(ticket.subject)}\nDescrição: {mask_pii(ticket.description)}\n"
        f"Histórico:\n" + ("\n".join(events) or "- sem mensagens")
    )


class OfflineProvider:
    """Respostas determinísticas montadas com a base de conhecimento. Não chama nada externo."""

    name = "offline"

    def suggest_reply(self, ticket: Ticket, matches: list[Match], agent_name: str) -> str:
        first_name = ticket.customer.name.split()[0] if ticket.customer else "cliente"
        category = Category(ticket.category)
        opening = {
            Category.COMPLAINT: "Sinto muito pela experiência que você teve e obrigado por nos avisar.",
            Category.CANCELLATION: "Recebemos o seu pedido e vamos cuidar dele com atenção.",
            Category.SALES: "Obrigado pelo interesse nas nossas soluções.",
        }.get(category, "Obrigado por entrar em contato.")
        lines = [f"Olá, {first_name}!", "", opening]
        if matches:
            lines += ["", "Sobre o que você relatou:", matches[0].content]
        else:
            lines += ["", "Vou verificar o seu caso com a equipe responsável e retorno com uma posição."]
        lines += [
            "",
            f"Seu protocolo é #{ticket.id}. Se precisar, é só responder esta mensagem.",
            "",
            "Atenciosamente,",
            agent_name,
        ]
        return "\n".join(lines)

    def summarize(self, ticket: Ticket) -> str:
        customer_msgs = [e for e in ticket.events if e.type == "comment" and not e.is_internal and e.author_id is None]
        agent_msgs = [e for e in ticket.events if e.type == "comment" and e.author_id is not None]
        status_changes = [e for e in ticket.events if e.type == "status_change"]
        last_customer = customer_msgs[-1].message if customer_msgs else ticket.description
        pending = {
            Status.OPEN: "fazer a primeira resposta ao cliente",
            Status.IN_PROGRESS: "concluir o atendimento e informar o cliente",
            Status.WAITING_CUSTOMER: "aguardar o retorno do cliente",
            Status.RESOLVED: "confirmar a solução e fechar o chamado",
            Status.CLOSED: "nenhuma; chamado fechado",
        }[Status(ticket.status)]
        return "\n".join(
            [
                f"Problema: {_first_sentence(mask_pii(ticket.description))}",
                f"Categoria: {CATEGORY_LABEL[Category(ticket.category)]} · prioridade {ticket.priority} · "
                f"status {STATUS_LABEL[Status(ticket.status)]}"
                + (" · SLA estourado" if ticket.sla_breached else ""),
                f"Interações: {len(customer_msgs)} do cliente, {len(agent_msgs)} da equipe, "
                f"{len(status_changes)} mudanças de status.",
                f"Última mensagem do cliente: {_first_sentence(mask_pii(last_customer or ''))}",
                f"Próximo passo: {pending}.",
            ]
        )

    def answer(self, question: str, matches: list[Match]) -> str:
        if not matches:
            return "Não encontrei nada sobre isso na base de conhecimento. Vale consultar o supervisor."
        parts = [f"Encontrei {len(matches)} artigo(s) relacionados:"]
        for m in matches:
            parts += ["", f"• {m.title}", m.content]
        return "\n".join(parts)


class Assistant:
    def __init__(self, settings: Settings, gemini: Provider | None = None):
        self.offline = OfflineProvider()
        if gemini is not None:
            self.gemini = gemini
        elif settings.gemini_api_key:
            self.gemini = GeminiProvider(
                settings.gemini_api_key, settings.gemini_model, settings.gemini_timeout_seconds,
                settings.gemini_thinking_level,
            )
        else:
            self.gemini = None

    @property
    def provider_name(self) -> str:
        return self.gemini.name if self.gemini else self.offline.name

    def _try_gemini(self, prompt: str) -> str | None:
        if self.gemini is None:
            return None
        try:
            return self.gemini.generate(SYSTEM_PROMPT, prompt)
        except AssistantError as exc:
            log.warning("Assistente usando o modo offline: %s", exc)
            return None

    def suggest_reply(self, ticket: Ticket, matches: list[Match], agent_name: str) -> AssistantReply:
        prompt = (
            f"{_ticket_context(ticket)}\n\nBase de conhecimento:\n{_kb_context(matches)}\n\n"
            f"Escreva a próxima resposta ao cliente, assinada por {agent_name}. Inclua o protocolo #{ticket.id}. "
            "Máximo de 8 linhas."
        )
        text = self._try_gemini(prompt)
        if text:
            return AssistantReply(text, "gemini", _sources(matches))
        provider = "offline" if self.gemini is None else "offline (Gemini indisponível)"
        return AssistantReply(self.offline.suggest_reply(ticket, matches, agent_name), provider, _sources(matches))

    def summarize(self, ticket: Ticket) -> AssistantReply:
        prompt = (
            f"{_ticket_context(ticket, max_events=20)}\n\nResuma o chamado para outro atendente em até 5 linhas: "
            "problema, o que já foi feito, situação atual e próximo passo."
        )
        text = self._try_gemini(prompt)
        if text:
            return AssistantReply(text, "gemini")
        provider = "offline" if self.gemini is None else "offline (Gemini indisponível)"
        return AssistantReply(self.offline.summarize(ticket), provider)

    def answer(self, question: str, matches: list[Match]) -> AssistantReply:
        prompt = (
            f"Pergunta do atendente: {mask_pii(question)}\n\nBase de conhecimento:\n{_kb_context(matches)}\n\n"
            "Responda de forma direta, citando o título do artigo usado."
        )
        text = self._try_gemini(prompt)
        if text:
            return AssistantReply(text, "gemini", _sources(matches))
        provider = "offline" if self.gemini is None else "offline (Gemini indisponível)"
        return AssistantReply(self.offline.answer(question, matches), provider, _sources(matches))
