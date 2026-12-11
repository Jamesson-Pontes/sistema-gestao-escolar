# Sistema de Gestão Escolar (SGE)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon%20Pooler-4169E1?logo=postgresql&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-7952B3?logo=bootstrap&logoColor=white)
![Pytest](https://img.shields.io/badge/Tests-Pytest-0A9EDC?logo=pytest&logoColor=white)

Plataforma web full-stack para gestão acadêmica e administrativa escolar — cobrindo controle de alunos, responsáveis, professores, turmas, matrículas, quadro de horários, chamada e notas em lote, boletins em PDF/Excel/CSV, calendário e comunicados internos.

Desenvolvido em **Python (Flask)** com **Application Factory**, isolamento **RBAC + OLA (anti-IDOR)** para 5 perfis de acesso e otimizações de baixa latência para nuvem (**Render + Neon PostgreSQL**).

---

## Capturas de Tela

| Tela de Login (Identidade Institucional) | Painel do Professor |
| :---: | :---: |
| ![Tela de Login](docs/screenshots/login.png) | ![Painel do Professor](docs/screenshots/dashboard-professor.png) |

| Lançamento de Chamada em Lote | Central de Relatórios (CSV / Excel / PDF) |
| :---: | :---: |
| ![Lançamento de Chamada](docs/screenshots/chamada.png) | ![Central de Relatórios](docs/screenshots/relatorios.png) |

---

## Principais Funcionalidades

- **Controle de Acesso Multi-Perfil (RBAC + OLA):** regras estritas por papel (`admin`, `secretaria`, `professor`, `responsavel`, `aluno`) com validação de posse de objeto (um professor só lança notas/chamadas nas suas turmas e disciplinas; um aluno/responsável só visualiza seus próprios boletins).
- **Gestão Escolar Completa:** cadastro de alunos, responsáveis, professores, funcionários, disciplinas, turmas, anos letivos, bimestres e matrículas.
- **Rotina Acadêmica em Lote:** chamada diária com justificativa de faltas, avaliações, lançamento de notas em lote e atividades/tarefas com controle de prazos.
- **Boletins e Exportação:** geração de relatórios e boletins escolares com exportação para **PDF** (WeasyPrint), **Excel** (OpenPyXL) e **CSV** (protegido contra CSV Injection).
- **Comunicação Interna:** mural de comunicados segmentado por perfil, notificações em tempo real e calendário escolar interativo (FullCalendar).

---

## Engenharia, Segurança e Performance

- **Arquitetura Modular (MVC):** Application Factory (`create_app`), Blueprints isolados, Models (SQLAlchemy ORM + Alembic Migrations), Forms (Flask-WTF/CSRF), Services e Utils.
- **Segurança de Sessão e Autenticação:** proteção CSRF global, cookies `HttpOnly` e `SameSite=Lax`, `Strict-Transport-Security`, bloqueio progressivo contra força bruta (`MAX_LOGIN_ATTEMPTS`) e validação *fail-fast* de segredos e banco em produção (`ProductionConfig`).
- **Baixa Latência em Nuvem (Render + Neon):**
  - Cache thread-safe em memória com TTL (`rbac_cache.py`) para permissões RBAC (`O(1)`), configurações e contagem de notificações.
  - Eager loading (`joinedload`) em `load_user`, listagem de alunos e gráficos agregados do dashboard para eliminar consultas `N+1`.
  - Arquitetura *Split-Plane*: `GET /healthz` sem tocar no banco e `POST /auth/warmup` disparado em paralelo na tela de login.
  - Observabilidade nativa via cabeçalho **W3C `Server-Timing`** e **Query Budget Guard** em desenvolvimento/testes.
  - Carregamento tardio (*lazy import*) de `WeasyPrint` e `OpenPyXL` para baixo consumo de memória em containers de 512 MB.

---

## Stack Tecnológica

- **Back-end:** Python 3.12, Flask 3.1, SQLAlchemy, Flask-Migrate (Alembic), Flask-Login, Flask-WTF, Gunicorn (`gthread`).
- **Front-end:** Jinja2 (Server-Side Rendering), Bootstrap 5.3, Bootstrap Icons, Chart.js, FullCalendar.
- **Banco de Dados:** SQLite (desenvolvimento e testes) e PostgreSQL via Neon com PgBouncer (`-pooler`) em produção.
- **Qualidade & Relatórios:** Pytest, WeasyPrint (PDF), OpenPyXL (XLSX).

---

## Execução Local (Passo a Passo)

```bash
git clone https://github.com/Jamesson-Pontes/sistema-gestao-escolar.git
cd sistema-gestao-escolar

python -m venv venv
# Linux/macOS:
source venv/bin/activate
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1

pip install -r requirements.txt
cp .env.example .env

# Aplicar migrações e popular dados iniciais de demonstração
flask --app run.py db upgrade
flask --app run.py bootstrap-prod

# Iniciar servidor local
python run.py
```

Acesse no navegador: `http://127.0.0.1:5000`

### Contas de Demonstração (`SEED_DEMO_DATA=true`)

| Perfil | Login | Senha |
| :--- | :--- | :--- |
| Administrador | `admin` | `admin12345` *(em produção usa `INITIAL_ADMIN_PASSWORD`)* |
| Professor | `professor` | `a1a2a3a4a5` |
| Aluno | `aluno` | `a1a2a3a4a5` |

---

## Testes Automatizados

Execute a suíte de testes para validar fluxos de autenticação, RBAC/OLA, regras acadêmicas, relatórios, `/healthz` e controle de consultas `O(1)`:

```bash
pytest -q
```

---

## Deploy Gratuito (Render + Neon)

O repositório inclui [render.yaml](render.yaml), [wsgi.py](wsgi.py) e [build.sh](build.sh) configurados para deploy em `region: virginia` co-localizado com **Neon PostgreSQL (`aws-us-east-1` + connection string `-pooler`)**:

1. Crie o banco no **Neon** (`aws-us-east-1`) e copie a URL com **`-pooler`**.
2. No **Render**, crie um novo **Blueprint** apontando para este repositório.
3. Preencha `DATABASE_URL` e `INITIAL_ADMIN_PASSWORD` nas variáveis de ambiente.

---

## Estrutura do Projeto

```text
├── app/
│   ├── forms/          # Formulários e validações Flask-WTF
│   ├── models/         # Modelos SQLAlchemy e relacionamentos
│   ├── routes/         # Blueprints (auth, main, students, attendance, assessments, reports, health...)
│   ├── services/       # Regras de negócio, cache RBAC e seed demo
│   ├── static/         # CSS, JS e identidade visual
│   ├── templates/      # Templates HTML (Jinja2 SSR)
│   └── utils/          # Decorators RBAC, Server-Timing e Query Budget Guard
├── docs/
│   ├── screenshots/    # Capturas de tela utilizadas no README
│   └── *.md            # Manuais por perfil, arquitetura e segurança
├── migrations/         # Histórico de migrações Alembic
├── tests/              # Suíte automatizada Pytest
├── config.py           # Configurações 12-Factor (Dev, Testing, Production)
├── render.yaml         # Blueprint de deploy no Render
├── wsgi.py             # Entrypoint WSGI de produção
└── run.py              # Entrypoint de desenvolvimento
```

---

## Documentação Complementar

Consulte a pasta [`docs/`](docs/) para detalhes técnicos completos:
- [Arquitetura do Sistema](docs/arquitetura.md)
- [Banco de Dados e Modelagem](docs/banco-de-dados.md)
- [Autenticação e Permissões (RBAC)](docs/autenticacao-e-permissoes.md)
- [Segurança e Anti-IDOR](docs/seguranca.md)
- [Guia de Testes](docs/testes.md)

---

## Licença

Projeto desenvolvido para fins de portfólio e gestão administrativa educacional.
