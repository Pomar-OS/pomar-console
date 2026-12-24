#!/usr/bin/env bash
# Console (estilo macOS). Idempotente.
#   /usr/local/bin/macbook-console
#   /usr/local/share/applications/macbook-console.desktop
# Sem pacote novo (python3-pyqt5 já instalado). Uso (root): instalar.sh [--remover]
set -euo pipefail
AQUI=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || { echo "ERRO: execute como root" >&2; exit 1; }
APPS=/usr/local/share/applications
if [ "${1:-}" = --remover ]; then
  rm -f /usr/local/bin/macbook-console "$APPS/macbook-console.desktop"
  update-desktop-database "$APPS" 2>/dev/null || true
  echo "console: removido"; exit 0
fi
install -Dm755 "$AQUI/console.py" /usr/local/bin/macbook-console
install -Dm644 "$AQUI/macbook-console.desktop" "$APPS/macbook-console.desktop"
python3 -m py_compile /usr/local/bin/macbook-console
rm -rf /usr/local/bin/__pycache__
update-desktop-database "$APPS" 2>/dev/null || true
echo "console: instalado"
