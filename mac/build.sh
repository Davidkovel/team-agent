#!/bin/zsh
# Compila o "Agente AMG.app" e instala-o em /Applications.
set -e
cd "$(dirname "$0")"
APP="build/Agente AMG.app"
rm -rf build && mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" build/AppIcon.iconset

# jarvis_hud.swift: o Modo Jarvis em ecrã inteiro (orbe + empresa). jarvis.swift: a pílula do Jarvis (⌥J ou §). jarvis_wake.swift: acorda com a palavra «Jarvis». jarvis_hands.swift: as mãos (rato, scroll, cliques, teclas, abrir apps). Ouve no próprio Mac (Speech), fala (AVFoundation), lê os contactos do WhatsApp (sqlite3).
swiftc -O -o "$APP/Contents/MacOS/AgenteAMG" main.swift jarvis.swift jarvis_wake.swift jarvis_hands.swift jarvis_sky.swift jarvis_hud.swift -framework Cocoa -framework WebKit \
  -framework SwiftUI -framework Speech -framework AVFoundation -framework Carbon -framework EventKit -framework SoundAnalysis -lsqlite3

# 17 nov: o ícone é o Farol (a barra de menus desenha-o em traço, main.swift), o pet do widget (já não a estrela da Mercedes)
FAROL=../widget/team_widget/assets/farol-idle.png
for s in 16 32 64 128 256 512 1024; do swift makeicon.swift "$FAROL" "build/icon_$s.png" $s; done
cp build/icon_16.png   build/AppIcon.iconset/icon_16x16.png
cp build/icon_32.png   build/AppIcon.iconset/icon_16x16@2x.png
cp build/icon_32.png   build/AppIcon.iconset/icon_32x32.png
cp build/icon_64.png   build/AppIcon.iconset/icon_32x32@2x.png
cp build/icon_128.png  build/AppIcon.iconset/icon_128x128.png
cp build/icon_256.png  build/AppIcon.iconset/icon_128x128@2x.png
cp build/icon_256.png  build/AppIcon.iconset/icon_256x256.png
cp build/icon_512.png  build/AppIcon.iconset/icon_256x256@2x.png
cp build/icon_512.png  build/AppIcon.iconset/icon_512x512.png
cp build/icon_1024.png build/AppIcon.iconset/icon_512x512@2x.png
iconutil -c icns build/AppIcon.iconset -o "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Agente AMG</string>
  <key>CFBundleDisplayName</key><string>Agente AMG</string>
  <key>CFBundleIdentifier</key><string>pt.amg.agente</string>
  <key>CFBundleExecutable</key><string>AgenteAMG</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>NSMicrophoneUsageDescription</key><string>O Jarvis fica à escuta da palavra «Jarvis» e ouve o que lhe dizes quando o chamas (§ ou ⌥J).</string>
  <key>NSSpeechRecognitionUsageDescription</key><string>O Jarvis passa a tua voz a texto aqui no Mac.</string>
  <key>NSCameraUsageDescription</key><string>O Jarvis olha pela câmara quando lhe pedes («lê esta folha», «o que é isto?»).</string>
  <key>NSCalendarsFullAccessUsageDescription</key><string>O Jarvis vê, marca e muda os teus eventos quando lhe pedes.</string>
  <key>NSCalendarsUsageDescription</key><string>O Jarvis vê, marca e muda os teus eventos quando lhe pedes.</string>
  <key>NSContactsUsageDescription</key><string>O Jarvis encontra o e-mail de quem lhe dizes para escreveres.</string>
  <key>NSAppleEventsUsageDescription</key><string>O Jarvis controla a música, os lembretes e o WhatsApp quando lhe pedes.</string>
  <key>CFBundleURLTypes</key><array><dict>
    <key>CFBundleURLName</key><string>pt.amg.agente</string>
    <key>CFBundleURLSchemes</key><array><string>agenteamg</string></array>
  </dict></array>
</dict></plist>
PLIST

# Assinatura fixa deste Mac (15 dez). Com a assinatura ad-hoc (-s -) cada build tinha outra impressão digital e o macOS
# esquecia a Acessibilidade, o microfone e a fala, mesmo com o botão ligado nas Definições. Um certificado próprio, guardado
# num porta-chaves só dele (senha conhecida, sem pedir a senha do Mac), faz o macOS reconhecer a app em todos os builds.
KC=~/Library/Keychains/amg-assinatura.keychain-db; KCPASS=amg-local; ID="Agente AMG Local"
if [ ! -f "$KC" ]; then
  T=$(mktemp -d)
  printf '[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n[dn]\nCN=%s\n[ext]\nbasicConstraints=critical,CA:false\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=critical,codeSigning\n' "$ID" > $T/c.cnf
  # /usr/bin/openssl (LibreSSL): o .p12 do OpenSSL 3+ o macOS não o importa
  /usr/bin/openssl req -x509 -newkey rsa:2048 -nodes -keyout $T/k.pem -out $T/c.pem -days 7300 -config $T/c.cnf 2>/dev/null
  /usr/bin/openssl pkcs12 -export -inkey $T/k.pem -in $T/c.pem -out $T/id.p12 -passout pass:$KCPASS -name "$ID"
  security create-keychain -p $KCPASS "$KC" && security set-keychain-settings "$KC" && security unlock-keychain -p $KCPASS "$KC"
  security import $T/id.p12 -k "$KC" -P $KCPASS -T /usr/bin/codesign >/dev/null
  security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k $KCPASS "$KC" >/dev/null
  security list-keychains -d user -s $(security list-keychains -d user | tr -d '"') "$KC"
  rm -rf $T
fi
security unlock-keychain -p $KCPASS "$KC" 2>/dev/null
codesign --force --deep --keychain "$KC" -s "$ID" "$APP" || codesign --force --deep -s - "$APP"
pkill -x AgenteAMG 2>/dev/null || true
rm -rf "/Applications/Agente AMG.app"
cp -R "$APP" /Applications/
mkdir -p ~/.team-agent/mac && cp widget_mac.py ~/.team-agent/mac/
# O Mac corre o seu próprio Hub (widget_mac.py): o venv do widget precisa também do backend.
VENV=~/.team-agent/mac/venv
[ -x $VENV/bin/pip ] && $VENV/bin/pip install -q -r ~/.team-agent/mac/team-agent/backend/requirements.txt
echo "Instalado em /Applications/Agente AMG.app"
