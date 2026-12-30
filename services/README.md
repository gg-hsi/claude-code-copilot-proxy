# ClaudeCodeProxy stack (services/)

This directory holds the containerized ClaudeCodeProxy stack that a Windows Scheduled Task starts when you log in: the Compose file, the proxy image build context, database backups and task logs. The PowerShell scripts that manage the task and the stack are in `src/scripts/pwsh/`.

## Contents

```
services/
├── README.md                   # This file
├── docker-compose/
│   ├── docker-compose.yml      # Defines the postgres, redis and proxy containers (project copilot-proxy)
│   └── rebuild-test.override.yml  # Kill order for the test stack of make proxy-rebuild only
├── proxy/
│   ├── Dockerfile              # Builds the LiteLLM proxy image
│   ├── entrypoint.sh           # Adds the corporate root CAs to the CA bundle, then starts the command
│   └── corp-ca/                # Optional corporate root CA files (.pem, .crt), mounted read-only at /corp-ca
│       └── .gitkeep            # Keeps the empty folder in git
├── backups/                    # Database dumps made by make proxy-rebuild (git-ignored)
└── logs/                       # Output of the task: one out log per day, plus error logs
    ├── ClaudeCodeProxy_YYYY-MM-DD.out.log   # Task and proxy output for the day
    └── ClaudeCodeProxy_YYYY-MM-DD.err.log   # Exceptions from the task script (only when one occurs)
```

## docker-compose/

`docker-compose.yml` is the Compose file for the stack. It uses the Compose project name `copilot-proxy`, and you run it from the repository root so Compose reads `.env`.

| Service | Image | Role | Storage |
|---|---|---|---|
| `postgres` | `postgres:17-alpine` | Database for the proxy | volume `postgres-data` |
| `redis` | `redis:8-alpine` | Redis for the proxy, password-protected | none |
| `proxy` | built from `proxy/` as `claude-copilot-proxy:local` | LiteLLM proxy, HTTPS on port 443 in the container | volume `copilot-auth` |

- `proxy` starts only after `postgres` and `redis` report healthy.
- The proxy is published only on `127.0.0.1:PROXY_PORT`, so it is reachable from this machine only.
- All containers use the restart policy `unless-stopped`.
- The proxy's liveness probe calls `/health/liveliness` every 30 seconds.
- The proxy mounts from the host, read-only: `copilot-config.yaml` at the repository root (model list edits apply after a proxy restart), `corp-ca/`, and the certificate and key named in `.env`.
- The sysctl `net.ipv4.ip_unprivileged_port_start=443` lets the proxy's non-root user listen on port 443.

**Values the Compose file reads from `.env`:** `PROXY_PORT`, `PROXY_SSL_CERTFILE`, `PROXY_SSL_KEYFILE`, `LITELLM_MASTER_KEY`, `LITELLM_SALT_KEY`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `REDIS_PASSWORD`. Compose stops with an error if one is missing. `make setup` creates the generated ones. `STORE_MODEL_IN_DB` is optional and defaults to `False`. `NVIDIA_NIM_API_KEY` is optional and defaults to empty; the proxy needs it for the `nvidia_nim/` models in `copilot-config.yaml`.

**Volumes** (Compose prefixes the names with `copilot-proxy_`):
- `postgres-data`: the database files. `down -v` deletes this volume and the Copilot login, so never run it on the live project.
- `copilot-auth`: the GitHub Copilot token, at `/data/github-copilot/access-token`. Created by `make copilot-login`.

Useful commands (run from the repository root):

```powershell
podman compose --env-file .env -f services/docker-compose/docker-compose.yml ps
podman compose --env-file .env -f services/docker-compose/docker-compose.yml logs postgres
podman compose --env-file .env -f services/docker-compose/docker-compose.yml stop proxy postgres redis
```

The Compose file works with both Podman and Docker. The scripts call `podman compose`.

`rebuild-test.override.yml` sets `oom_score_adj` to 650 for the three services. Only `make proxy-rebuild` uses it, when it starts its test stack; `make check` validates it. See [Memory and kill order](#memory-and-kill-order).

## proxy/

**`Dockerfile`** builds the proxy image:
- Base image `python:3.14-slim-trixie`. LiteLLM and Prisma versions are pinned in the `ARG` lines, kept in step with `pyproject.toml`.
- Generates the Prisma client at build time. The image holds no project files and no secrets: the config and the database and proxy settings arrive at run time from `docker-compose/`.
- Runs as the non-root user `app`.
- Serves HTTPS on port 443 when `SSL_CERTFILE_PATH` and `SSL_KEYFILE_PATH` name mounted files, which the Compose file sets.
- Default command: `litellm --config /app/copilot-config.yaml --host 0.0.0.0 --port 443`.

**`entrypoint.sh`** runs before that command. It copies the system CA bundle to `/tmp/ca-bundle.pem`, appends every `*.pem` and `*.crt` file in `/corp-ca`, and points `SSL_CERT_FILE` at the result. Use this when corporate TLS inspection re-signs GitHub traffic: export the root CA from the host's trust store as PEM and put it in `corp-ca/`.

**`corp-ca/`** is empty by default, and the folder may stay empty. Git ignores everything in it except `.gitkeep`.

**Rebuilding the image:** the image is built only when it is missing. After a change under `proxy/`, run:

```powershell
make proxy-rebuild    # build, back up the database, test the image in a throwaway stack, then switch
make proxy-rollback   # switch back to the image the proxy ran before (claude-copilot-proxy:previous)
```

`proxy-rebuild` keeps or restores the running image if the new one does not become healthy. Neither target restores the database.

**Memory:** before building, `proxy-rebuild` stops when the Podman VM has less than 1.5 GiB of memory available, or when it cannot read the figure. Nothing is changed, and there is no override. SonarQube containers hold much of the VM's memory, so close the Claude Code sessions that use SonarQube and run it again. If none is running and it still stops, something else in the VM has grown; `make proxy-restart` frees memory the proxy has built up, and interrupts live sessions. A test stack that the kernel kills for memory makes the rebuild report "The new image did not become healthy", so check for kills (see [Memory and kill order](#memory-and-kill-order)) before blaming the image.

## backups/

`make proxy-rebuild` writes a database dump here before it switches the image:

- File name: `copilot-proxy-YYYYMMDD-HHMMSS.dump`
- Format: PostgreSQL custom format (`pg_dump -Fc`) of the `POSTGRES_DB` database. Restore it with `pg_restore`.
- Git ignores this folder. The dumps contain database contents, so keep them private.

## logs/

**Files:**
- `ClaudeCodeProxy_YYYY-MM-DD.out.log`: output of the task for that day. It holds the task script's messages, the `podman compose` output, and the proxy container's log (LiteLLM startup messages, requests and errors), copied while the proxy container runs. A restart on the same day appends to the same file.
- `ClaudeCodeProxy_YYYY-MM-DD.err.log`: exists only after the task script hits an exception. It holds the error line with a full timestamp.

**Format:** each line starts with `HH:mm:ss - `. ANSI color codes are removed, and the file is UTF-8. Example from the task log:

```
09:57:49 - [2026-12-29 09:57:49] [INFO] Cutoff date: 2026-12-22 00:00:00 (removing files older than this)
09:57:50 -  Container copilot-proxy-postgres-1 Starting
```

**Rotation:** a new file is created each day, named with that date. Each time the task starts, it deletes `ClaudeCodeProxy_*.log` files last written more than 7 days ago. To run that cleanup now, use `make cleanup-logs`.

**Viewing:**

```powershell
# Last 20 lines of today's log
Get-Content .\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Tail 20

# Follow today's log
Get-Content .\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Wait -Tail 10
```

## Startup and shutdown

**Startup.** The scheduled task runs `src/scripts/pwsh/make-start-wrapper.ps1` at logon, which:
1. Waits up to 10 minutes for Podman. If Podman still does not answer after 90 seconds, it starts the default Podman machine.
2. Deletes old logs (see Rotation above).
3. Runs `podman compose up -d proxy`. This also starts `postgres` and `redis` first, because `proxy` depends on them.
4. Copies the proxy container's log to `logs/` until the container stops.

**Stopping.** `make task-stop` stops the task and stops the `proxy` container. `postgres` and `redis` keep running. To stop the whole stack:

```powershell
podman compose --env-file .env -f services/docker-compose/docker-compose.yml stop proxy postgres redis
```

**Restarting.** `make proxy-restart` restarts only the `proxy` container and waits until its health check passes. Use it after changing `copilot-config.yaml` or `.env`. Live Claude Code sessions are interrupted while it restarts.

**Status.** `make task-status` shows whether the proxy is alive, whether it is connected to its database (`/health/readiness`), and the health of the database container.

## Memory and kill order

The Podman VM has no swap. When it runs out of memory, the Linux kernel kills the process with the highest score: its share of the VM's memory plus its `oom_score_adj`. The values below make SonarQube containers, not the proxy, die first. They do not stop the VM from running out of memory, and a session whose SonarQube container is killed loses its SonarQube tools.

| Containers | `oom_score_adj` | Set by |
|---|---|---|
| SonarQube, and any other container started with `podman run` | 1000 (killed first) | `containers.conf` in the VM, see below |
| Test stack of `make proxy-rebuild` | 650 | `docker-compose/rebuild-test.override.yml` |
| Live `postgres`, `redis` and `proxy` | 200 (killed last) | Docker Compose sends 0, and rootless Podman raises it to 200 |

- The test stack stays ahead of the live proxy while the live LiteLLM uses less than about 1.6 GiB.
- A second stack started by hand gets 200, the same as the live proxy, so it is not covered. Nor are image builds, whose value is unknown.
- The live containers' protection relies on Docker Compose, which `podman compose` runs here. A Compose tool that leaves the value unset would give them 1000.

**Set up** (once, and again after recreating the Podman machine). `<machine>` is the default machine shown by `podman machine list`.

1. Open a shell in the VM: `podman machine ssh <machine>`.
2. In `~/.config/containers/containers.conf`, add `oom_score_adj = 1000` under `[containers]`. If the heading is missing, add it first. A second `[containers]` heading breaks the file.
3. Open a new Claude Code session that starts SonarQube. When its container is up, run `cat /proc/$(pgrep -n java)/oom_score_adj` in the VM. Expect 1000. Containers that were already running keep their old value until their session restarts.
4. If it shows 200, run `systemctl --user restart podman.service` in the VM and check with another new session. Running containers are expected to keep running, but clients attached to them may lose their connection. Check `make task-status` afterwards.
5. If it still shows 200, restart the VM: `podman machine stop <machine>` (this stops the proxy and cuts every session), `podman machine start <machine>`, then `make task-start`.

To undo, remove the line.

**Check for kills**, in the VM:

```bash
sudo journalctl --since -14d | grep "Out of memory: Killed process"
```

Do not add `-k`, which shows only the current boot. Times are UTC. Each line ends with the `oom_score_adj` of the killed process: 200 is the live proxy (or a stack started by hand), 650 a test stack, 1000 a container started with `podman run`.

## Troubleshooting

**The endpoint does not respond.** Wait 30 to 60 seconds after logon, then:
1. Check the end of today's log (see Viewing).
2. Check the containers with the `ps` command above.
3. Check the proxy's status with `make task-status`.

**Postgres is not healthy.** Read its log with the `logs postgres` command above.

**Port in use.** Check whether another process holds `PROXY_PORT` (4444 by default): `netstat -an | findstr :<PROXY_PORT>`.

**Copilot login fails or has expired.** Run `make copilot-login`. To log in again, first delete the stored token: `podman exec <proxy container> rm /data/github-copilot/access-token`. Then restart the task with `make task-restart`.
