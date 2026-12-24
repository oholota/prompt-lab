#!/bin/sh
# Corporate TLS inspection without a rebuild: at every start, each *.crt in docker/certs/
# of the mounted repository is added to the container's trust store (the openai SDK uses it).
if ls /workspace/docker/certs/*.crt >/dev/null 2>&1; then
  cp /workspace/docker/certs/*.crt /usr/local/share/ca-certificates/course/
  update-ca-certificates >/dev/null 2>&1 || echo "warning: could not add the certificates in docker/certs" >&2
fi
exec "$@"
