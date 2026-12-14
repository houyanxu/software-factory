#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/miniconda3/bin:/opt/homebrew/bin:/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS:$PATH"
url=http://127.0.0.1:8765
ready(){ /usr/bin/curl -fsS --max-time 2 "$url/" 2>/dev/null | grep -q 'Web Factory · 本地控制台'; }
if ! ready; then
  /bin/launchctl submit -l local.webfactory.console -o "$PWD/runs/dashboard.log" -e "$PWD/runs/dashboard-error.log" -- /usr/bin/env "PATH=$PATH" "$(command -v python3)" "$PWD/dashboard.py"
  for n in {1..40}; do if ready; then break; fi; sleep .25; done
fi
ready || { echo '启动失败，请检查端口 8765 和 runs/dashboard-error.log'; exit 1; }
if [[ "${1:-}" != '--no-open' ]]; then /usr/bin/open "$url"; fi
