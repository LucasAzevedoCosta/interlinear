#!/bin/sh
# Monta o .dmg do Interlinear a partir do Interlinear.app do PyInstaller.
# Dentro do .dmg, o app e um atalho para Aplicativos: a pessoa arrasta um
# para o outro, como em qualquer app de Mac.
#
#   sh packaging/macos/make_dmg.sh 0.2.0
set -eu

VERSION="$1"
APP="dist/app/Interlinear.app"
OUT="dist/instaladores"
STAGE="build/dmg"

[ -d "$APP" ] || { echo "falta $APP (rode o PyInstaller antes)"; exit 1; }

rm -rf "$STAGE"
mkdir -p "$STAGE" "$OUT"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Aplicativos"

# Só o chip Apple (arm64): é a arquitetura das máquinas macOS do GitHub.
hdiutil create -volname "Interlinear $VERSION" -srcfolder "$STAGE" -ov -format UDZO \
  "$OUT/Interlinear-$VERSION-macOS-AppleSilicon.dmg"
ls -lh "$OUT"
