[한국어](README.md) · **English** · [日本語](README.ja.md)

# Strings Separator

You play a string arrangement on a keyboard into a few MIDI tracks, and Strings Separator sorts the notes onto one track per part (violin 1, violin 2, viola, cello and contrabass), plus an `other` track for any note that fits nowhere. In your browser you can view the result as tracks, a piano roll and a score, listen to it, fix individual notes by hand and save it. The same separation also runs from the command line, in one line.

![One press of Auto-arrange sorts a sketch into parts; then a few notes are fixed to another part, and after another render the notes around them follow](docs/demo/demo.en.gif)

- **Your original file is never overwritten.** The result is saved as a new file (`piece_sep.mid`) that holds the original tracks byte for byte, followed by the separated tracks.
- **Notes are never moved or cleaned up.** Every separated note keeps the start, length and velocity of the note it came from. Nothing is quantized, trimmed, merged or dropped.
- **Nothing leaves your computer.** The page's server only accepts connections from this computer (127.0.0.1), and separating and saving don't use the network.

**Manual: <https://incheol-kim.github.io/strings-separator/docs/manual.en.html>** — every part of the page, with pictures.

## Getting started

**Download.** Get the [Strings Separator 0.0.3 zip file](https://github.com/incheol-kim/strings-separator/archive/refs/tags/v0.0.3.zip) (about 63 MB), unzip it and run `run.bat` in the unzipped folder (double-clicking it works too). Other versions, and what changed in each, are listed under [Releases](https://github.com/incheol-kim/strings-separator/releases).

The first time you run it, [uv](https://docs.astral.sh/uv/) downloads Python and the packages the program needs; this is the only time the network is used. If uv isn't installed, `run.bat` shows you the command that installs it.

```
run.bat                  opens the page in your browser, with no file loaded
run.bat piece.mid        opens the page with that file loaded
run.bat piece.mid 5960   uses the port you give (without a file: run.bat 5960)

kill.bat list 5959       only checks whether a Strings Separator server is running on that port
kill.bat 5959            stops the server on that port (you can give several ports)
```

You can also drop a MIDI file onto `run.bat` to open it. If the page opened without a file, click [Open] or drop a file onto the browser window. On macOS and Linux, `./run.sh` and `./kill.sh` are used the same way (see "Not yet confirmed" below).

If you don't give a port, the page uses 5959, or the next free port up to 5978 if 5959 is taken. The window you started it from shows the page's address (`http://127.0.0.1:5959/`) and tells you when a different port was used. The server keeps running as long as that window is open. To stop it, press Ctrl+C in that window, or run `kill.bat` with the port. `kill.bat` asks each program listening on a port of this computer what it is, and stops only Strings Separator servers; without a port, it stops every Strings Separator server that is running. Your work on the page is kept automatically a moment after every change, so after stopping the server you can reopen the same file and carry on (see "Where your work is kept").

The version you are running is shown next to the name at the top right of the page; from the command line, run `run.bat --version`. To upgrade, download and unzip the new version, then move the `user/` folder (your kept work) from the old folder into the new one.

## The page

Along the top is a bar of controls; below it are the track rows, the piano roll and the score. The track rows show the source tracks (the tracks in your file: S1, S2 …) and the target tracks (the tracks of the result: T1, T2 …). A typical session goes like this:

1. **Open.** When a file opens, each of its tracks becomes a source row. If a string instrument was recognized from the track name, the row is marked "by name"; tracks on the drum channel start switched off. Non-string tracks such as winds or a choir start switched on too, so switch off the use button in the row of every track you don't want separated. Notes that aren't part of the music, such as key switches, are sifted out and ignored (set for each track under [Source tracks ▾]).
2. **Auto-arrange.** Click [Auto-arrange] and the program looks at the notes, decides on the target tracks (which instruments, and how many tracks of each), then separates. To choose the tracks yourself, add them with [+ Target track], pick their instruments and click [Render]. Changing divisi (the most notes one track may play at once), doubling, pedal or [Ranges ▾] at the top, or a target track's own divisi, doubling main or doubling sub, switches Render on. Next to Auto-arrange, divisi extend to and track extend to let auto-arrange raise a divisi or add tracks while notes would still go to other; with safe on, it arranges nothing if some still would. Choose the engine, Rules or Neural network, next to [Render] (see "How the notes are separated"). If notes went to other, the message line tells you how many and why, and which divisi would find a seat for every note that lacked one. While the work runs, a progress bar and the time remaining are shown; [Cancel] stops it, and nothing from that run is placed.
3. **Listen.** ▶ (Space) plays and ■ goes back to the beginning. Under Listen, the source and target checkboxes choose whether you hear the original tracks, the separated ones or both; every row has M (mute), S (solo) and its own volume. Use Sound to choose between SoundFont (MuseScore's instrument samples) and Synth. The preview's volume and sound have no effect on the saved file.
4. **Fix by hand.** Click a note in the piano roll to choose it, or drag a box to choose the notes inside. With Ctrl held, the notes you click or box are added, or removed if they were already chosen. With Shift held, a drag adds the box to what is chosen, and a click chooses the notes from the one you clicked before up to this one. A menu appears next to the chosen notes: [fix to T2 (viola)] fixes them to that track (a new render leaves them there), [release] unfixes them and renders again, and [delete] moves them to the deleted row. When only deleted notes are chosen, the menu offers [restore], which brings them back and renders again. Keys work too: the track's number (1–9), R (release or restore) and Delete. Ctrl+Z (↶) undoes, Ctrl+Shift+Z or Ctrl+Y (↷) redoes. For a note placed on two tracks, only the copy on the track the piano roll shows is affected. [Reset fixed] unfixes every fixed note and [Reset deleted] brings back every deleted note, each rendering again.
5. **Save.** Check the file name (`piece_sep.mid` to begin with) and the folder, then click [Save]. The folder is the file's own folder if you opened it with `run.bat piece.mid`; for a file opened in the page, it is the folder you last saved to (your Downloads folder the first time). With incremental on, each save creates a new file (`_001`, `_002` …); with it off, a file of the same name is overwritten (the original never is). With Include deleted on, deleted notes are saved too, in a track named Deleted.

**The score.** Below the piano roll, the score shows exactly the tracks the piano roll shows. It is read-only: it never moves a note and doesn't affect rendering, and notes are chosen in the piano roll only. If you zoom out too far, it asks you to zoom in instead (Ctrl+wheel zooms); drag the border between the piano roll and the score all the way down to fold the score away. In the row of a viola target track, the C / G·F button switches that track's staff between the alto clef and the treble and bass clefs.

**Other controls.** At the right end of the message line you'll find the language (한국어, English, 日本語), Tips (the help balloons), the Light/Dark theme button, and the zoom (−, Fit, +). [Start over] returns the file to how it was when first opened (Ctrl+Z undoes this).

## On the command line

The command line does the same without the page. Run `uv run strings-separator …` in the program's folder, or give the same arguments to `run.bat` (`run.bat list piece.mid`). Its output is in English, and `uv run strings-separator render --help` lists every option.

### 1. Look at the tracks

```
uv run strings-separator list piece.mid
```

```
piece.mid: 9 tracks with notes, 8:21.2, 150 bpm
# name         instrument notes range   use
1 Sketch upper other       1851 G3-G6   yes
2 Sketch lower other       2683 D1-A#4  yes
3 flauti:      other        523 D#4-A6  yes
4 oboi:        other        547 C4-D6   yes
5 clarinetti:  other        564 G3-C6   yes
6 fagotti:     other        806 D2-A4   yes
7 corni:       other        396 A#3-A#5 yes
8 trombe:      other        391 G3-E5   yes
9 timpani:     other        196 G2-C3   yes
```

This is a sketch of Beethoven's Coriolan overture, one of the test pieces (`samples/sketches/beethoven-coriolan.two.mid`): the strings squeezed into two tracks, followed by seven tracks of winds and timpani.

- `#`: the track number, which the options of `render` use to refer to tracks.
- `instrument`: the string instrument recognized from the track name (`vn1`, `vn2`, `va`, `vc`, `cb`). If none is recognized it is `other`, and the track's notes can go to any part.
- `notes`: the number of notes. `32 +4` would mean 32 notes that count and 4 that were sifted out (key switches and the like).
- `range`: the lowest and highest note. C4 is middle C.
- `use`: whether the track is separated. If not, the reason is given: `no: drums` (the drum channel), `no: no music` (only notes that aren't part of the music, such as key switches), `no: result of an earlier save` (a result track this program saved earlier). A track marked `pedal` at the end uses the sustain pedal.

As the winds and timpani (tracks 3 to 9) show, every track with at least one musical note is used, except drum-channel tracks and result tracks of an earlier save. To separate only the string sketch, pick it with `--use 1,2`.

### 2. Separate

```
uv run strings-separator render piece.mid --use 1,2
    separates tracks 1 and 2 with auto-arrange and writes piece_sep.mid next to the original

uv run strings-separator render piece.mid --use 1,2 --targets vn1,vn2,va,vc,cb --divisi 2
    into five parts, letting each track play up to two notes at once

uv run strings-separator render piece.mid --use 1,2 --engine model --incremental
    with the neural network engine, numbering the results (piece_sep_001.mid, piece_sep_002.mid …) so none is overwritten

uv run strings-separator render "*.mid" --out-dir results
    every MIDI file in this folder, written to the results folder (files made by this program are skipped)
```

It prints one line per file, saying what it did. For the first example:

```
piece.mid -> piece_sep.mid: 4534 notes in 6 tracks (Violin 1, Violin 2, Viola, Cello, Contrabass, Other); 136 to Other (136 short of 3 instruments, 0 out of range, 0 pinned); a divisi of 2 would seat every note that lacks a seat
```

The line tells you how many notes went onto which tracks; how many went to other and why (`short`: no free seat, `out of range`: beyond the range of every target track, `pinned`: they can't go on the instrument set with `--inst`); and which divisi would find a seat for every note that lacked one. The original is never touched; a result file of the same name is overwritten unless you add `--incremental`. The exit code is 0 when every file was done, 1 when any failed, and 2 when the command was used wrongly.

### What changes the result

All the options of `render`. Source tracks are referred to by their numbers in `list`; a target track's own settings refer to it by its position in `--targets` (counting from 1).

| What | On the command line | When not given |
|---|---|---|
| Source tracks to separate | `--use 1,3`: only these tracks. `--skip 2`: all but these. Use one or the other | every track with at least one musical note (except drum-channel tracks and result tracks of an earlier save) |
| A source track's instrument | `--inst 1=vn1,2=other`: if a track is set to an instrument such as `vn1`, its notes go only to target tracks of that instrument; if it is set to `other`, they can go anywhere | recognized from the track name, otherwise `other` |
| Sifting out key switches | `--keep-all 2`: these tracks are not sifted, and every note counts as music | clusters of notes that stand apart from the rest and lie beyond the strings' ranges (key switches and the like) are ignored (they stay in the file) |
| Target tracks (the ensemble) | `--targets vn1,vn2,va,vc`: the tracks to make, from top to bottom. `vn1` violin 1, `vn2` violin 2, `va` viola, `vc` cello, `cb` contrabass, `other` (at most once). An instrument may appear twice (`vn1,vn1,vn2`) | `auto`: auto-arrange decides |
| Auto-arrange: raise divisi | `--auto-divisi-extend-to 2`: while notes would go to other, raises the divisi of a track that can take them, up to this number (0 to 6) | 0: off |
| Auto-arrange: add tracks | `--auto-track-extend-to 6`: while notes would go to other, adds tracks of instruments that can take them until there are this many target tracks. A track that ends up with no notes is not kept | 0: off |
| Auto-arrange: nothing left over | `--safe`: if notes would still go to other after the two above, the file is not written and the reason is printed | off |
| divisi | `--divisi 2`: the most notes one target track may play at once | 1 |
| A target track's own divisi | `--target-divisi 1=2,3=1` | the `--divisi` value |
| doubling | `--doubling`: a resting target track may double a whole phrase of another track at the same pitch. Those notes go on both tracks; no octave doublings are made | off |
| A target track's own doubling | `--doubling-main 1=off,2=on`: whether other tracks may double this track's notes. `--doubling-sub 3=on`: whether this track may double other tracks' notes | follows `--doubling` |
| pedal | `--pedal`: for the computation, a note sounds until the sustain pedal is released. Saved notes keep their lengths | off |
| Ranges | `--range vn1=G3-E7,va=48-88`: an instrument's lowest and highest note, as a note name (C4 is middle C; `F#6`, `Bb2` and so on) or a MIDI number | violins G3–G7, viola C3–A6, cello C2–F#6, contrabass C1–G4 |
| Engine | `--engine model`: the neural network engine. `--engine rules` is the rules engine; `--engine deal` is a simple engine that deals out each chord, kept for comparison | `rules` |
| Output file | `-o result.mid` (`--out`): only when separating a single file. `--out-dir folder`: write into that folder (created if missing) | `piece_sep.mid` next to the original |
| Numbering | `--incremental`: `piece_sep_001.mid`, `piece_sep_002.mid` …, keeping every earlier result | a result file of the same name is overwritten |
| Output format | `--json`: one line of JSON per file | one human-readable line |

- The three auto-arrange settings (`--auto-divisi-extend-to`, `--auto-track-extend-to`, `--safe`) only work when `--targets` is left out or set to `auto`, and a target track's own settings only when `--targets` lists the tracks. Used any other way, they stop the command with exit code 2 before any file is touched.
- These settings are the same as the page's settings of the same names.

## How the notes are separated

There are two engines, chosen next to [Render] on the page or with `--engine` on the command line. (A third, `deal`, is kept only for comparison and is chosen with `--engine deal` on the command line.)

- **Rules** (the default) goes through the piece from beginning to end and places the notes so that each track carries a continuous line. Every possible placement costs penalty points (a large leap, entering an empty track, parts crossing, straying from an instrument's comfortable register and so on), and the cheapest path wins. The penalty weights were tuned on sketches made from string scores. The instruments' ranges, the divisi and the notes you fixed by hand are not penalties but hard limits.
- **Neural network** runs the same search and adds the scores of a small neural network trained on string scores. The network is a file shipped with the program (`models/separator.onnx`) and runs on your own computer with ONNX Runtime. On sketches made from scores it scored higher than the rules engine, but on a sketch a person played on a keyboard it scored lower than the rules engine. That is why Rules is the default.

Once both engines have rendered a piece, and as long as the settings and the notes you handled by hand haven't changed since, switching engines shows that engine's last result at once, and the piano roll's differs switch marks the notes the two engines place differently. On a computer where the neural network can't be used (its model file is missing, or there is no ONNX Runtime, for instance), it can't be chosen on the page, and the engine selector's help balloon says why; `--engine model` on the command line says why and separates with the rules instead. Separation involves no randomness: the same file with the same settings always gives the same result (for the neural network on another computer, see "Not yet confirmed" below). The training data, how the engines were measured and their scores are described in [`docs/separation-research.md`](docs/separation-research.md) (in Korean).

**Known limits.**

- Notes are never moved, trimmed, quantized or merged. The program only distributes the notes as you played them; aligning them to the beat or tidying up the notation is left to whatever program you open the result in.
- A note you played once goes onto one track. It goes onto two only with doubling on, or when you fix it to two tracks by hand.
- Only strings are separated. Tracks of other instruments, such as winds or a choir, are separated into string parts too if they are switched on, so switch off every track you don't want separated.
- A note that fits nowhere (no free seat, beyond the range of every target track, or unable to go on the instrument it was set to) goes to other.
- The result depends on the divisi and the ranges you give. With a divisi of 1, each track plays one note at a time, so in a chord with more notes than there are target tracks the extra notes go to other. Changing a range changes where notes can go.

## Where your work is kept

Your work on the page (the target tracks, the notes fixed or deleted by hand, the placement, the settings, the engine, and each row's sound and view) is kept for each piece a moment after every change, and the piece reopens where you left off. A piece is recognized by the file's contents, not its name, so a renamed or moved file, a copy, or a result saved from it all open the same work. The undo history, the chosen notes, each engine's last result, and the zoom and scroll position are not kept.

- Work is kept in the `user/sessions/` folder inside the program's folder: one JSON file per piece, whose `name` field holds the piece's file name.
- Deleting a piece's JSON file in `user/sessions/` makes that piece open fresh. [Start over] on the page also returns a piece to how it was when first opened.
- To keep the work elsewhere, set the environment variable `STRINGS_SEPARATOR_HOME` to a folder; `sessions/` is created inside it.
- When you upgrade, move the `user/` folder into the new version's folder.
- The language, Light or Dark, Tips, the sound, the three auto-arrange settings, the last save folder and the pane heights are remembered by the browser, the same for every piece.

## Development

The program is a single Python package (`src/strings_separator/`: MIDI reading and writing, the engines, the command line and the page's server) and a page with no build step (`web/`, plain ES modules). Run the tests in this order:

```
uv run pytest -n auto -q                              the Python tests (on every core: about a minute)
uv run --project research pytest research/tests -q   the research environment's tests (no downloaded training data needed)
node --test "web-tests/*.test.js"                     tests of the page's pure modules
node tools/dev/page_smoke.mjs --shots=temp/shots      the page's smoke test: goes through the page step by step in a headless Edge or Chrome and saves screenshots
```

- Never run two pytest runs at the same time (the research tests included): they share a temporary folder and delete each other's files. A single run with `-n auto`, spread over every core, is fine.
- When you start a server to check something, point `STRINGS_SEPARATOR_HOME` at a different folder. Kept work is found by a file's contents, so otherwise you overwrite the work kept for the same piece.
- `tests/pinned/` records what each engine does with every sample sketch. If you change an engine on purpose, regenerate it with `uv run python tools/dev/pin_separation.py --engine rules` (or `deal`, `model`).
- `research/` is where the training data is downloaded, the network trained and the engines measured. It has its own uv environment and isn't needed to use the program. Its commands, in order, are in [`research/README.md`](research/README.md) (in Korean).
- All the page's text is in `web/i18n.js` and the server's in `src/strings_separator/messages.py`, in all three languages.

## Requirements

- **uv** (<https://docs.astral.sh/uv/>) is the only thing you need to install yourself. On the first run, uv downloads Python 3.12 and the packages (mido, NumPy, ONNX Runtime and a few others). If uv is missing, `run.bat` (`run.sh`) shows the command that installs it.
- **Platforms.** ONNX Runtime, which runs the neural network, is installed along with the rest on Windows (x64 and ARM64), on macOS 14 or later on Apple Silicon, and on Linux (x64 and ARM64, glibc 2.28 or later). On an Intel Mac, and on Apple Silicon with macOS 13 or older, the program installs without it and separates with the rules engine: on the page the neural network can't be chosen (its help balloon says why), and `--engine model` says it can't be used and separates with the rules. On Linux with a glibc older than 2.28, or with musl (Alpine, for example), installation stops, because ONNX Runtime has no installable file for those systems.
- **Browser.** The page has been checked in Edge and Chrome on Windows, and used in Safari and Naver Whale on a Mac.
- **Node** is needed only to run the page's tests and smoke test; there are no packages to install.

## Not yet confirmed

- The program has been run on one Windows (x64) computer and one Apple Silicon Mac (M5, macOS 26 Tahoe) only. On that Mac, `./run.sh`, the page, both engines, `./kill.sh` and Ctrl+C all worked, and the Python tests passed (the tests that run only on Windows are skipped on a Mac). It has not been tried on a Mac without uv, an Intel Mac, macOS 13 or older, Linux, or Windows on ARM64.
- That an Intel Mac, or macOS 13 or older, installs without the neural network is known only from the install conditions (for an Intel Mac, also from the package list uv works out from them) and from tests that pretend ONNX Runtime is missing.
- The page has been checked in Edge and Chrome on Windows (the automatic smoke test ran in Edge) and used in Safari and Naver Whale on the Mac above. It has not been checked in Firefox.
- On the computer the program was made on, the neural network engine gives exactly the results pinned in the tests. On a computer with a different processor, tiny differences in the arithmetic may place a few notes differently (there the tests accept differences of up to 1% of a piece's notes, and on the Mac above they passed that way).
- The sound has only been listened to on the computer the program was made on and on the Mac above. The smoke test only checks, in a muted browser, that playback runs.

## Test pieces

`samples/` holds 12 MIDI files of string music, in the public domain or under CC0, with their parts on separate tracks. `samples/sketches/` holds three sketches of each, with the parts merged: into one track (`one`), into two (`two`: the violins and the rest), and with the start, length and velocity of the notes roughened as if a person had played them (`human`). Open a sketch, separate it and compare the result with the original. Where each piece comes from is described in [`samples/SOURCES.md`](samples/SOURCES.md) (in Korean).

## Licence

MIT ([`LICENSE`](LICENSE)). Third-party material bundled with it (the test pieces, the preview's SoundFont, the Bravura music font, the GitHub mark) and the packages uv downloads are under their own licences, listed in [`docs/licenses.md`](docs/licenses.md) (in Korean).
