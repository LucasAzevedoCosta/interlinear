#!/bin/sh
# Teste da instalação como pacote: gera o wheel, instala num Python limpo, sem
# o código-fonte por perto, e confere que o comando `interlinear` sobe o app
# com a interface. Roda num container (a CI e o CONTRIBUTING usam assim):
#
#   docker run --rm -v "$PWD:/src:ro" python:3.12-slim sh /src/tests/instalacao.sh
set -eu

PORT=8765
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore

echo "== Gera o wheel"
# Cópia: /src é montado só para leitura.
cp -r /src /tmp/src
rm -rf /tmp/src/dist /tmp/src/build
pip wheel --quiet --no-deps --wheel-dir /tmp/dist /tmp/src
ls /tmp/dist

echo "== Confere o conteúdo"
python - <<'EOF'
import glob, zipfile
names = zipfile.ZipFile(glob.glob("/tmp/dist/interlinear-*.whl")[0]).namelist()
for needed in ("interlinear/main.py", "interlinear/cli.py", "interlinear/frontend/index.html"):
    assert needed in names, f"falta {needed} no wheel"
assert not any(n.startswith(("tests/", "app/")) for n in names), "o wheel leva o que não devia"
print(len(names), "arquivos, interface incluída")
EOF

echo "== Instala"
pip install --quiet /tmp/dist/interlinear-*.whl
rm -rf /tmp/src
command -v interlinear
interlinear --version

echo "== Sobe o app"
# Sem INTERLINEAR_DATA_DIR: o padrão do sistema (Linux: ~/.local/share).
unset INTERLINEAR_DATA_DIR
cd /
interlinear --no-browser --port "$PORT" > /tmp/interlinear.log 2>&1 &
PID=$!

python - "$PORT" <<'EOF'
import json, os, sys, time, urllib.request
base = f"http://127.0.0.1:{sys.argv[1]}"
for _ in range(60):
    try:
        health = json.load(urllib.request.urlopen(f"{base}/api/health", timeout=2))
        break
    except OSError:
        time.sleep(0.5)
else:
    sys.exit("o app não respondeu em 30s")
expected = os.path.expanduser("~/.local/share/interlinear")
assert health["data_dir"] == expected, health
assert os.path.isdir(expected), "a pasta de dados não foi criada"
page = urllib.request.urlopen(f"{base}/", timeout=5).read().decode()
assert "<html" in page.lower(), "a interface não foi servida"
urllib.request.urlopen(f"{base}/app.js", timeout=5).read()
print("health ok, dados em", health["data_dir"], "e interface servida")
EOF

kill "$PID"
wait "$PID" 2>/dev/null || true
cat /tmp/interlinear.log
echo "== Instalação ok"
