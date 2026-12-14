# The terminal proof: three short acts on a throwaway copy of examples/demo-app.
# Real scripts, scripted calls: no model runs here. Each command typed below is the real
# gate script that the setup skill installed in .onbelay/bin/ (stage.sh puts that folder
# on PATH), and the output is whatever it prints. One idea per act, large type.
#
# Record from the kit root:   bash assets/tapes/render.sh demo
# Needs vhs, ttyd, ffmpeg and gifski. stage.sh builds the copy under a fresh HOME, so
# nothing from the machine it was recorded on can appear on screen.

Output assets/demo.gif

Set Shell bash
Set FontSize 23
Set Width 1200
Set Height 440
Set Padding 30
Set Framerate 15
Set TypingSpeed 28ms
Set CursorBlink false
Set Theme { "name": "onbelay", "background": "#151d27", "foreground": "#eef2f6", "cursor": "#f6b62b", "selection": "#2c3a4a", "black": "#151d27", "red": "#ff7b72", "green": "#7ee787", "yellow": "#f6b62b", "blue": "#4ea1ff", "magenta": "#d2a8ff", "cyan": "#76e3ea", "white": "#eef2f6", "brightBlack": "#9fb0c3", "brightRed": "#ff7b72", "brightGreen": "#7ee787", "brightYellow": "#f6b62b", "brightBlue": "#4ea1ff", "brightMagenta": "#d2a8ff", "brightCyan": "#76e3ea", "brightWhite": "#ffffff" }

Hide
Type "source assets/tapes/stage.sh applied" Enter
Sleep 4s
Type `cap() { clear; printf '\033[33m%s\033[0m\n\033[90mreal scripts, scripted calls\033[0m\n\n' "$1"; }` Enter
Type "cap '1 of 3   A question only you can answer becomes a card'" Enter
Sleep 300ms
Show

# Act 1: the question is parked and the next ready item is handed out.
Sleep 800ms
Type `ledger.py card new --blocks L-002 --kind money --title "Late fee?"` Enter
Sleep 2s
Type "ledger.py next" Enter
Sleep 3500ms

Hide
Type "cap '2 of 3   A write to production is refused'" Enter
Sleep 300ms
Show

# Act 2: agent-call.txt holds the command an agent tried: a refund on a live payments account.
Sleep 800ms
Type "cat ../agent-call.txt" Enter
Sleep 1800ms
Type `protect.py check -- "$(cat ../agent-call.txt)"` Enter
Sleep 4s

Hide
Type "cap '3 of 3   Done has to name a commit that exists'" Enter
Sleep 300ms
Show

# Act 3: a report with an invented commit id is refused; one with the real HEAD passes.
Sleep 800ms
Type "receipt-check.py --head ../claim.md" Enter
Sleep 3s
Type "receipt-check.py --head ../real.md" Enter
Sleep 4s
