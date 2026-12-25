#!/bin/sh
# Lumen for the Mac: fetches the newest one from its release on GitHub and puts it into Applications.
#   curl -fsSL https://lumenai.ca/mac.sh | sh
# It changes nothing else, asks for no password, and removes what it downloaded. Source of Lumen:
# https://github.com/chenyuzhou1218-star/Lumen
set -eu

URL=${LUMEN_DMG:-https://github.com/chenyuzhou1218-star/Lumen/releases/latest/download/Lumen-mac-arm64.dmg}

lang=$(defaults read -g AppleLanguages 2>/dev/null | sed -n '2s/[^a-zA-Z]*\([a-zA-Z][a-zA-Z]\).*/\1/p' || true)
say() { # get | chip | system | running | failed | bad | done
  case "$lang:$1" in
    zh:get) echo "正在下载 Lumen…" ;; zh:chip) echo "Lumen 需要苹果芯片的 Mac（M 系列或 MacBook Neo）。" ;; zh:system) echo "Lumen 需要 macOS 14 或更新的系统。" ;;
    zh:running) echo "Lumen 正开着。请先退出它，再运行一次这一行。" ;; zh:failed) echo "没有下载下来。请检查网络，再试一次。" ;;
    zh:bad) echo "下载的文件不完整，没有安装。请再试一次。" ;; zh:done) echo "装好了：$2" ;;
    fr:get) echo "Téléchargement de Lumen…" ;; fr:chip) echo "Lumen a besoin d'un Mac à puce Apple (série M ou MacBook Neo)." ;; fr:system) echo "Lumen a besoin de macOS 14 ou plus récent." ;;
    fr:running) echo "Lumen est ouvert. Quittez-le, puis relancez cette ligne." ;; fr:failed) echo "Le téléchargement a échoué. Vérifiez la connexion et réessayez." ;;
    fr:bad) echo "Le fichier téléchargé est incomplet, rien n'a été installé. Réessayez." ;; fr:done) echo "Installé : $2" ;;
    es:get) echo "Descargando Lumen…" ;; es:chip) echo "Lumen necesita un Mac con chip de Apple (serie M o MacBook Neo)." ;; es:system) echo "Lumen necesita macOS 14 o posterior." ;;
    es:running) echo "Lumen está abierto. Ciérralo y vuelve a ejecutar esta línea." ;; es:failed) echo "No se pudo descargar. Comprueba la conexión e inténtalo de nuevo." ;;
    es:bad) echo "El archivo descargado está incompleto y no se ha instalado nada. Inténtalo de nuevo." ;; es:done) echo "Instalado: $2" ;;
    de:get) echo "Lumen wird geladen…" ;; de:chip) echo "Lumen braucht einen Mac mit Apple-Chip (M-Serie oder MacBook Neo)." ;; de:system) echo "Lumen braucht macOS 14 oder neuer." ;;
    de:running) echo "Lumen ist geöffnet. Beende es und führe diese Zeile noch einmal aus." ;; de:failed) echo "Der Download hat nicht geklappt. Prüfe die Verbindung und versuche es noch einmal." ;;
    de:bad) echo "Die geladene Datei ist unvollständig, es wurde nichts installiert. Versuche es noch einmal." ;; de:done) echo "Installiert: $2" ;;
    it:get) echo "Download di Lumen…" ;; it:chip) echo "Lumen richiede un Mac con chip Apple (serie M o MacBook Neo)." ;; it:system) echo "Lumen richiede macOS 14 o successivo." ;;
    it:running) echo "Lumen è aperto. Chiudilo ed esegui di nuovo questa riga." ;; it:failed) echo "Download non riuscito. Controlla la connessione e riprova." ;;
    it:bad) echo "Il file scaricato è incompleto, non è stato installato nulla. Riprova." ;; it:done) echo "Installato: $2" ;;
    pt:get) echo "Baixando o Lumen…" ;; pt:chip) echo "O Lumen precisa de um Mac com chip da Apple (série M ou MacBook Neo)." ;; pt:system) echo "O Lumen precisa do macOS 14 ou mais recente." ;;
    pt:running) echo "O Lumen está aberto. Feche-o e execute esta linha de novo." ;; pt:failed) echo "Não foi possível baixar. Verifique a conexão e tente de novo." ;;
    pt:bad) echo "O arquivo baixado está incompleto, nada foi instalado. Tente de novo." ;; pt:done) echo "Instalado: $2" ;;
    *:get) echo "Downloading Lumen…" ;; *:chip) echo "Lumen needs a Mac with an Apple chip (M series or MacBook Neo)." ;; *:system) echo "Lumen needs macOS 14 or newer." ;;
    *:running) echo "Lumen is open. Quit it, then run this line again." ;; *:failed) echo "The download did not work. Check the connection and try again." ;;
    *:bad) echo "The downloaded file is incomplete, nothing was installed. Try again." ;; *:done) echo "Installed: $2" ;;
  esac
}
stop() { say "$1" >&2; exit 1; }

main() {
  [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ] || stop chip
  [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ] || stop system
  to=${LUMEN_TO:-/Applications}
  [ -w "$to" ] || { to="$HOME/Applications"; mkdir -p "$to"; }  # an account that may not change the Mac's own folder
  app="$to/Lumen.app"
  if pgrep -qf "^$app/Contents/MacOS/Lumen"; then stop running; fi

  work=$(mktemp -d "${TMPDIR:-/tmp}/lumen.XXXXXX")
  trap 'hdiutil detach -quiet "$work/disk" 2>/dev/null || true; rm -rf "$work"' EXIT
  trap 'exit 1' INT TERM HUP
  say get
  curl -fL --progress-bar -o "$work/Lumen.dmg" "$URL" || stop failed
  mkdir "$work/disk"
  hdiutil attach -quiet -nobrowse -readonly -noautoopen -mountpoint "$work/disk" "$work/Lumen.dmg" || stop bad
  ditto "$work/disk/Lumen.app" "$work/Lumen.app" || stop bad
  codesign --verify --deep --strict "$work/Lumen.app" 2>/dev/null || stop bad

  # the old one steps aside until the new one is in its place
  if [ -e "$app" ]; then mv "$app" "$work/before.app"; fi
  if ! mv "$work/Lumen.app" "$app"; then
    rm -rf "$app"
    if [ -e "$work/before.app" ]; then mv "$work/before.app" "$app"; fi
    stop bad
  fi
  say done "$app"
  [ -n "${LUMEN_QUIET:-}" ] || open "$app"
}
main
