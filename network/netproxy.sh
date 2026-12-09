
#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    cat <<'EOF'
Usage:

  Gateway:
    netproxy gateway GATEWAY_IP [PORT]

  Client:
    netproxy client GATEWAY_IP PORT COMMAND [ARGUMENTS...]

Examples:
  netproxy gateway 100.73.177.82 8888
  netproxy client 100.73.177.82 8888 agy
  netproxy client 100.73.177.82 8888 python3 app.py
  netproxy client 100.73.177.82 8888 curl https://example.com
EOF
}

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

gateway() {
    local gateway_ip="${1:?Gateway IP required}"
    local port="${2:-8888}"

    echo "=== NETPROXY GATEWAY MODE ==="

    sudo systemctl enable --now tailscaled

    local actual_ip
    actual_ip=$(tailscale ip -4 | head -n1) || true

    [[ "$actual_ip" == "$gateway_ip" ]] ||
        fail "This machine's Tailscale IP is '$actual_ip', not '$gateway_ip'."

    local config="/etc/tinyproxy/tinyproxy.conf"

    [[ -f "$config" ]] || fail "Tinyproxy configuration not found."

    # Remove existing Port and Listen directives.
    sudo sed -i -E \
        '/^[[:space:]]*(Port|Listen)[[:space:]]/d' "$config"

    # Add the requested listener configuration.
    {
        echo "Port $port"
        echo "Listen $gateway_ip"
    } | sudo tee -a "$config" >/dev/null

    sudo systemctl enable tinyproxy
    sudo systemctl restart tinyproxy

    sleep 2

    sudo systemctl is-active --quiet tinyproxy ||
        fail "Tinyproxy failed to start. Check its configuration."

    sudo ss -H -lnt "sport = :$port" |
        grep -Fq "$gateway_ip:$port" ||
        fail "Tinyproxy is not listening on $gateway_ip:$port."

    echo "Gateway ready."
    echo "Proxy: http://$gateway_ip:$port"
}

client() {
    local gateway_ip="${1:?Gateway IP required}"
    local port="${2:?Port required}"
    shift 2

    [[ $# -gt 0 ]] || fail "You must provide a command."

    local proxy="http://${gateway_ip}:${port}"

    echo "Checking proxy: $proxy"

    local public_ip
    public_ip=$(curl -fsS \
        --connect-timeout 5 \
        --max-time 15 \
        -x "$proxy" \
        https://api.ipify.org) ||
        fail "Proxy unavailable. Check the gateway and Tailscale."

    echo "Proxy is working."
    echo "Gateway public IP: $public_ip"
    echo "Launching: $*"

    exec env \
        HTTP_PROXY="$proxy" \
        HTTPS_PROXY="$proxy" \
        ALL_PROXY="$proxy" \
        http_proxy="$proxy" \
        https_proxy="$proxy" \
        all_proxy="$proxy" \
        "$@"
}

case "${1:-}" in
    gateway)
        shift
        [[ $# -ge 1 && $# -le 2 ]] || {
            usage
            exit 2
        }
        gateway "$@"
        ;;
    client)
        shift
        [[ $# -ge 3 ]] || {
            usage
            exit 2
        }
        client "$@"
        ;;
    -h|--help|help|"")
        usage
        ;;
    *)
        fail "Unknown mode: $1"
        ;;
esac
