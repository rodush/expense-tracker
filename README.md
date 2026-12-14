# Expense Categorizer

Expense Categorizer turns monthly ABN AMRO transaction exports into a persistent household expense ledger. It assigns each expense a category and a person, skips records already imported, and lets you browse spending history across all uploads.

The repository contains a Svelte frontend in [`frontend/`](./frontend/) and a
FastAPI backend in [`app/`](./app/), deployed together as a Docker container.

## Tech stack

- Python + FastAPI + SQLAlchemy for backend and persistence
- Svelte 5+ (not SvelteKit) for the frontend, with Vite for building and the
  frontend test/check tools declared in `frontend/package.json`
- PicoCSS for styling
- SQLite by default; PostgreSQL is supported for hosted deployments
- GitHub Actions as a CI/CD server (runs the frontend, Python checks, and Docker image build on pull requests)

## Contribution

### Prerequisites

In order to contribute to the project, you need to have the following ecosystem:
- Python v3.14+
- Node.js 24.15+ and npm
- uv (Install as per your OS way)
- git (Install as per your OS way)
- github cli tool [gh](https://cli.github.com/)
- [trufflehog](https://github.com/trufflesecurity/trufflehog)
- [Github Agentic Workflows](https://github.com/github/gh-aw) extension
- Docker container. We use [podman](https://podman.io/)

## Run locally

This runs the app directly on your machine and does not require Docker,
Podman, or PostgreSQL. The SQLite `DATABASE_URL` below stores data in
`expense-tracker.db` in the project directory.

### Environment variables

Create a `.env` file (`cp .env.example .env`) or export the following variables:

```bash
export GEMINI_API_KEY=YOUR_GEMINI_API_KEY
export CATEGORIES=Food,Transport,Utilities,Shopping,Other
export FALLBACK_CATEGORY=Other
export TRANSACTION_DATE_FORMAT=%Y%m%d
export WHO_RULES='[{"contains":"card ending 1234","who":"Alex"}]'
export WHO_UNMATCHED_LABEL=General
export DATABASE_URL=sqlite:///./expense-tracker.db
export LOG_LEVEL=INFO
export LOG_FORMAT=json
export ALLOWED_HOSTS='localhost,127.0.0.1,[::1]'
```

`CATEGORIES` is the starting category list. `FALLBACK_CATEGORY` names the
starting category for expenses that cannot be categorized; it must be one of
`CATEGORIES`. Categories can be added, renamed, and removed in the web UI, and
renaming one also renames it on saved expenses. The fallback category can be
renamed but not removed. From the first change on, the saved list and its
fallback replace both settings, and editing them has no effect. To go back to
the configured list, see the
[database guide](./docs/database.md#category-list).

`ALLOWED_HOSTS` lists the host names, without ports, under which the app may be
reached; it defaults to the loopback names shown above. Private IP addresses such
as `192.168.1.20` are always accepted. Requests for any other name are refused
with HTTP 400, so add names such as `mymachine.local` or a VPN name if you use
them. See [Access from other devices](#access-from-other-devices).

### Build and run applications

1. Build the frontend (from `frontend` subfolder):

```sh
cd frontend
npm ci
npm run build
```

2. Run database migrations (from the root of the project):

```sh
cd ..
uv sync --group migration
uv run alembic upgrade head
```

3. Start FastAPI (from the repository root):

```sh
uv run fastapi dev
```

Website will open at:

```text
http://127.0.0.1:8000
```

You can just click the link in TUI, and default web browser will open the page.

## Run with containers (PostgreSQL)

The Compose setup runs the app and PostgreSQL in separate containers. It keeps
PostgreSQL data in a named volume and waits for the database to become healthy.
Alembic migrations are run explicitly from the project environment before the
app starts; the runtime image does not contain migration tooling.

1. Copy the example environment file and edit it as needed:

   ```sh
   cp .env.example .env
   ```

   Supply the Gemini key through your shell environment, not `.env`. For
   example, export it in the terminal before starting or recreating the app:

   ```sh
   read -rsp "Gemini API key: " GEMINI_API_KEY
   export GEMINI_API_KEY
   printf '\n'
   ```

   Compose forwards this shell variable to the app container. Keep it exported
   in the same terminal when running `podman compose up`; if the app container
   already exists, recreate it to update its environment:

   ```sh
   podman compose up -d --no-build --force-recreate app
   ```

   Unset it when you no longer need it in the current shell with
   `unset GEMINI_API_KEY`. If the key is not set, the app uses the local
   categorization fallback. The example PostgreSQL password is for local
   development only; replace it if the database will be reachable outside your
   machine. Keep `.env` private and do not commit it. For host-side migrations,
   `DATABASE_URL` must use `127.0.0.1` and the published PostgreSQL port; the
   example file is already configured that way. If you have an older `.env`,
   change `DATABASE_URL` to
   `postgresql+psycopg://expense_tracker:local-dev-password@127.0.0.1:5432/expense_tracker`.
   Keep its username and password in sync with `POSTGRES_USER` and
   `POSTGRES_PASSWORD`. The app container gets its separate Compose-network
   URL automatically.

2. Start PostgreSQL from the repository root:

   ```sh
   podman compose up -d db
   podman compose ps
   ```

   The database is published on `127.0.0.1:5432` by default so host-side
   migration commands can connect to it. Confirm the `db` service is healthy
   before running the migration. Set `POSTGRES_PORT` in `.env` to use another
   local port.

3. From the project root, install the locked Python dependencies and apply
   migrations to that PostgreSQL database:

   ```sh
   uv sync --group migration
   uv run alembic upgrade head
   ```

   `DATABASE_URL` in `.env` points the host-side migration command at the
   published database port. If you change `POSTGRES_PORT`, update the port in
   `DATABASE_URL` to match. The database username and password in that URL
   must match `POSTGRES_USER` and `POSTGRES_PASSWORD`.

4. Build and start the application:

   ```sh
   podman build --format docker -t expense-categorizer:local .
   podman compose up -d --no-build app
   ```

   The app container uses `db:5432` on the Compose network; host-side Alembic
   uses `127.0.0.1` and the published port. On subsequent schema updates, run
   `uv run alembic upgrade head` from the project root before deploying the
   updated app image.

5. Open [http://127.0.0.1:8000](http://127.0.0.1:8000). To use another host
   port, set `APP_PORT` in `.env`; the app remains available on port 8000
   inside the container.

Useful commands:

```sh
podman compose ps
podman compose logs -f app
podman compose down
```

Stopping the containers does not remove the PostgreSQL data volume. To
permanently delete the database and all imported expense data, run
`podman compose down -v`.

## Deployment

The application listens on `0.0.0.0` in the container and uses the `PORT`
environment variable (default `8000`).

Build and run a production image with:

For deployment, set `DATABASE_URL` in the runtime environment to the durable
database used by the migration job. Do not rely on the image's default
container-local SQLite database for persistent production data.

```sh
docker build -t expense-categorizer .
docker run --rm -p 127.0.0.1:8000:8000 \
  -e DATABASE_URL \
  -e ALLOWED_HOSTS \
  -e CATEGORIES=Food,Transport,Utilities,Shopping,Other \
  -e GEMINI_API_KEY=YOUR_GEMINI_API_KEY \
  expense-categorizer
```

Apply database migrations as a separate deployment step, using a migration
job or release task with the same database configuration as the app. In CI/CD,
that job should check out the release's migration files, install the project's
migration group (`uv sync --locked --no-dev --group migration`), and run
`uv run alembic upgrade head` with `DATABASE_URL` supplied from the deployment's
secret store. Gate the app rollout on the migration job succeeding, and
coordinate so only one job migrates a database at a time. Do not run
migrations automatically in each application container's startup command.

### Access from other devices

By default the app is reachable only from the machine it runs on (the "server"
below), at `http://localhost:8000`. There are two ways to use it from a phone or
another computer:

| | Local network access | SSH tunnel |
|---|---|---|
| Who can open the app | Every device on the network | Only people who can log in to the server |
| Traffic encrypted | No (plain HTTP) | Yes |
| Setup on each device | None, just a browser | An SSH client |

The app has **no login**. Anyone who can open it can read, upload and change your
expenses, and add, rename or remove categories.

Both need the server's IP address on your network. Find it with `hostname -I` on
Linux or `ipconfig getifaddr en0` on macOS; it usually looks like
`192.168.x.y` or `10.x.y.z`. Your router may assign a different one later, so
reserve the address in the router's settings if you want a stable bookmark.

#### Local network access

Use this only on a network where you trust every device. Do not forward the port
from your router to the internet.

1. Make the app listen on the network.
   - With Compose, set this in `.env`:

     ```sh
     APP_BIND_ADDRESS=0.0.0.0
     ```

     then recreate the container:

     ```sh
     podman compose up -d --no-build --force-recreate app
     ```

     If you changed the code since the last build, rebuild the image first (see
     [Run with containers](#run-with-containers-postgresql)).
   - Without containers:

     ```sh
     uv run fastapi run --host 0.0.0.0
     ```

2. On any device on the same network, open `http://<server-ip>:8000`.

To go back to local-only access, remove `APP_BIND_ADDRESS` and recreate the
container, or start the app without `--host`.

#### SSH tunnel

The app keeps listening on the server only, so no setting changes. The server
needs an SSH server running.

- **macOS, Linux, or Windows:** run this, leave it running, and open
  `http://localhost:8000`:

  ```sh
  ssh -N -L 8000:127.0.0.1:8000 <user>@<server-ip>
  ```

  If port 8000 is already used on your computer, change the first number, for
  example `-L 8001:127.0.0.1:8000`, and open `http://localhost:8001`.
- **Android:** in an SSH client such as ConnectBot, add the host
  `<user>@<server-ip>`, add a *Local* port forward with source port `8000` and
  destination `127.0.0.1:8000`, connect, and open `http://localhost:8000` in the
  browser.

To reach the server from outside your network, run the same tunnel over a private
VPN. Do not use a public tunnelling service: it would put an app without a login
on the internet.

#### If it does not work

| Symptom | Cause and fix |
|---|---|
| The browser or SSH times out | A firewall on the server blocks the port (`8000`, or `22` for SSH). Allow it from your local network. Also check that the device is not on a guest Wi-Fi. |
| Connection refused | The app is not running, or it is still listening on `localhost` only (step 1 above). |
| `Invalid host header` | You opened the app by a name rather than an IP address. Add the name to `ALLOWED_HOSTS` and restart. |

### NOTE on Podman

When building container with `podman`, you might get warning:

> WARN[0092] HEALTHCHECK is not supported for OCI image format and will be ignored. Must use `docker` format

The right command is:

```sh
podman build --format docker -t expense-categorizer .
```

The image builds the frontend with the locked npm dependencies and uses the
locked Python dependencies from `uv.lock`. It does not enable Uvicorn's
development reload mode, runs as an unprivileged user (UID `10001`), and
includes a Docker health check. A SQLite database on a mounted volume must be
writable by that user. Use `GET /health` for liveness and `GET /ready` for
readiness monitoring: the latter answers `503` until the database is reachable
and migrated. Neither replaces an external load balancer or process supervisor.

This release has no authentication or dataset ownership enforcement. Run it only
on a trusted private network for one household, and never expose it to the
internet or a public reverse proxy. Compose and the Docker command above publish
the app on host loopback only; see [Access from other
devices](#access-from-other-devices) to change that or to tunnel in. Keep
container networks private as well: containers on the same network can reach the
app directly. Public deployment requires account authentication and object
ownership checks first (milestone 5).

For a private server deployment, terminate TLS at the reverse proxy, pass secrets
through the hosting platform's secret store rather than an image or committed
file, and forward traffic only after `/ready` returns `200`. Set
`LOG_FORMAT=json` for structured logs and configure `LOG_LEVEL` according to
the platform's logging policy. Set `DATABASE_URL` to a durable database and
apply Alembic migrations before serving traffic.
SQLite is the default for local and single-host deployments;
see the database guide before choosing a multi-host deployment database.

Database setup, migrations, production configuration, backup/restore, and
current expense/download retention behavior are documented in
[`docs/database.md`](./docs/database.md).

## CI/CD

Once code is pushed to remote Github repository and pull-request is opened,
the corresponding workflow of Github Actions is triggered.

Workflow perform frontend linting, formatting verification, tests, Svelte diagnostics,
and the production build for every pull request and for pushes to `master`.
Run `npm run format` from `frontend/` to apply Prettier formatting. ESLint uses
the official Svelte plugin with its recommended rules. Prettier is configured
to keep Svelte template text wrapping readable. The test suite does not require
a Gemini API key; external
categorization is covered with deterministic fallbacks and mocks.

The release gate also includes API contract tests
for category-only, person-only, combined, multi-value, invalid-filter,
unknown-import, malformed-amount, negative-amount, and empty-result cases.
Manually verify upload initialization, filter reset, loading/error/empty
states, chart/table/download consistency, and safe text rendering of uploaded
descriptions.

## TODO

- [] Account settings
- [x] Ability to manually configure categories
- [] Ability to manually configure "who" rules in the Account
- [x] Ability to overwrite, manually change the pre-assigned category
- [x] Rename a category, including on saved expenses
- [] Ideally, integration with the Bank API, but it's not feasible as requires PSD compliance.
- [] Re-use build artifact, or consider not running build as part of PR, only type checking.
