#!/usr/bin/env bash
echo "=== bash info ==="
echo "bash: $BASH_VERSION"
echo "DOCKER_HOST: [$DOCKER_HOST]"
echo "DOCKER_CONTEXT: [$DOCKER_CONTEXT]"
echo "PATH=$PATH"
echo "which docker:"
command -v docker || echo "docker not found"
echo "which docker-compose:"
command -v docker-compose || echo "docker-compose not found"
echo "=== docker version ==="
docker version 2>&1 | head -20
echo "=== docker compose version ==="
docker compose version 2>&1 | head -5
