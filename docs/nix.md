# Reproducible development with Nix

Nix supplies the project's Python interpreter, development tools, PostgreSQL with
pgvector, and Temporal development server. You do not need a system Python or
Docker for this workflow.

## What is pinned?

- `flake.lock` pins Nixpkgs, which determines Python, uv, native libraries, and
  service binaries (including their transitive Nix dependencies).
- `uv.lock` pins the Python dependency graph and records distribution hashes.

Development dependencies, including the editable project's build tools, are
installed from the lock. Registry dependencies must have compatible wheels:
the shell refuses source-build fallback rather than resolving extra, unlocked
build dependencies. The local project itself remains editable.

The flake exposes outputs for x86-64 and ARM64 Linux and macOS. Runtime
verification is performed on the development host; availability of an output
does not mean every platform has been integration-tested.

Keep both lockfiles in version control. Normal development must not regenerate
them. Dependencies are repeatable for the same supported platform; this is not a
claim of bit-for-bit identical running systems across Linux and macOS. Your OS
kernel, local database contents, secrets, remote APIs, and externally hosted LLMs
are not pinned. The existing Docker Compose workflow is separate and is **not**
made reproducible by this flake.

## Install Nix once

Follow the [Nix installation instructions](https://nixos.org/download/), then
enable flakes by adding this line to `~/.config/nix/nix.conf` (create the directory
and file if needed; preserve any existing settings):

```ini
experimental-features = nix-command flakes
```

Open a new terminal after installation. The first development-shell entry can
download substantial dependencies; later entries reuse the Nix store and uv
cache. Initial downloads require network access.

## Enter the environment

From the repository root:

```sh
nix develop
```

Run project commands inside this shell. Re-enter with `nix develop` in each new
terminal; leave with `exit`. Do not run `pip install` or an unlocked dependency
update to fix a missing package: add the dependency and deliberately update its
lock instead.

### Keep your own shell

`nix develop` opens Bash. To keep your configured zsh instead:

```sh
nix develop -c zsh
```

The environment activates first, then your interactive zsh starts with its
usual configuration, including the activated virtual environment and pinned
tools. The zsh binary itself is also the pinned Nix version. Typing `zsh`
inside an existing development shell has the same effect.

If you prefer automatic activation whenever you enter the directory, install
[direnv](https://direnv.net/), hook it into your zsh configuration, and create
an `.envrc` containing:

```sh
use flake
```

Then run `direnv allow` once. The `.direnv` state directory is already
Git-ignored.

Nix flakes in Git repositories only see files known to Git. When first adding
this setup, include its new files in your commit. To validate an untracked local
copy without staging it, use `nix develop path:.`.

## Secrets and application configuration

Create a local `.env` using the variables in the README's installation section.
The Django settings load it; the development shell must not execute it as shell
code. Do not commit `.env` or real credentials. At minimum, use your own
`DJANGO_SECRET_KEY` and loopback database/Temporal addresses for local work.

Use these database and Temporal values with the provided service helpers
(`vogon-django` already supplies them by default, so these lines are optional
unless you customize ports):

```dotenv
DJANGO_DB_HOST=127.0.0.1
DJANGO_DB_PORT=5432
DJANGO_DB_NAME=vogon
DJANGO_DB_USER=postgres
DJANGO_DB_PASSWORD=postgres
TEMPORAL_HOST=127.0.0.1:7233
```

OAuth and LLM credentials remain your responsibility. Tests mock Temporal and
use SQLite; using the running application additionally requires the local
services and migrations.

## Local services

### Start and stop everything at once

```sh
vogon-services up        # starts PostgreSQL + Temporal + Ollama, waits until ready
vogon-services status
vogon-services down      # stops all three; data is preserved
vogon-services logs [postgres|temporal|ollama|all]   # tail service logs (.dev/logs/)
```

`start` and `stop` also work as aliases for `up` and `down`. `up` is safe to
repeat. If a port is already occupied by a process this setup does not manage
(for example, your old Docker Compose stack), `up` leaves it alone and reports
it as external instead of starting a second instance; `down` only stops
processes this setup started.

### Ollama and models

The environment includes a pinned Ollama server from the official prebuilt
release tarball (no source compilation): CUDA-enabled on Linux, Metal-enabled
on macOS. The Linux tarball bundles NVIDIA's CUDA runtime libraries, whose
license you accept by using it. Because these are vendor binaries, the flake
pins them by exact URL and content hash rather than building from source; the
version matches the pinned release. On NixOS the binary needs
[`nix-ld`](https://wiki.nixos.org/wiki/Nix-ld) or patching; on common Linux
distributions and macOS it runs directly. The server serves from your existing
model cache at `~/.ollama/models`
(respecting `OLLAMA_MODELS` if you set it), so your Docker Compose Ollama
models are reused with no re-download:

```sh
vogon-ollama           # run the server in the foreground (also started by vogon-services up)
vogon-ollama models    # list cached models
vogon-ollama pull embeddinggemma nimble   # fetch only models that are missing
```

Model weights are downloaded from Ollama's registry and cached, not pinned by
Nix; the server binary and version are pinned by `flake.lock`. To identify a
specific model version, use an explicit tag such as `nimble:latest` or pull a
known digest. Do not run this server at the same time as the Docker Compose
Ollama: two servers should not share one model cache, and only one can use the
GPU efficiently. Stop the Compose Ollama first
(`docker compose stop ollama`), then `vogon-services up`. Use
`VOGON_OLLAMA_PORT` to change the API port, and point `LLM_BASE_URL`/`OLLAMA_*`
settings at the port you chose.

### Manual control (foreground)

The individual helpers remain available:

```sh
vogon-postgres init    # initialize persistent local data; safe to repeat
vogon-postgres start   # foreground server; Ctrl-C stops it
```

In a second terminal, enter `nix develop` and run:

```sh
vogon-temporal         # foreground development server; Ctrl-C stops it
```

Temporal listens at `localhost:7233`, with its UI at
<http://localhost:8233>. This is Temporal's SQLite-backed development server,
not a reproduction of the production deployment. PostgreSQL listens locally on
port 5432. Stop other services using these ports before starting the local ones.

If those ports are already occupied, set `VOGON_POSTGRES_PORT`,
`VOGON_TEMPORAL_PORT`, and/or `VOGON_TEMPORAL_UI_PORT` before launching the
helpers. Use the same values in each terminal and update `DJANGO_DB_PORT` and
`TEMPORAL_HOST` in `.env` to match. For example, a PostgreSQL port of 55432
requires both `export VOGON_POSTGRES_PORT=55432` in the service/setup shells and
`DJANGO_DB_PORT=55432` in `.env`.

In further Nix-shell terminals, run the application:

```sh
vogon-services status
vogon-django migrate
vogon-django createsuperuser
vogon-django runserver
```

`vogon-django` runs any `manage.py` command with defaults matching the local
cluster: database `127.0.0.1:5432` (database/user `vogon`/`postgres`, password
`postgres`), Temporal `127.0.0.1:7233`, and allowed hosts
`localhost,127.0.0.1`. Custom `VOGON_POSTGRES_PORT`/`VOGON_TEMPORAL_PORT`
values are honored automatically. These defaults are exported before Django
starts and therefore take precedence over `.env`; override one per command, for
example `DJANGO_DB_HOST=other vogon-django migrate`. Keep secrets such as
`DJANGO_SECRET_KEY`, LLM keys, and OAuth credentials in `.env`.

The additional processes each need their own terminal and Nix shell:

```sh
python -m services.grpc_server.main
python -m services.mcp_server.main
python -m services.temporal_workers.main
```

Local service data is persistent and ignored by Git. Do not delete it unless you
intend to lose local databases and workflows. A PostgreSQL major-version update
can require an explicit data migration; changing a lockfile does not migrate
stored data. Stop both services before changing service versions.

Data lives in `.dev/postgres` and `.dev/temporal.sqlite`. After stopping both
processes, moving `.dev` to a backup location and repeating initialization gives
you a clean local setup without deleting the backup.

These are **local development services**, not hardened deployments. PostgreSQL
uses trust authentication for local connections; other users on the same machine
can access it without a password. Temporal's dev server is unauthenticated. Both
bind to loopback, but do not use this setup on a shared or untrusted machine, and
do not expose the ports through a tunnel. Setup creates a local superuser and
must not be pointed at an existing production database.

## Checks and intentional updates

Inside the development shell:

```sh
make ci
make test
```

The tests do not need local PostgreSQL or Temporal. To validate the Nix outputs:

```sh
nix flake check
```

For a local-service smoke test, run inside the shell:

```sh
bash nix/smoke.sh
# Also apply all Django migrations to the disposable test database:
VOGON_SMOKE_MIGRATE=1 bash nix/smoke.sh
# Also verify embeddinggemma and nimble exist in the real model cache:
VOGON_SMOKE_OLLAMA=1 bash nix/smoke.sh
```

This uses temporary service data and available loopback ports, then stops its
services and removes that temporary data. It does not reset your `.dev` data.

Update tools and services intentionally with `nix flake update`, then leave and
re-enter the shell to use the new versions. Update Python dependencies
intentionally with `UV_LOCKED=0 uv lock --upgrade`, then run
`vogon-dev-sync`. To change just one Python package, use
`UV_LOCKED=0 uv lock --upgrade-package PACKAGE` instead. The override is only for
this deliberate update command; leave locked mode enabled for ordinary work.
Review and commit the resulting
lockfile changes, run the checks above, and verify migrations and service startup
before sharing an update. Python version changes belong in `flake.nix`, not in a
separately downloaded interpreter.

After changing the pinned interpreter, or if you already have a non-Nix `.venv`,
shell entry refuses to reuse it. Move that directory aside yourself (for example,
`mv .venv .venv.backup`, choosing a name that does not already exist), then
re-enter `nix develop`. This protects an existing environment from silent
replacement. The new environment is recreated from the locks.
