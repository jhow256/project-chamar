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
- Fechamento automático: `docker compose exec backend python manage.py close_resolved --days 5`. Agende essa execução diariamente.
- Superusuário: `docker compose exec backend python manage.py createsuperuser`
- Lint e build do frontend: `cd frontend; npm run lint; npm run build`

Os segredos ficam no `.env`, ignorado pelo Git. O `.env.example` contém só valores de exemplo.
