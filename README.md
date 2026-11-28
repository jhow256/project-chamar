# Chamar — Sistema de Chamados de TI

Projeto acadêmico (TCC). A identidade visual é própria: não usa marcas, brasões ou logotipos de terceiros.

React + Django REST Framework + PostgreSQL, servidos por um Nginx que atua como proxy reverso.

## Arquitetura

```
navegador ──► nginx (:80) ──► /api/, /admin/, /static/ ──► backend Django (Gunicorn :8000) ──► PostgreSQL
                  └─────────► demais caminhos ──► SPA React (arquivos estáticos)
```

- `nginx/nginx.conf`: proxy reverso, único ponto de entrada. O backend não expõe porta.
- `frontend/`: SPA React. O build gera os estáticos, que a imagem do Nginx serve.
- `backend/`: API Django em `/api/v1/`, Django Admin em `/admin/`.

## Acesso

- Aplicação: http://localhost
- Swagger: http://localhost/api/docs/
- Django Admin: http://localhost/admin/
- PostgreSQL: `localhost:5433` (a porta 5432 já estava ocupada nesta máquina)

## Contas iniciais

Senha temporária comum: `Chamar@2026!`. Troque-a antes de usar fora do ambiente local.

- Administrador: `admin@chamar.local`
- Colaborador: `colaborador@chamar.local`
- Técnicos: `nome.sobrenome@chamar.local`, como `rafael.santos@chamar.local`

## Execução

```powershell
copy .env.example .env   # preencha os valores na primeira vez
docker compose up -d --build
docker compose ps
```

Para parar sem apagar o banco: `docker compose down`. Não use `docker compose down -v`, que apaga os volumes de dados.

## Desenvolvimento do frontend

Com o Docker rodando, `cd frontend; npm run dev` abre a SPA em http://localhost:5173. O Vite encaminha `/api`, `/admin` e `/static` para o Nginx.

## Regras de segurança

- **Bloqueio de login:** após `LOGIN_MAX_ATTEMPTS` (5) falhas, o IP fica bloqueado por `LOGIN_BLOCK_MINUTES` (20) minutos e recebe `429`. O IP é gravado só como hash. Para liberar manualmente, use "Tentativas de login" no Django Admin.
- **Sessão:** o token de acesso fica em memória. A renovação usa um cookie HttpOnly.
- **Anexos:** PNG, JPG ou PDF de até 5 MB, com validação do conteúdo real.

## Operação

- Seed (idempotente): `docker compose exec backend python manage.py seed_initial_data`
- Chamados de exemplo para o dashboard: `docker compose exec backend python manage.py seed_demo_tickets`. Use `--recriar` para gerar de novo com datas atuais e `--remover` para apagá-los.
- Fechamento automático: `docker compose exec backend python manage.py close_resolved --days 5`. Agende essa execução diariamente.
- Superusuário: `docker compose exec backend python manage.py createsuperuser`
- Lint e build do frontend: `cd frontend; npm run lint; npm run build`

Os segredos ficam no `.env`, ignorado pelo Git. O `.env.example` contém só valores de exemplo.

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
