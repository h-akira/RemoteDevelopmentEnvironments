#!/usr/bin/env bash
# Check the Docker inside a running development container on the VM, over SSH.
# Usage: tests/container_docker_check.sh <project>
set -euo pipefail

project=${1:?"usage: $0 <project>"}
ssh "$project" 'timeout 110 bash -s' <<'REMOTE'
set -euo pipefail
# bash reads this script from stdin, so read all of it before a command can take the rest.
main() {
work=$(mktemp -d /workspace/.docker-check.XXXXXX)
cd "$work"
trap 'docker compose down --timeout 1 > /dev/null 2>&1; docker image rm docker-check > /dev/null 2>&1; cd /; rm -r "$work"' EXIT

echo page > index.html
printf 'FROM busybox:1.37\nRUN echo built > /result\nCMD ["cat", "/result"]\n' > Dockerfile
cat > compose.yaml <<'YAML'
name: docker-check
services:
  web:
    image: busybox:1.37
    command: httpd -f -h /site
    volumes: ["./:/site"]
    ports: ["127.0.0.1::80"]
  peer:
    image: busybox:1.37
    command: sleep 300
YAML

test "$(docker run --rm busybox:1.37 echo run)" = run
docker build --quiet --tag docker-check . > /dev/null
test "$(docker run --rm docker-check)" = built
docker compose up --detach > /dev/null 2>&1
sleep 1
# The published port and a mounted directory of /workspace, then the names of a compose network.
test "$(curl -fsS "http://$(docker compose port web 80)/index.html")" = page
test "$(docker compose exec -T peer wget -qO- http://web/index.html)" = page
docker compose exec -T web sh -c 'echo inner > /site/written'
test "$(cat written)" = inner
echo "Docker: OK"

# Neither this container nor the ones inside it may reach the VM itself.
gateway=$(python3 -c 'import socket, struct
route = next(line.split() for line in open("/proc/net/route") if line.split()[1] == "00000000")
print(socket.inet_ntoa(struct.pack("<L", int(route[2], 16))))')
check() {
  if timeout 4 bash -c "exec 3<>/dev/tcp/$1/$2" 2> /dev/null; then echo "$1:$2 is reachable" >&2; return 1; fi
  if docker run --rm busybox:1.37 nc -z -w 3 "$1" "$2" 2> /dev/null; then echo "$1:$2 is reachable from inside" >&2; return 1; fi
}
check 169.254.169.254 80 & metadata=$!
check "$gateway" 22 & host=$!
wait "$metadata"
wait "$host"
docker run --rm busybox:1.37 nc -z -w 5 github.com 443
echo "Network: OK"
}
main < /dev/null
REMOTE
