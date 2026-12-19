// CI for every branch (multibranch job audio-cleaning-service-ci). Only main publishes and promotes.
// The agent has no Python: lint, types and tests run in the Dockerfile's `test` stage.
pipeline {
    agent { label 'nahuatl-maven' }
    options {
        timestamps()
        disableConcurrentBuilds()
        timeout(time: 45, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20', artifactNumToKeepStr: '10'))
    }
    environment {
        APP = 'audio-cleaning-service'
        IMAGE_REPOSITORY = 'israelhf24/audio-cleaning-service'
    }
    stages {
        stage('Prepare') {
            steps {
                script {
                    env.BUILD_SHA = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    env.IMAGE_REF = "${env.IMAGE_REPOSITORY}:sha-${env.BUILD_SHA}-build-${env.BUILD_NUMBER}"
                }
                sh 'sh ci/prepare-tools.sh && docker info --format "{{.ServerVersion}}"'
            }
        }
        stage('Source security scan') {
            steps { sh 'sh ci/security.sh source' }
        }
        stage('Lint, types and tests') {
            steps { sh 'docker build --pull --target test --tag "$APP-test:$BUILD_NUMBER" .' }
            post {
                always { sh 'docker image rm "$APP-test:$BUILD_NUMBER" >/dev/null 2>&1 || true' }
            }
        }
        stage('Build image') {
            steps {
                sh '''docker build --pull \
                    --label "org.opencontainers.image.revision=$BUILD_SHA" \
                    --label "org.opencontainers.image.source=https://github.com/israel2403/$APP" \
                    --tag "$IMAGE_REF" .'''
            }
        }
        stage('Image scan') {
            steps { sh 'sh ci/security.sh image' }
        }
        stage('Container smoke test') {
            steps { sh 'sh ci/smoke-test.sh' }
        }
        stage('Publish image') {
            when { branch 'main' }
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub-identity-service',
                        usernameVariable: 'DOCKERHUB_USER', passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    sh '''#!/bin/sh
set -eu
set +x
DOCKER_CONFIG=$(mktemp -d)
export DOCKER_CONFIG
trap 'rm -rf "$DOCKER_CONFIG"' EXIT HUP INT TERM
printf '%s' "$DOCKERHUB_TOKEN" | docker login --username "$DOCKERHUB_USER" --password-stdin
docker push "$IMAGE_REF"
docker inspect --format '{{json .RepoDigests}}' "$IMAGE_REF" >build/ci-reports/published-digests.json
printf '%s\\n' "$IMAGE_REF" >build/ci-reports/published-image.txt
'''
                }
            }
        }
    }
    post {
        always {
            archiveArtifacts allowEmptyArchive: true, fingerprint: true, artifacts: 'build/ci-reports/**'
            script {
                if (env.IMAGE_REF) {
                    sh 'docker image rm "$IMAGE_REF" >/dev/null 2>&1 || true'
                }
            }
        }
        success {
            script {
                // The promotion job waits for this build to finish, then checks its artifacts.
                if (env.BRANCH_NAME == 'main') {
                    build job: "/staging/${env.APP}-promote", wait: false, parameters: [
                        string(name: 'CI_BUILD', value: env.BUILD_NUMBER),
                        string(name: 'GIT_COMMIT', value: env.BUILD_SHA),
                    ]
                }
            }
        }
    }
}
