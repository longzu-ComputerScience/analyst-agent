FROM jenkins/jenkins:lts-jdk21
USER root
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
USER jenkins
RUN git config --global --add safe.directory /source && git config --global --add safe.directory /source/.git
RUN jenkins-plugin-cli --plugins "workflow-aggregator git junit pipeline-stage-view"
COPY --chown=jenkins:jenkins init.groovy /usr/share/jenkins/ref/init.groovy.d/01-nhom24.groovy
