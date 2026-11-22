# Chamar — Sistema de Chamados de TI

Sistema completo com React, Django REST Framework e PostgreSQL, implementado conforme `documentacao-sistema-chamados-ti (1).md`.

## Acesso

- Aplicação: http://localhost
- API: http://localhost:8001/api/v1/
- Swagger: http://localhost:8001/api/docs/
- Django Admin: http://localhost:8001/admin/
- PostgreSQL: `localhost:5433`, banco `chamar`, usuário definido no `.env`

A porta 5433 é usada porque já existe outro PostgreSQL ocupando a 5432 nesta máquina. A API usa 8001 porque a porta 8000 também já estava ocupada. Pelo endereço principal `http://localhost`, a interface encaminha `/api` internamente e funciona sem configuração adicional.

## Contas iniciais

Senha temporária comum: `Chamar@2026!`. Troque-a antes de uso fora do ambiente local.

- Administrador: `admin@chamar.local`
- Colaborador: `colaborador@chamar.local`
- Técnicos: endereços no formato `nome.sobrenome@chamar.local`, incluindo `rafael.santos@chamar.local`

## Execução

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 backend
```

Para parar sem apagar o banco:

```powershell
docker compose down
```

Os dados ficam em volumes Docker persistentes. Não use `docker compose down -v` se quiser preservá-los.

## Desenvolvimento

Frontend: `cd frontend; npm run dev`. Backend nativo: configure `backend/.env` e execute `backend\.venv\Scripts\python.exe manage.py runserver 8001`. O PostgreSQL do Compose permanece disponível em `localhost:5433`.

## Operação

- Seed idempotente: `docker compose exec backend python manage.py seed_initial_data`
- Fechamento automático: `docker compose exec backend python manage.py close_resolved --days 5`
- Criar superusuário adicional: `docker compose exec backend python manage.py createsuperuser`
- Validar Django: `docker compose exec backend python manage.py check`
- Build frontend: `cd frontend; npm run lint; npm run build`

O fechamento automático deve ser agendado diariamente no ambiente de implantação. Segredos reais ficam nos arquivos `.env`, que estão ignorados pelo Git; os `.env.example` contêm apenas placeholders.

## Algoritmos de triagem e duplicidade

O dashboard técnico inclui duas funcionalidades acadêmicas integradas ao fluxo de chamados:

- **Heap (fila de prioridade):** `GET /api/v1/tickets/priority-queue/?limit=8` devolve chamados ativos ordenados por prioridade final (Crítica, Alta, Média, Baixa); em caso de empate, o chamado mais antigo aparece primeiro. O parâmetro `limit` aceita valores de 1 a 50.
- **Sugestões de duplicidade:** `GET /api/v1/tickets/duplicate-candidates/` calcula sugestões por semelhança de texto entre chamados ativos recentes. As sugestões são apenas candidatas e exigem confirmação da equipe técnica.
- **Union-Find:** `POST /api/v1/tickets/{id}/confirm-duplicate/` com `{"duplicate_ticket_id": 123}` registra uma relação confirmada; `GET /api/v1/tickets/duplicate-groups/` retorna os grupos conectados usando Union-Find com compressão de caminho e união por tamanho.

A confirmação é registrada para auditoria e as ligações são preservadas. O algoritmo de similaridade não confirma duplicidade automaticamente.

Após atualizar o projeto, execute as migrações e os testes no backend:

```powershell
docker compose up -d --build
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py test tickets.tests
```
