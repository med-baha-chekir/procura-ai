# Image Jenkins de la CI Procura AI : Jenkins LTS + tout ce dont les deux Jenkinsfiles ont besoin.
#  - client Docker (+ buildx) : le backend est construit et testé DANS son image Docker
#    (via le socket Docker de l'hôte), donc pas besoin de Python sur l'agent ;
#  - Node.js 22 : lint, build et tests Vitest du frontend ;
#  - sonar-scanner : analyse SonarQube des deux projets ;
#  - plugins + configuration Jenkins déclarés en code (plugins.txt, casc.yaml).

FROM node:22-bookworm-slim AS node
FROM docker:27-cli AS dockercli

FROM jenkins/jenkins:lts-jdk21

USER root

ARG SONAR_SCANNER_VERSION=6.2.1.4610

RUN apt-get update \
    && apt-get install -y --no-install-recommends unzip curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Node.js 22 (binaire officiel de l'image node)
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && node --version && npm --version

# Client Docker + plugins buildx (DOCKER_BUILDKIT=1) et compose (déploiement staging)
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=dockercli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
COPY --from=dockercli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

# kubectl (déploiement Kubernetes), binaire officiel vérifié par son empreinte SHA-256
ARG KUBECTL_VERSION=v1.37.0
RUN curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
    && echo "$(curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl.sha256")  /usr/local/bin/kubectl" | sha256sum -c - \
    && chmod +x /usr/local/bin/kubectl \
    && kubectl version --client

# sonar-scanner (archive officielle SonarSource, JRE inclus)
RUN curl -fsSL -o /tmp/scanner.zip \
        "https://binaries.sonarsource.com/Distribution/sonar-scanner-cli/sonar-scanner-cli-${SONAR_SCANNER_VERSION}-linux-x64.zip" \
    && unzip -q /tmp/scanner.zip -d /opt \
    && mv /opt/sonar-scanner-${SONAR_SCANNER_VERSION}-linux-x64 /opt/sonar-scanner \
    && ln -s /opt/sonar-scanner/bin/sonar-scanner /usr/local/bin/sonar-scanner \
    && rm /tmp/scanner.zip

# Plugins Jenkins
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt

# Configuration as Code + script d'initialisation de SonarQube
COPY casc.yaml /usr/share/jenkins/casc/casc.yaml
COPY sonar-init.sh /usr/local/bin/sonar-init.sh
RUN chmod +x /usr/local/bin/sonar-init.sh

ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/casc/casc.yaml \
    JAVA_OPTS="-Djenkins.install.runSetupWizard=false"

# Reste root : nécessaire pour utiliser le socket Docker monté depuis Docker Desktop.
# Acceptable pour une CI locale de développement, à ne pas reproduire en production.
