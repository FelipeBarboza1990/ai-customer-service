# AI Customer Service

[![CI](https://github.com/FelipeBarboza1990/ai-customer-service/actions/workflows/ci.yml/badge.svg)](https://github.com/FelipeBarboza1990/ai-customer-service/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688)
![License](https://img.shields.io/badge/license-MIT-green)

Sistema de atendimento ao cliente com **classificação automática de chamados** (machine learning),
**assistente de IA** para o atendente (Google Gemini, com modo offline), **histórico completo**,
**controle de SLA** e **dashboard de indicadores**.

> Projeto de portfólio. Todos os clientes, chamados e atendentes são **dados de demonstração fictícios**.

**🔗 Demo online:** <https://ai-customer-service-o7vn.onrender.com> · usuário `camila` (atendente) ou `admin`,
senha `demo1234` · [formulário do cliente](https://ai-customer-service-o7vn.onrender.com/suporte) ·
[API (Swagger)](https://ai-customer-service-o7vn.onrender.com/docs)

O plano gratuito do Render hiberna sem uso: o primeiro acesso pode levar até 1 minuto. O banco da demo é
recriado a cada reinício, então pode testar à vontade.

![Dashboard](docs/img/dashboard.png)

*English summary at the end.*

## O problema

Uma equipe pequena de suporte recebe chamados por e-mail, chat, telefone e site. Sem triagem, tudo
entra na mesma fila: o cliente com o sistema fora do ar espera atrás de quem pediu segunda via de
boleto, ninguém sabe quantos chamados estouraram o prazo e cada atendente responde a mesma dúvida
do seu jeito.

## O que o sistema faz

| Recurso | Como funciona |
|---|---|
| Abertura de chamado | Pelo painel (atendente) ou pelo formulário público `/suporte` (cliente, sem login) |
| Classificação automática | Modelo scikit-learn sugere a categoria (financeiro, técnico, acesso, cancelamento, comercial, reclamação) com a confiança |
| Revisão humana | Abaixo de 45% de confiança o chamado fica marcado **revisar**; a correção do atendente é registrada e medida no dashboard |
| Prioridade explicável | Regras legíveis: base por categoria + termos de urgência ("fora do ar", "procon") e agravantes ("duas vezes", "bloqueado"). O motivo fica gravado no histórico |
| SLA | Prazo de resolução por prioridade (4 h, 8 h, 24 h, 72 h) e meta de primeira resposta; atrasos aparecem na lista e no dashboard |
| Fluxo de status | Aberto → em atendimento → aguardando cliente → resolvido → fechado, com transições validadas (fechado é final) |
| Histórico | Toda mudança (status, prioridade, categoria, atribuição), resposta e nota interna vira um evento com autor e horário |
| Assistente de IA | Sugere a resposta ao cliente, resume o chamado e responde dúvidas consultando a base de conhecimento |
| Privacidade | E-mail, CPF, CNPJ, cartão e telefone são mascarados **antes** de qualquer texto sair para a API do Gemini |
| Dashboard | Backlog, chamados abertos × resolvidos por dia, tempo de primeira resposta, tempo de resolução, % de SLA cumprido, % de classificação corrigida, desempenho por atendente |
| API REST documentada | Swagger em `/docs`, autenticação JWT para integrações |

## Telas

| Lista com filtros e alertas de SLA | Chamado com sugestão do assistente |
|---|---|
| ![Chamados](docs/img/chamados.png) | ![Detalhe](docs/img/chamado-detalhe.png) |

| Assistente de IA com base de conhecimento | Formulário público do cliente |
|---|---|
| ![Assistente](docs/img/assistente.png) | ![Suporte](docs/img/suporte-publico.png) |

## Arquitetura

```mermaid
flowchart LR
    C[Cliente<br>/suporte] -->|POST /api/public/tickets| API
    A[Atendente<br>painel web] -->|cookie HttpOnly + CSRF| API
    I[Integrações] -->|Bearer JWT| API
    subgraph API[FastAPI]
        R[Rotas /api] --> S[Serviços]
        S --> T[Triagem<br>modelo + regras + SLA]
        S --> M[Métricas]
        S --> AS[Assistente]
    end
    S --> DB[(PostgreSQL<br>ou SQLite)]
    T --> ML[[TF-IDF + Regressão logística]]
    AS -->|texto com PII mascarada| G[Gemini API]
    AS -.sem chave ou falha.-> OFF[Modo offline<br>base de conhecimento]
```

Detalhes, modelo de dados e decisões em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL (SQLite no modo local) ·
scikit-learn · Pydantic · JWT · bcrypt · Jinja2 + JavaScript + Chart.js · pytest · Ruff · Docker ·
GitHub Actions · Render.

## O classificador (números honestos)

Modelo: TF-IDF de palavras e de n-gramas de caracteres (tolera erro de digitação) + regressão logística.
Treinado em 1.560 frases sintéticas geradas por `app/ml/dataset.py`.

| Conjunto | Chamados | Acurácia | Observação |
|---|---|---|---|
| Holdout | 36 | **77,8%** | Escrito à mão depois do último ajuste, nunca usado para mudar o modelo. É a medida que vale |
| Desenvolvimento | 72 | 97,2% | Otimista: as frases de treino foram ampliadas olhando os erros desse conjunto (a primeira medição foi 70,8%) |

Os erros se concentram em frases ambíguas ("quero finalizar o contrato" foi lido como comercial).
Por isso o sistema não confia cegamente no modelo: confiança baixa vira **revisar**, o atendente corrige
com um clique e o dashboard mostra quantas classificações precisaram de correção. Relatório completo,
com matriz de confusão e cada erro: [docs/model_report.md](docs/model_report.md).

Os números medem frases de demonstração escritas para este projeto, não chamados reais de uma empresa.

## Segurança

- Senhas com **bcrypt**; sessão do painel em cookie **HttpOnly + SameSite** e proteção **CSRF**
  (double submit); API com **JWT** (Bearer) para integrações.
- **Limite de tentativas** de login por IP + usuário e limite de chamados por hora no formulário público.
- Perfis **admin** e **atendente**; o admin não consegue se desativar nem se rebaixar.
- Cabeçalhos de segurança: **Content-Security-Policy** sem script de terceiros (Chart.js servido localmente),
  `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`.
- Validação de entrada com Pydantic; restrições `CHECK`, chaves estrangeiras e índices no banco.
- **Mascaramento de dados pessoais** antes de chamar a IA; nenhuma chave no código (`.env`, ignorado pelo git).
- Erros internos não vazam detalhes ao cliente (log no servidor, mensagem genérica na resposta).

## Como rodar

### Opção 1: Python (SQLite, sem instalar banco)

```bash
git clone https://github.com/FelipeBarboza1990/ai-customer-service.git
cd ai-customer-service
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                 # Windows: copy .env.example .env
```

No `.env`, ligue a demonstração: `DEMO_MODE=true` e `DEMO_PASSWORD=demo1234`. Depois:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Abra <http://localhost:8000> e entre como `camila` (atendente) ou `admin`, senha `demo1234`.
O formulário do cliente fica em <http://localhost:8000/suporte> e a API em <http://localhost:8000/docs>.

### Opção 2: Docker (com PostgreSQL)

```bash
docker compose up --build
```

Sobe o PostgreSQL 16 e a aplicação em <http://localhost:8000> com os mesmos usuários de demonstração.

### Assistente com Gemini (opcional)

Sem chave, o assistente funciona em **modo offline** (respostas montadas com a base de conhecimento).
Para usar o Gemini, crie uma chave gratuita no [Google AI Studio](https://aistudio.google.com/apikey)
e defina `GEMINI_API_KEY` no `.env`. Se a API falhar ou estourar a cota, o sistema volta sozinho
para o modo offline e informa isso na tela.

### Variáveis de ambiente

| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./customer_service.db` | PostgreSQL: `postgresql+psycopg://usuario:senha@host:5432/banco` |
| `SECRET_KEY` | chave de desenvolvimento | Assina os tokens. **Obrigatório trocar** fora da sua máquina |
| `GEMINI_API_KEY` | vazio | Liga o Gemini; vazio = modo offline |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo usado (leve: respostas em 1–2 s no plano gratuito) |
| `GEMINI_THINKING_LEVEL` | `minimal` | Raciocínio interno do modelo; vazio = padrão do modelo |
| `DEMO_MODE` / `DEMO_PASSWORD` | `false` / vazio | Cria dados fictícios no primeiro start |
| `COOKIE_SECURE` | `false` | `true` em produção (HTTPS) |
| `CORS_ORIGINS` | vazio | Origens extras autorizadas a chamar a API pelo navegador |

## Testes

```bash
pytest                       # SQLite
TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@localhost:5432/cs_test pytest   # PostgreSQL
ruff check .
```

50 testes cobrem autenticação, CSRF, limites de tentativa, permissões, regras de status, SLA, filtros,
formulário público, mascaramento de dados pessoais, fallback do Gemini (com cliente HTTP simulado),
cálculo das métricas com dados conhecidos, regressão de acurácia do modelo e migrações (o teste falha se
um modelo mudar sem migração nova). O CI roda tudo em **SQLite e PostgreSQL 16**, faz o build da imagem
Docker e testa o `/health` do container.

## Exemplos de uso da API

```bash
# token
curl -X POST http://localhost:8000/api/auth/token -d "username=camila&password=demo1234"

# abrir chamado (a resposta traz a categoria, a confiança, a prioridade e os motivos)
curl -X POST http://localhost:8000/api/tickets -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"customer_id": 1, "subject": "Sistema fora do ar", "description": "Desde cedo não conseguimos emitir notas", "channel": "phone"}'

# chamados em aberto cuja classificação precisa de revisão
curl "http://localhost:8000/api/tickets?status=open&status=in_progress&needs_review=true" -H "Authorization: Bearer $TOKEN"

# indicadores dos últimos 30 dias
curl "http://localhost:8000/api/dashboard?days=30" -H "Authorization: Bearer $TOKEN"
```

## Estrutura

```
app/
  main.py            aplicação, cabeçalhos de segurança, tratamento de erros
  config.py          configuração por variáveis de ambiente
  models.py          tabelas (SQLAlchemy)          schemas.py   contratos da API (Pydantic)
  security.py        senha, JWT, cookie, CSRF, limites de tentativa
  routers/           auth, customers, tickets (+ público), insights (dashboard, base, assistente), web
  services/          triage, tickets, metrics, assistant, knowledge, privacy
  ml/                gerador da base sintética, modelo, avaliação
  templates/ static/ painel web (Jinja2, JavaScript, Chart.js)
  seed.py            dados de demonstração
alembic/             migrações do banco
data/demo/           base de treino, conjuntos de avaliação e base de conhecimento (fictícios)
tests/               pytest
```

## Limitações conhecidas

- O classificador foi treinado com frases sintéticas; com chamados reais, o caminho é retreinar usando
  as correções feitas pelos atendentes (o sistema já registra cada uma).
- O limite de tentativas de login fica em memória: serve para uma instância. Com várias, usar Redis.
- A demo pública usa SQLite descartável (o banco é recriado a cada reinício). Em uso real, PostgreSQL.
- Não há envio de e-mail ao cliente; as respostas ficam registradas no chamado.

---

## English summary

**AI Customer Service** is a full-stack support desk built with **FastAPI, SQLAlchemy, PostgreSQL and
scikit-learn**. Incoming tickets are **auto-classified** by a TF-IDF + logistic regression model
(77.8% accuracy on a hand-written holdout set that was never used for tuning). Low-confidence
predictions are flagged for human review. Priority comes from **explainable rules** and drives the
**SLA deadlines**. Agents get an **AI assistant** (Google Gemini, with automatic offline fallback) that drafts
replies and summaries grounded in a knowledge base, with **personal data masked** before any external
call. The app also provides a full audit trail, a KPI dashboard (first response time, resolution time,
SLA compliance, override rate, per-agent performance), a public intake form, JWT/cookie authentication
with CSRF protection, rate limiting, CSP headers, Alembic migrations, 50 automated tests running on
SQLite and PostgreSQL in CI, Docker, and a Render blueprint. All data is fictitious demo data.

## Autor

**Felipe Barboza** · [LinkedIn](https://www.linkedin.com/in/felipe-barboza) · [GitHub](https://github.com/FelipeBarboza1990)

Licença [MIT](LICENSE).
