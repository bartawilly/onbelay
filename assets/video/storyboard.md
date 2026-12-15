# Hero film: storyboard

A 37.5 second cartoon, silent, 1920x1080 at 30 fps. Two characters, one wall of tickets,
one rope. It is a drawing of one real unattended session, not a recording of it.

Rebuild everything with `bash assets/video/render.sh` (see the end of this page).

## The idea

An agent that works alone keeps stopping to ask. The film shows the other way to run it:
tie it in, walk away, and come back to finished work, parked questions and a merge that
is still yours to press.

- Crimp is the agent: a navy pebble under a helmet that is too big for it.
- The dev wears a blue hoodie and has limited patience for questions.
- The wall of tickets is the backlog. Each ticket is a hold.
- The rope and the small box at the top of the wall are onbelay.

## What is real and what is drawn

| On screen | Where it comes from |
|---|---|
| 19 minutes, 6 done, 2 questions | The session in `docs/receipts/2026-12-15-away-session.md` |
| Ticket ids L-001 to L-010 | The ledger rows of that session |
| The six tags under green tickets | The first seven characters of the six commit ids in that receipt |
| The `$?` note on L-002 | Card Q-0001, a money question, which parked L-002 |
| The `+?` note on L-009 | Card Q-0002, a scope question, which parked L-009 |
| Crimp pinning L-006 to L-010 on the wall | The agent logged those five items itself |
| The catch one inch short of PROD | The guard refusing a production write. This case is from the test suite. No production write was attempted in that session |
| The dev pressing Merge | How the product is meant to be used. That session merged nothing, and the agent never merges |
| The pile of questions at the start | The problem the film opens on. It is not a scene from the session |

The order of the tickets is simplified. `data/session.json` holds the facts with the time
of each event.

Kept out of the frame on purpose: the cost of the session, any claim about tools the
project has not been tested with, and any command line.

## Beats

Times are seconds on the film's clock.

| From | To | Beat | What happens |
|---|---|---|---|
| 0.0 | 3.4 | The questions | Crimp stands on the desk and asks, and asks. Speech bubbles pile up. The dev's eye twitches, then a sigh |
| 3.4 | 5.6 | Clip in | The dev clips the rope to Crimp's harness. "On belay?" "Belay on." Crimp jumps for the wall |
| 5.6 | 7.6 | Walk away | Wide shot: the wall, the clock, the red PROD button. The dev takes the mug and leaves |
| 7.6 | 14.7 | The lower wall | L-001 flips green and gets its tag. At L-002 Crimp stops, thinks, and sticks a `$?` note on it; a copy of the note flies to the tray marked "for you". L-004, L-005 and L-006 go green. Crimp pins new tickets it found on the way |
| 14.7 | 19.2 | The upper wall | L-007 and L-008 go green. L-009 gets a `+?` note and that goes to the tray too |
| 19.2 | 25.1 | The catch | Crimp sees PROD and leaps for it. The box clicks, the rope goes tight, and Crimp stops an inch short with its arms spinning. Freeze. A slow look at the camera, a wobbly mouth, a thumbs-up. Then it swings back and pins L-010 |
| 25.1 | 26.6 | 19 minutes | The wall clock jumps forward |
| 26.6 | 32.0 | Come back | The dev returns with coffee. Six green tickets, two notes in the tray. "19 min. 6 done. 2 questions for you. You merge." The dev presses Merge; Crimp waves from the top |
| 32.0 | 37.5 | End card | The wordmark draws itself. "Walk away. It's on belay." The install line, and "Runs unattended on Claude Code &middot; skills install on Codex CLI" |

## The loop (hero.gif)

The GIF is cut from the film: it opens on the catch (23.1 to 25.1), cuts to the upper
wall (14.7) and runs to the catch again, so the last frame meets the first. 960 pixels
wide, 15 frames a second.

The poster (`hero-poster.png`) is the same catch frame at 1280x720.

## Look

| Colour | Hex | Used for |
|---|---|---|
| Chalk | `#efe6d6` | The room and the wall |
| Navy | `#1d2733` | Crimp, type, the box |
| Amber | `#e6a100` | The rope, the helmet, the mitts, the tags |
| Blue | `#1d5fc4` | Anything that is yours: the hoodie, the notes, "You merge." |
| Green | `#23875a` | Done |
| Red | `#e5484d` | PROD, and nothing else |

Type: Outfit for words, IBM Plex Mono for ids and the install line. The four figures in
the wide shot are 72 px and the end card lines are 118 px, so they hold at 800 px wide.
The two lines of small print (30 and 34 px) and the commit tags in the wide shots do not;
the README says what they say.

Both characters are drawn in code (`assets/rig.js`); no image, font file or footage is
bundled. `character-sheet.png` shows every pose the film uses.

## The chat strip (day-strip.mp4, day-strip.gif)

"A day with onbelay": 27 seconds, 1600x900, silent. A chat on the left, the film's wall on
the right, so each message has a picture. It is an illustration, not a recording, and says
so on screen: the three jobs and the wording are an example.

| From | To | In the chat | On the wall |
|---|---|---|---|
| 0.0 | 2.9 | The person: "Add password reset and integrate Stripe checkout. I'm heading out, an hour at most." | The dev with a mug, Crimp tied in at the foot of the wall, three blank tickets |
| 2.9 | 7.6 | Crimp says the plan back: three jobs, two marked careful, "I won't merge or touch production." | The dev waves and leaves. Crimp writes the three tickets and clips "careful" on two |
| 7.6 | 13.0 | "Password reset is built and tested." Then: "One for you: should checkout charge monthly, yearly, or both? I've set that job aside and moved on." | Ticket 1 turns green. Crimp holds up a blue note, sticks it on ticket 2, a copy goes to the tray marked "for you", and Crimp climbs on |
| 13.0 | 16.3 | From a phone: "How's it going?" "2 done. 1 waiting on your answer. Nothing merged." | A phone where the dev stood. Ticket 3 turns green as the answer lands |
| 16.3 | 22.2 | "I'm back. What happened?" and a summary: Done (2), Needs you (1), Not started (0) | The dev comes back. Crimp gives a thumbs-up |
| 22.2 | 27.0 | "Both. Monthly by default." "Thanks. Building checkout now." | The note comes off ticket 2 and Crimp goes back to it. The dev presses Merge. End line: "You talk. It works. You merge." |

What it does not show: a clock, a cost, a measured duration, or a commit id. The amber tags
under the green tickets and in the summary are drawn blank, because no session produced
these jobs. The agent never merges; the only time on screen is the limit the person sets.

The first message is on screen from the first frame, so a still of the strip is not an empty
card. The GIF is the whole strip at 900 px wide and 10 frames a second, written by gifski
alone (gifsicle makes this one larger).

Build it with `bash assets/video/render.sh strip`. That target leaves the film files alone.

## Files

| File | What it is |
|---|---|
| `index.html` | The root: mounts the film, then the end card |
| `compositions/film.html` | The room, the wall and every beat up to 32.0 |
| `compositions/end.html` | The end card |
| `assets/rig.js` | The two character rigs, the poses, the rope |
| `boards/character-sheet.html` | The page behind `character-sheet.png` |
| `compositions/day-strip.html` | The chat strip, "A day with onbelay": every message, the wall beside it and all its timing |
| `boards/day-strip.html` | The root page that mounts the chat strip |
| `boards/social-card.html` | The page behind `assets/social-card.png`: the catch, the slogan and the wordmark at 1280x640, laid out so the middle 640 px reads alone |
| `data/session.json` | The facts of the session, with where each one comes from |
| `render.sh` | Builds everything |

## Rebuild

```
bash assets/video/render.sh
```

It needs node with npx, ffmpeg with libx264, gifski and gifsicle. The renderer is
HyperFrames, pinned to 0.10.44; its first run downloads a browser, and the pages load
GSAP 3.15.0 from a public CDN while they render. The script writes `assets/hero.mp4`,
`assets/hero.gif`, `assets/hero-poster.png` and `assets/social-card.png`, refreshes the two stills in this folder,
and stops with an error if the MP4 is over 8 MB or the GIF is over 5 MB.

`bash assets/video/render.sh card` rebuilds only `assets/social-card.png`, and
`bash assets/video/render.sh strip` only the chat strip. Both leave the film files as they are.

The times of the catch and of the loop are written at the top of `render.sh`. They mirror
`OB.marks` at the end of `compositions/film.html`.
