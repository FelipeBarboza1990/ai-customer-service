import json

import httpx
import pytest

from app.config import Settings
from app.models import KnowledgeArticle
from app.routers.tickets import get_assistant
from app.services.assistant import Assistant, AssistantError, GeminiProvider
from app.services.privacy import mask_pii


class RecordingProvider:
    name = "gemini"

    def __init__(self, reply="Resposta gerada pelo modelo.", error=None):
        self.reply = reply
        self.error = error
        self.prompts: list[str] = []

    def generate(self, instruction: str, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture
def kb(db):
    db.add_all(
        [
            KnowledgeArticle(
                title="Cobrança em duplicidade e estorno",
                category="billing",
                content="Confirmada a duplicidade, o estorno aparece na fatura em até 2 ciclos.",
            ),
            KnowledgeArticle(
                title="Senha e acesso",
                category="account",
                content="O link de redefinição de senha vale por 30 minutos.",
            ),
        ]
    )
    db.commit()


def use_provider(provider):
    from app.main import app

    app.dependency_overrides[get_assistant] = lambda: Assistant(Settings(gemini_api_key=""), gemini=provider)


def test_offline_reply_uses_knowledge_base(client, agent_headers, open_ticket, kb):
    tid = open_ticket()["ticket"]["id"]
    r = client.post(f"/api/tickets/{tid}/assistant/reply", headers=agent_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "offline"
    assert body["sources"][0]["title"] == "Cobrança em duplicidade e estorno"
    assert "2 ciclos" in body["text"] and f"#{tid}" in body["text"]
    events = client.get(f"/api/tickets/{tid}", headers=agent_headers).json()["events"]
    assert events[-1]["type"] == "ai_suggestion" and events[-1]["is_internal"] is True


def test_gemini_receives_masked_personal_data(client, agent_headers, open_ticket, kb):
    provider = RecordingProvider()
    use_provider(provider)
    tid = open_ticket(
        "Estorno",
        "Cobrança duplicada. Meu CPF é 123.456.789-09, e-mail joao.silva@example.com e celular (21) 98765-4321",
    )["ticket"]["id"]
    body = client.post(f"/api/tickets/{tid}/assistant/reply", headers=agent_headers).json()
    assert body == {"text": "Resposta gerada pelo modelo.", "provider": "gemini", "sources": body["sources"]}
    prompt = provider.prompts[0]
    for secret in ("123.456.789-09", "joao.silva@example.com", "98765-4321"):
        assert secret not in prompt
    assert "[CPF]" in prompt and "[EMAIL]" in prompt and "[TELEFONE]" in prompt


def test_falls_back_to_offline_when_gemini_fails(client, agent_headers, open_ticket, kb):
    use_provider(RecordingProvider(error=AssistantError("timeout")))
    tid = open_ticket()["ticket"]["id"]
    for path in ("reply", "summary"):
        r = client.post(f"/api/tickets/{tid}/assistant/{path}", headers=agent_headers)
        assert r.status_code == 200
        assert r.json()["provider"] == "offline (Gemini indisponível)"
        assert r.json()["text"]


def test_ask_answers_from_knowledge_base(client, agent_headers, kb):
    r = client.post(
        "/api/assistant/ask", headers=agent_headers, json={"question": "Quanto tempo vale o link de senha?"}
    )
    assert r.status_code == 200
    assert r.json()["sources"][0]["title"] == "Senha e acesso"
    assert "30 minutos" in r.json()["text"]


def _gemini(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiProvider("chave-de-teste", "modelo-x", thinking_level="minimal", client=client)


def test_gemini_provider_sends_key_in_header_and_parses_reply():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": " Olá! "}]}}]})

    assert _gemini(handler).generate("instrução", "pergunta") == "Olá!"
    assert seen["url"].endswith("/models/modelo-x:generateContent")
    assert "chave-de-teste" not in seen["url"] and seen["key"] == "chave-de-teste"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "instrução"
    assert seen["body"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, json={"error": "quota"}),
        httpx.Response(200, json={"candidates": []}),
        httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "  "}]}}]}),
    ],
)
def test_gemini_provider_errors_become_assistant_error(response, monkeypatch):
    monkeypatch.setattr("app.services.assistant.RETRY_DELAY_SECONDS", 0)
    with pytest.raises(AssistantError):
        _gemini(lambda _: response).generate("i", "p")


def test_gemini_retries_once_on_transient_error(monkeypatch):
    monkeypatch.setattr("app.services.assistant.RETRY_DELAY_SECONDS", 0)
    calls = []
    ok = {"candidates": [{"content": {"parts": [{"text": "Resposta"}]}}]}

    def flaky(_):
        calls.append(1)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, json=ok)

    assert _gemini(flaky).generate("i", "p") == "Resposta" and len(calls) == 2

    calls.clear()
    with pytest.raises(AssistantError, match="HTTP 429"):
        _gemini(lambda _: calls.append(1) or httpx.Response(429)).generate("i", "p")
    assert len(calls) == 2  # uma nova tentativa só, não um laço

    calls.clear()
    with pytest.raises(AssistantError, match="HTTP 400"):
        _gemini(lambda _: calls.append(1) or httpx.Response(400)).generate("i", "p")
    assert len(calls) == 1  # erro do pedido não é repetido


def test_mask_pii_patterns():
    text = "CNPJ 12.345.678/0001-90, cartão 4111 1111 1111 1111, fone +55 21 91234-5678, mail a.b@x.com.br"
    masked = mask_pii(text)
    assert masked == "CNPJ [CNPJ], cartão [CARTAO], fone [TELEFONE], mail [EMAIL]"
    assert mask_pii("Protocolo 2024 de 3 itens") == "Protocolo 2024 de 3 itens"
