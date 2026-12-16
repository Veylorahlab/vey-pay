#!/usr/bin/env bash
# Build a private, offline Veylorah test network from the release binaries,
# take it past the FCMP++ fork, and run scripts/e2e.py against it.
#
#   VEYLORAH_BIN=/path/to/veylorah-v17-24000/bin scripts/e2e-testnet.sh
#
# Everything lives under .e2e/ and listens on 127.0.0.1 only. Nothing here
# touches mainnet or any real wallet.
set -euo pipefail

BIN="${VEYLORAH_BIN:?set VEYLORAH_BIN to the release bin/ directory}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${E2E_DIR:-$ROOT/.e2e}"
NODE_PORT="${NODE_PORT:-28081}"
PAYER_PORT="${PAYER_PORT:-28083}"
MERCHANT_PORT="${MERCHANT_PORT:-28084}"
GATEWAY_PORT="${GATEWAY_PORT:-28090}"
# Height to mine to: past the test network's FCMP++ fork (v18 at 2120) plus
# enough blocks for mined coins to unlock.
TARGET_HEIGHT="${TARGET_HEIGHT:-2300}"

rm -rf "$WORK"
mkdir -p "$WORK/node" "$WORK/wallets" "$WORK/merchant"
PIDS=()
cleanup() { for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done; }
trap cleanup EXIT

rpc() { # rpc <port> <method> <params-json>
  curl -sS --fail "http://127.0.0.1:$1/json_rpc" \
    -d "{\"jsonrpc\":\"2.0\",\"id\":\"0\",\"method\":\"$2\",\"params\":${3:-{\}}}"
}
field() { python3 -c "import json,sys; print(json.load(sys.stdin)['result']['$1'])"; }
wait_rpc() { for _ in $(seq 1 300); do rpc "$1" "$2" >/dev/null 2>&1 && return 0; sleep 1; done; echo "port $1 did not come up" >&2; return 1; }

echo "== node (offline test network, fixed difficulty)"
# VEYLORAH_RANDOMX_UMASK=4 keeps the built-in miner in its low-memory mode.
VEYLORAH_RANDOMX_UMASK=4 "$BIN/veylorahd" --testnet --offline --fixed-difficulty 1 \
  --data-dir "$WORK/node" --rpc-bind-ip 127.0.0.1 --rpc-bind-port "$NODE_PORT" \
  --p2p-bind-ip 127.0.0.1 --p2p-bind-port $((NODE_PORT - 1)) --no-zmq --no-igd \
  --non-interactive --log-level 0 >"$WORK/node.log" 2>&1 &
PIDS+=($!)
wait_rpc "$NODE_PORT" get_info

echo "== payer wallet"
"$BIN/veylorah-wallet-rpc" --testnet --daemon-address "127.0.0.1:$NODE_PORT" --trusted-daemon \
  --wallet-dir "$WORK/wallets" --rpc-bind-port "$PAYER_PORT" --disable-rpc-login \
  --log-level 0 --log-file "$WORK/payer.log" >/dev/null 2>&1 &
PIDS+=($!)
wait_rpc "$PAYER_PORT" get_version

# The merchant's full wallet exists only long enough to read its address and
# view key, exactly as a merchant would do on their own computer.
rpc "$PAYER_PORT" create_wallet '{"filename":"merchant-full","password":"","language":"English"}' >/dev/null
MERCHANT_ADDRESS="$(rpc "$PAYER_PORT" get_address '{"account_index":0}' | field address)"
MERCHANT_VIEW_KEY="$(rpc "$PAYER_PORT" query_key '{"key_type":"view_key"}' | field key)"
rpc "$PAYER_PORT" close_wallet >/dev/null
rpc "$PAYER_PORT" create_wallet '{"filename":"payer","password":"","language":"English"}' >/dev/null
PAYER_ADDRESS="$(rpc "$PAYER_PORT" get_address '{"account_index":0}' | field address)"

echo "== mining to height $TARGET_HEIGHT (FCMP++ activates on the way)"
curl -sS "http://127.0.0.1:$NODE_PORT/start_mining" -d "{\"miner_address\":\"$PAYER_ADDRESS\",\"threads_count\":1,\"do_background_mining\":false,\"ignore_battery\":true}" >/dev/null
while :; do
  HEIGHT="$(rpc "$NODE_PORT" get_info | field height)"
  [ "$HEIGHT" -ge "$TARGET_HEIGHT" ] && break
  sleep 5
done
curl -sS "http://127.0.0.1:$NODE_PORT/stop_mining" -d '{}' >/dev/null
echo "   height $HEIGHT, hard fork version $(rpc "$NODE_PORT" hard_fork_info | field version)"

echo "== merchant view-only wallet"
"$BIN/veylorah-wallet-rpc" --testnet --daemon-address "127.0.0.1:$NODE_PORT" --trusted-daemon \
  --wallet-dir "$WORK/merchant" --rpc-bind-port "$MERCHANT_PORT" --disable-rpc-login \
  --log-level 0 --log-file "$WORK/merchant.log" >/dev/null 2>&1 &
PIDS+=($!)
wait_rpc "$MERCHANT_PORT" get_version
rpc "$MERCHANT_PORT" generate_from_keys "{\"filename\":\"merchant-view\",\"address\":\"$MERCHANT_ADDRESS\",\"viewkey\":\"$MERCHANT_VIEW_KEY\",\"password\":\"\",\"restore_height\":0}" >/dev/null
rpc "$MERCHANT_PORT" refresh >/dev/null
rpc "$PAYER_PORT" refresh >/dev/null

echo "== end-to-end test"
python3 "$ROOT/scripts/e2e.py" --node "http://127.0.0.1:$NODE_PORT" \
  --payer-wallet "http://127.0.0.1:$PAYER_PORT" \
  --merchant-wallet "http://127.0.0.1:$MERCHANT_PORT" --gateway-port "$GATEWAY_PORT"
