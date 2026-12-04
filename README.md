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
- Fechamento automático: o serviço `scheduler` roda `close_resolved` uma vez por dia (prazo em `AUTO_CLOSE_DAYS`, padrão 5). Para rodar na hora: `docker compose exec backend python manage.py close_resolved --days 5`.
- Superusuário: `docker compose exec backend python manage.py createsuperuser`
- Lint e build do frontend: `cd frontend; npm run lint; npm run build`

Os segredos ficam no `.env`, ignorado pelo Git. O `.env.example` contém só valores de exemplo.

## Algoritmos de triagem e duplicidade

Implementação do relatório de algoritmos do projeto, em `backend/tickets/algorithms.py`. As quatro rotas são restritas a técnicos e administradores e podem ser testadas pelo Swagger:

- **Heap (fila de prioridade):** `GET /api/v1/tickets/priority-queue/?limit=10` devolve a fila de atendimento montada com heap. Chamados que ainda precisam de atendimento vêm primeiro, ordenados pela prioridade final (Crítica, Alta, Média, Baixa); na mesma prioridade, o mais recente aparece antes. Resolvidos, fechados e cancelados ficam no fim. Cada item traz `queue_position`. O parâmetro `limit` aceita de 1 a 50 (padrão 10).
- **Sugestões de duplicidade:** `GET /api/v1/tickets/duplicate-candidates/?limit=10&min_score=0.3` compara título e descrição dos 200 chamados ativos mais recentes pelo coeficiente de Jaccard e devolve os pares mais parecidos, com as palavras em comum. Pares que já estão no mesmo grupo não aparecem. As sugestões nunca são confirmadas automaticamente.
- **Union-Find:** `POST /api/v1/tickets/{id}/confirm-duplicate/` com `{"duplicate_ticket_id": 123}` confirma que o chamado 123 é duplicado do chamado `{id}`. A API recusa o mesmo chamado nos dois lados, chamado inexistente, chamado indicado como duplicado que já esteja resolvido, fechado ou cancelado, e chamados que já estejam no mesmo grupo. `GET /api/v1/tickets/duplicate-groups/` retorna os grupos conectados, calculados com Union-Find com compressão de caminho e união por tamanho.

Cada confirmação fica registrada no histórico dos dois chamados e na auditoria. As ligações são preservadas: o Django Admin só permite consultá-las. No frontend, as três rotas ficam na página **Triagem** (`/triagem`), disponível para técnicos e administradores.

As migrações são aplicadas automaticamente quando o container do backend inicia:

```powershell
docker compose up -d --build
```

## Cópias de segurança

O serviço `backup` (imagem do PostgreSQL) executa `scripts/backup.sh` a cada `BACKUP_INTERVAL_HOURS` horas (padrão 24):

- `backups/chamar_AAAAMMDD_HHMMSS.dump`: banco no formato custom do `pg_dump`, conferido com `pg_restore --list` antes de ser aceito;
- `backups/anexos_AAAAMMDD_HHMMSS.tar.gz`: anexos dos chamados;
- cópias com mais de `BACKUP_KEEP_DAYS` dias (padrão 14) são apagadas.

A pasta `backups/` fica no computador, fora dos volumes do Docker, e não é versionada. Copie-a também para outro disco ou serviço.

Cópia imediata: `docker compose exec backup sh /scripts/backup.sh`

Restauração (tudo ou nada, em uma única transação):

```powershell
docker compose stop backend scheduler
docker compose run --rm restore /backups/chamar_AAAAMMDD_HHMMSS.dump /backups/anexos_AAAAMMDD_HHMMSS.tar.gz
docker compose start backend scheduler
```

## Notificações por e-mail

Abertura, atribuição, mudança de status (incluindo o fechamento automático) e comentários geram e-mail para os envolvidos. Quem executou a ação não recebe aviso, e usuários inativos ou anonimizados nunca recebem. Por padrão as mensagens aparecem em `docker compose logs backend` (backend de console). Para enviar de verdade, configure `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` e as variáveis `EMAIL_*` no `.env`. `NOTIFICATIONS_ENABLED=0` desliga os avisos. O e-mail de recuperação de senha traz um link para `/redefinir-senha`, montado com `FRONTEND_URL`.

## Lixeira e auditoria

- Técnicos e administradores excluem chamados pelo detalhe do chamado. A exclusão é lógica, e o botão **Lixeira** da lista mostra os excluídos, com a opção de restaurar (`GET /api/v1/tickets/?excluidos=1`).
- Administradores consultam a trilha de auditoria em **Auditoria** (`/gestao/auditoria`). As telas administrativas ficam em `/gestao/` porque `/admin/` pertence ao Django Admin.

## Testes automatizados

O backend tem 250 testes (Django `TestCase`/DRF `APITestCase`), que rodam contra um PostgreSQL de verdade:

```powershell
docker compose exec backend python manage.py test
```

Sem Docker: crie um ambiente com as dependências de `pyproject.toml`, aponte as variáveis `POSTGRES_*` para um PostgreSQL local e rode `python manage.py test` na pasta `backend`. Para o frontend sem Docker, use `$env:VITE_PROXY_TARGET="http://127.0.0.1:8000"; npm run dev`.

## Segurança do repositório

O arquivo `.env` chegou a ser versionado em commits antigos. Ele foi retirado do controle de versão, mas continua no histórico do Git. Por isso, **troque todas as senhas e chaves** que estavam nele: `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY`, `INITIAL_USER_PASSWORD` e `AUDIT_IP_SALT`.
