#!/usr/bin/env bash
# Empaqueta la versión confirmada (git archive: solo archivos versionados, así que no entran .env, logs/,
# *.sqlite, audio/ ni libros) en dist/ y escribe dist/SHA256SUMS.
#   scripts/package.sh [ref]   (por defecto HEAD)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
REF="${1:-HEAD}"
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "[aviso] hay cambios sin confirmar: el zip contiene solo lo confirmado en $REF" >&2
fi
SHORT=$(git rev-parse --short "$REF")
NAME="readbetter-agent-$SHORT"
mkdir -p dist
rm -f "dist/$NAME.zip"
git archive --format=zip --prefix="$NAME/" -o "dist/$NAME.zip" "$REF"
# Nada de secretos ni datos locales dentro del zip
if unzip -Z1 "dist/$NAME.zip" | grep -E '(^|/)\.env$|\.sqlite$|(^|/)logs/|\.(epub|pdf|mobi|log)$'; then
  echo "[error] el zip contiene archivos que no deben publicarse" >&2; exit 1
fi
(cd dist && shasum -a 256 "$NAME.zip" > SHA256SUMS)
echo "dist/$NAME.zip ($(unzip -Z1 "dist/$NAME.zip" | grep -vc '/$') archivos)"
cat dist/SHA256SUMS
