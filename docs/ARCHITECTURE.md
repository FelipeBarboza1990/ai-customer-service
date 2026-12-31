# Arquitetura

## Visão geral

Uma aplicação FastAPI serve a API REST (`/api/...`) e o painel web (HTML renderizado no servidor com
Jinja2; os dados são buscados da própria API por JavaScript). Um único serviço, um único deploy.

```mermaid
flowchart TB
    subgraph Navegador
        P[Painel do atendente<br>Jinja2 + JS + Chart.js]
        F[Formulário público /suporte]
    end
    subgraph App[Processo FastAPI]
        MW[Middleware<br>cabeçalhos de segurança, CORS]
        RT[Routers<br>auth · customers · tickets · public · insights · web]
        SEC[security.py<br>bcrypt · JWT · CSRF · rate limit]
        SV[services<br>triage · tickets · metrics · assistant · knowledge · privacy]
        ML[ml<br>modelo carregado uma vez por processo]
    end
    DB[(PostgreSQL / SQLite)]
    GEM[Gemini API]
    P --> MW --> RT
    F --> MW
    RT --> SEC
    RT --> SV
    SV --> ML
    SV --> DB
    SV -->|PII mascarada| GEM
```

Camadas:

- **routers/**: HTTP. Validam entrada (Pydantic), checam permissão e chamam serviços. Não têm regra de negócio.
- **services/**: regras. `tickets.py` concentra as transições de status, o registro de eventos e a
  primeira resposta; `triage.py` decide categoria, prioridade e SLA; `metrics.py` calcula os indicadores.
- **models.py**: tabelas e restrições do banco. **alembic/**: evolução do esquema.

## Modelo de dados

```mermaid
erDiagram
    USERS ||--o{ TICKETS : "atende (assigned_to)"
    CUSTOMERS ||--o{ TICKETS : abre
    TICKETS ||--o{ TICKET_EVENTS : registra
    USERS ||--o{ TICKET_EVENTS : "autor (opcional)"
    USERS {
        int id PK
        string username UK
        string role "admin | agent"
        bool is_active
    }
    CUSTOMERS {
        int id PK
        string email UK
        string name
        string company
    }
    TICKETS {
        int id PK
        int customer_id FK
        int assigned_to_id FK
        string category "CHECK"
        float category_confidence
        string category_source "model | manual"
        string priority "CHECK"
        string status "CHECK"
        datetime created_at
        datetime first_response_at
        datetime resolved_at
        datetime sla_due_at
    }
    TICKET_EVENTS {
        int id PK
        int ticket_id FK
        string type "created, comment, status_change..."
        string from_value
        string to_value
        bool is_internal
    }
    KNOWLEDGE_ARTICLES {
        int id PK
        string title
        string category
        text content
    }
```

- `ticket_events` é o histórico imutável: cada mudança vira uma linha com autor, valor anterior e novo.
  Evento sem autor = cliente ou sistema.
- Apagar um chamado apaga os eventos (`ON DELETE CASCADE`); desativar um atendente não apaga nada
  (usuários são desativados, não excluídos; a FK é `SET NULL` só por segurança).
- Índice composto `(status, created_at)` atende a consulta mais comum: fila em aberto por data.

## Abertura de um chamado

```mermaid
sequenceDiagram
    participant U as Atendente/Cliente
    participant R as Router
    participant T as triage
    participant M as Modelo ML
    participant DB as Banco
    U->>R: POST /api/tickets (assunto, descrição)
    R->>R: valida (Pydantic) e autentica
    R->>T: triage(assunto, descrição)
    T->>M: predict(texto)
    M-->>T: categoria + confiança
    T->>T: prioridade por regras + motivos
    T-->>R: categoria, confiança, revisar?, prioridade, motivos
    R->>DB: ticket + sla_due_at + eventos (created, classification)
    R-->>U: 201 com chamado e resultado da triagem
```

## Decisões e trocas

| Decisão | Motivo | Custo aceito |
|---|---|---|
| Modelo clássico (TF-IDF + regressão logística) em vez de pedir a categoria ao LLM | Roda local em milissegundos, sem custo, determinístico, testável e explicável pela confiança | Precisa de dados de treino; acurácia menor em frases ambíguas (tratado com revisão humana) |
| Prioridade por regras, não pelo modelo | Prioridade errada custa caro; regras são auditáveis e o motivo fica gravado | Novos termos exigem alterar a lista |
| LLM só para texto (resposta, resumo, dúvida) com fallback offline | A demo funciona sem chave e o atendimento não para se a API cair | Resposta offline é menos fluente |
| Mascarar PII antes do Gemini | Minimização de dados (LGPD) | O modelo vê `[EMAIL]` em vez do e-mail |
| Painel server-side (Jinja2 + JS) em vez de SPA | Um único deploy, sem build de front, CSP estrita | Menos reatividade que React (que aparece em outro projeto do portfólio) |
| Cookie HttpOnly + CSRF no painel e JWT Bearer na API | Token fora do alcance de JavaScript no navegador; integrações continuam simples | Dois caminhos de autenticação para testar (ambos cobertos) |
| Métricas de tempo calculadas em Python | Aritmética de datas difere entre PostgreSQL e SQLite; os testes rodam nos dois | Para milhões de chamados, mover para SQL/visão materializada |
| Rate limit em memória | Simples e suficiente para uma instância | Com réplicas, trocar por Redis |

## Deploy

- **Render (plano gratuito)**, via `render.yaml`: build instala dependências e treina o modelo;
  start roda `alembic upgrade head` e o uvicorn com `--proxy-headers` (IP real do cliente para o rate limit).
  `SECRET_KEY` é gerada pelo Render; `GEMINI_API_KEY` é definida no painel do Render, nunca no repositório.
- A demo pública usa SQLite efêmero com `DEMO_MODE=true`: a cada reinício o banco volta com dados frescos
  e datas relativas ao dia, sem banco gratuito que expira. Para dados persistentes basta apontar
  `DATABASE_URL` para um PostgreSQL.
- **Docker**: imagem `python:3.12-slim`, usuário sem privilégio, healthcheck em `/health`;
  `docker-compose.yml` sobe aplicação + PostgreSQL 16.
- **CI (GitHub Actions)**: Ruff, pytest em SQLite e PostgreSQL 16, build da imagem e teste do container.
