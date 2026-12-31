#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' 'Нужен Python 3 с Tk. FramePrep ничего не устанавливает.'
  printf 'Для выхода нажмите Enter. '; read -r answer; exit 1
fi
python3 -B ./frameprep_gui.py
rc=$?
if [ "$rc" -ne 0 ]; then
  printf 'Для выхода нажмите Enter. '; read -r answer
fi
exit "$rc"
