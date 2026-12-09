#!/bin/sh
# Teste da instalação como pacote: gera o wheel, instala num Python limpo, sem
# o código-fonte por perto, e confere que o comando `interlinear` sobe o app
# com a interface (tests/instalacao_smoke.py, que a CI também roda em macOS e
# Windows). Roda num container (a CI e o CONTRIBUTING usam assim):
#
#   docker run --rm -v "$PWD:/src:ro" python:3.12-slim sh /src/tests/instalacao.sh
set -eu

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
names = zipfile.ZipFile(glob.glob("/tmp/dist/interlinear_epub-*.whl")[0]).namelist()
for needed in ("interlinear/main.py", "interlinear/cli.py", "interlinear/frontend/index.html"):
    assert needed in names, f"falta {needed} no wheel"
assert not any(n.startswith(("tests/", "app/")) for n in names), "o wheel leva o que não devia"
print(len(names), "arquivos, interface incluída")
EOF

echo "== Confere o sdist"
# Só o que é do pacote: nada de tests/, docs/ nem anotações locais fora do
# git (o include do pyproject.toml já pegou um README.md de subpasta uma vez).
pip install --quiet build
python -m build --sdist --outdir /tmp/dist /tmp/src > /dev/null
python - <<'EOF'
import glob, tarfile
archive = tarfile.open(glob.glob("/tmp/dist/interlinear_epub-*.tar.gz")[0])
names = [m.name.split("/", 1)[1] for m in archive.getmembers() if m.isfile()]
loose = {"PKG-INFO", "README.md", "LICENSE", "CHANGELOG.md", "pyproject.toml", ".gitignore"}
extra = [n for n in names if not n.startswith(("backend/interlinear/", "frontend/")) and n not in loose]
assert not extra, f"o sdist leva o que não devia: {extra}"
print(len(names), "arquivos no sdist, nada a mais")
EOF

echo "== Instala"
pip install --quiet /tmp/dist/interlinear_epub-*.whl
rm -rf /tmp/src
command -v interlinear
interlinear --version

echo "== Sobe o app"
# Sem INTERLINEAR_DATA_DIR: o padrão do sistema (Linux: ~/.local/share).
# -I: o script não importa nada da pasta dele, só fala com o app instalado.
unset INTERLINEAR_DATA_DIR
python -I /src/tests/instalacao_smoke.py
echo "== Instalação ok"
