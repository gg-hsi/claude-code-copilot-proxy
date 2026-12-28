#!/bin/sh
# Builds the CA bundle LiteLLM uses for outbound TLS, then starts the command.
#
# Corporate TLS inspection re-signs traffic to GitHub Copilot with a root CA that exists only in
# the host's trust store. Export that root as PEM (.pem or .crt) into services/proxy/corp-ca/;
# it is appended to the Debian system bundle. The directory may be empty.
set -eu

bundle=/tmp/ca-bundle.pem
cat /etc/ssl/certs/ca-certificates.crt > "$bundle"
for cert in /corp-ca/*.pem /corp-ca/*.crt; do
    [ -f "$cert" ] || continue
    printf '\n' >> "$bundle"
    cat "$cert" >> "$bundle"
done
export SSL_CERT_FILE="$bundle"

exec "$@"
