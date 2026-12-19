// Local Jenkins pipeline for private PR #15. The host Docker daemon provides
// isolated Node/Python/PostgreSQL containers; Jenkins itself stays on loopback.
// Use a separate trusted build agent before exposing Jenkins to other users.
pipeline {
    agent any
    options {
        disableConcurrentBuilds()
        timeout(time: 45, unit: 'MINUTES')
    }
    environment {
        JENKINS_WS_VOLUME = 'nhom24-jenkins_jenkins_workspace'
        CI_NET = 'nhom24-jenkins-ci'
    }
    stages {
        stage('Verify source and Docker') {
            steps {
                sh '''
                    set -eu
                    git log -1 --oneline
                    test "$(git rev-list --count HEAD)" -gt 0
                    docker info >/dev/null
                    docker network inspect "$CI_NET" >/dev/null 2>&1 || docker network create "$CI_NET"
                '''
            }
        }
        stage('Gitleaks / full Git history') {
            steps {
                sh '''
                    set -eu
                    docker run --rm --user "$(id -u):$(id -g)" \
                        --volume "$JENKINS_WS_VOLUME:/var/jenkins_home/workspace" \
                        -w "$WORKSPACE" ghcr.io/gitleaks/gitleaks:v8.30.1 \
                        git . --config .gitleaks.toml --redact=100
                '''
            }
        }
        stage('Frontend / typecheck-test-build') {
            steps {
                sh '''
                    set -eu
                    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
                        --volume "$JENKINS_WS_VOLUME:/var/jenkins_home/workspace" \
                        -w "$WORKSPACE/frontend" node:22-bookworm \
                        sh -ec 'npm ci && npm run typecheck && npm test && npm run build'
                '''
            }
        }
        stage('Python / unit-integration-PostgreSQL') {
            steps {
                sh '''
                    set -eu
                    docker run --detach --rm \
                        --name "nhom24-pg-$BUILD_NUMBER" \
                        --network "$CI_NET" \
                        -e POSTGRES_USER=postgres -e POSTGRES_DB=postgres \
                        -e POSTGRES_HOST_AUTH_METHOD=trust \
                        postgres:17
                    ready=0
                    for i in $(seq 1 40); do
                        if docker exec "nhom24-pg-$BUILD_NUMBER" pg_isready -U postgres -d postgres >/dev/null 2>&1; then
                            ready=1
                            break
                        fi
                        sleep 2
                    done
                    test "$ready" = 1
                    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
                        --volume "$JENKINS_WS_VOLUME:/var/jenkins_home/workspace" \
                        --network "$CI_NET" \
                        -w "$WORKSPACE" \
                        -e UC01_TEST_ADMIN_DSN="postgresql://postgres@nhom24-pg-$BUILD_NUMBER:5432/postgres" \
                        -e LANGSMITH_TRACING=false \
                        python:3.12-slim \
                        sh -ec "python -m venv /tmp/nhom24-venv && /tmp/nhom24-venv/bin/pip install -q -e ./db-tools -e './backend[test]' -r data/ingestion/requirements.txt && mkdir -p _local && /tmp/nhom24-venv/bin/python -m pytest backend/tests db-tools/tests tests data/ingestion/test_ingestion.py -q -ra --strict-markers --junitxml=_local/pytest.xml"
                '''
            }
        }
    }
    post {
        always {
            sh '''
                docker rm --force "nhom24-pg-$BUILD_NUMBER" >/dev/null 2>&1 || true
            '''
            junit allowEmptyResults: true, testResults: '_local/pytest.xml'
            archiveArtifacts allowEmptyArchive: true, artifacts: '_local/pytest.xml'
        }
    }
}
