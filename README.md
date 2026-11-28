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

Implementação do relatório de algoritmos do projeto, em `backend/tickets/algorithms.py`. As quatro rotas são restritas a técnicos e administradores e podem ser testadas pelo Swagger:

- **Heap (fila de prioridade):** `GET /api/v1/tickets/priority-queue/?limit=10` devolve a fila de atendimento montada com heap. Chamados que ainda precisam de atendimento vêm primeiro, ordenados pela prioridade final (Crítica, Alta, Média, Baixa); na mesma prioridade, o mais recente aparece antes. Resolvidos, fechados e cancelados ficam no fim. Cada item traz `queue_position`. O parâmetro `limit` aceita de 1 a 50 (padrão 10).
- **Sugestões de duplicidade:** `GET /api/v1/tickets/duplicate-candidates/?limit=10&min_score=0.3` compara título e descrição dos 200 chamados ativos mais recentes pelo coeficiente de Jaccard e devolve os pares mais parecidos, com as palavras em comum. Pares que já estão no mesmo grupo não aparecem. As sugestões nunca são confirmadas automaticamente.
- **Union-Find:** `POST /api/v1/tickets/{id}/confirm-duplicate/` com `{"duplicate_ticket_id": 123}` confirma que o chamado 123 é duplicado do chamado `{id}`. A API recusa o mesmo chamado nos dois lados, chamado inexistente, chamado indicado como duplicado que já esteja resolvido, fechado ou cancelado, e chamados que já estejam no mesmo grupo. `GET /api/v1/tickets/duplicate-groups/` retorna os grupos conectados, calculados com Union-Find com compressão de caminho e união por tamanho.

Cada confirmação fica registrada no histórico dos dois chamados e na auditoria. As ligações são preservadas: o Django Admin só permite consultá-las. Ainda não há tela no frontend para essas rotas.

As migrações são aplicadas automaticamente quando o container do backend inicia:

```powershell
docker compose up -d --build
```
