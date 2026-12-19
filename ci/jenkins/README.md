# Jenkins CI on Windows / Docker Desktop (Nhóm 24)

This is a **localhost-only development Jenkins controller** for the private repository. It runs the same frontend, Gitleaks and PostgreSQL integration checks as PR #15, but uses its own `Jenkinsfile`, Docker and local Jenkins storage rather than GitHub-hosted Actions billing.

## Setup

Requirements: Docker Desktop with Linux containers, and a working local checkout of PR #15.

1. Create a private folder **outside this Git repo**, e.g. `$HOME\.nhom24-jenkins`. Create `admin-password` there containing a unique random password. Never commit or share that password.
2. From the repo root in PowerShell:

```powershell
$env:JENKINS_LOCAL_CONFIG = Join-Path $HOME '.nhom24-jenkins'
$env:DOCKER_SOCKET_GID = '0' # override with the actual socket GID if it differs
docker compose -f ci/jenkins/compose.yaml up -d --build
```

Open **http://127.0.0.1:8088** (username `admin`, password in your local `admin-password` file). The initial `nhom24-pr15-ci` pipeline is automatically created and run when first initialized. It polls the **currently checked-out local Git repository** at `/source` every ~5 minutes, so new local commits and pulls can trigger another build.

The configured job uses a read-only mount of the local repository and explicitly permits Jenkins GitSCM local checkout, which must only be used for a trusted local source. It **does not fetch private GitHub PRs directly**, nor does it send status to GitHub. Full GitHub automatic PR CI requires configuring GitHub Branch Source/GitHub credentials and webhook or an authenticated poller. Jenkins build results are visible on the local Jenkins instance.

## Pipeline stages

- Full-history Gitleaks scan (uses `.gitleaks.toml`).
- Node.js 22 frontend: `npm ci`, typecheck, Vitest, production build.
- Python 3.12: unit + API/worker + PostgreSQL 17 integration tests in a disposable database container. Only Windows-specific tests may skip on Linux.
- JUnit report is published in Jenkins. PostgreSQL test container is force-removed even if tests fail.

Security: Port 8088 is bound to 127.0.0.1. Test containers run as non-root and mount only the dedicated Jenkins workspace volume, not the controller's settings volume or Docker socket. The Jenkins controller itself still has access to the host Docker socket, **equivalent to administrator/root capabilities**. Do not make this Jenkins instance publicly accessible, accept untrusted PR code, or store unrelated secrets in its build environment. Use isolated build agents, dedicated credentials and appropriate hardening for team-wide or public deployments. `POSTGRES_HOST_AUTH_METHOD=trust` applies **only to the disposable, private CI network database**. It is not production database configuration.

## Operations

```powershell
# From the repo root (and with JENKINS_LOCAL_CONFIG set)
docker compose -f ci/jenkins/compose.yaml ps
docker compose -f ci/jenkins/compose.yaml logs --tail=100 jenkins
docker compose -f ci/jenkins/compose.yaml stop
docker compose -f ci/jenkins/compose.yaml start
```

Do not run `docker compose down -v` unless deliberately deleting Jenkins settings and build history. Jenkins data persists in the named Docker volume. A one-shot `workspace-init` service grants the unprivileged Jenkins user access to its separate workspace volume.
