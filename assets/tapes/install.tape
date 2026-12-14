# The setup recording: what the setup skill runs in a project, on a throwaway copy of
# examples/demo-app with a copy of the kit beside it (as after `git clone`).
# No model runs here; apply.py is the real script the setup skill calls.
#
# Record from the kit root:   vhs assets/tapes/install.tape

Output assets/install.gif

Set Shell bash
Set FontSize 18
Set Width 1200
Set Height 700
Set Padding 20
Set Framerate 15
Set TypingSpeed 24ms
Set CursorBlink false
Set Theme { "name": "onbelay", "background": "#151d27", "foreground": "#eef2f6", "cursor": "#f6b62b", "selection": "#2c3a4a", "black": "#151d27", "red": "#ff7b72", "green": "#7ee787", "yellow": "#f6b62b", "blue": "#4ea1ff", "magenta": "#d2a8ff", "cyan": "#76e3ea", "white": "#eef2f6", "brightBlack": "#9fb0c3", "brightRed": "#ff7b72", "brightGreen": "#7ee787", "brightYellow": "#f6b62b", "brightBlue": "#4ea1ff", "brightMagenta": "#d2a8ff", "brightCyan": "#76e3ea", "brightWhite": "#ffffff" }

Hide
Type "source assets/tapes/stage.sh" Enter
Sleep 4s
Type "clear; printf '\033[33m  onbelay setup: the script the setup skill runs\033[0m\n\n'" Enter
Sleep 300ms
Show

Type "python3 ../onbelay/skills/setup/apply.py apply --git-hooks" Enter
Sleep 3500ms
Type "python3 ../onbelay/skills/setup/apply.py apply --git-hooks" Enter
Sleep 2s
Type "python3 .onbelay/bin/ledger.py next" Enter
Sleep 3500ms
