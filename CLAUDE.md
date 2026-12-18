# Strings Separator

Takes a MIDI file in which string parts were played into a few tracks lumped together, and separates
the notes into target tracks by part: violin 1, violin 2, viola, cello, contrabass, and `other` for
what fits nowhere. A page in the browser (track view, piano roll, score) shows the result, plays it,
lets single notes be fixed to a track or deleted by hand, and keeps the work on each file for the
next time it opens; a command line does the same in one line. The program renders with the rules
engine: a search whose dozen weights were fitted on the validation works, and which keeps the hard
constraints (ranges, divisi, fixed notes). The engine of the model (the same search with the scores of
a small neural network trained here, ONNX, a local file) can be chosen, on the page and with
`--engine model`; it is not the default because it did not pass the gate: it scored higher than the
rules on the sketches made from scores, but lower on a sketch a person played on a keyboard
(`docs/separation-research.md`, 2.11). The licence is MIT (`LICENSE`).

This file is the guide for whoever works on the program, a person or an agent: where things are
written down, the commands, the layout, the rules, what nobody has confirmed yet, and how to work.

## Where things are written down

| File | What it is |
|---|---|
| `README.md`, `README.en.md`, `README.ja.md` | How to get and use the program, in Korean (`README.md`), English and Japanese, each with a GIF of the page in its language after its first paragraph (`docs/demo/`): getting started, the page, the command line with every option of `render`, how the notes are separated, where the work is kept, what the program needs, and what is not yet confirmed. |
| `docs/manual.html`, `docs/manual.en.html`, `docs/manual.ja.html` | The manual in Korean, English and Japanese: every part of the page, with pictures. Each is one file with its pictures inside; the READMEs give the address where it is read on the web. Their sources are in `docs/manual-source/`. |
| `docs/licenses.md` | Everything that comes from elsewhere, with its licence (Korean). |
| `docs/separation-research.md` | The training data (sources, what was left out, the split, what the data holds) and the engines' scores so far (Korean). |
| `research/README.md` | The research environment: what is fetched from where, its commands in order, its rules (Korean). |
| `samples/SOURCES.md` | Where each test piece came from (Korean). |

## Commands

```
uv run pytest -n auto -q               the Python tests, on every core at once (about a minute on many cores)
uv run pytest tests/test_x.py -q       the tests of one file (while working: those of what was touched)
STRINGS_SEPARATOR_TEST_NO_ONNX=1 uv run pytest -n auto -q
                                       the same as on a computer ONNX Runtime has no wheel for (tests/conftest.py puts
                                       an onnxruntime that fails to import first on the path, the tests' own processes
                                       included): the tests that need ONNX Runtime skip and say why, nothing fails; the
                                       program never reads the variable
STRINGS_SEPARATOR_TEST_TIMES=temp/times.jsonl uv run pytest -q
                                       the whole suite one test after another (it measures), each time limit a test
                                       takes adding a line to that file (the test, the gauge's seconds, the multiple,
                                       and the job's seconds where the job was timed with it): to find the multiples
                                       again (see Rules); the program never reads the variable
node --test "web-tests/*.test.js"      the page's tests (the pure modules of web/, and the score's
                                       drawer on a stand-in canvas)
uv run strings-separator --version     the command line
run.bat --version                      the same through the launcher (run.sh elsewhere)
uv run strings-separator list f.mid    the tracks of a file, with the numbers the options use
uv run strings-separator render f.mid --out-dir temp\try
                                       separate a file (writes f_sep.mid; --help lists the options)
uv run strings-separator render f.mid --safe --auto-divisi-extend-to 2 --auto-track-extend-to 5
                                       auto-arrange's settings (automatic targets only); --safe fails, writing nothing, while a note would go to other
uv run strings-separator render f.mid --engine model|rules|deal
                                       the engine that renders and auto-arranges (without it the program's, rules); when the
                                       model cannot be used the rules render: on stderr the model's own line says what is
                                       wrong with it (once a run), then one line says the rules rendered; a model that
                                       fails while it scores a file says so in a line each time, and that file is the rules'
uv run python tools/dev/make_sketches.py
                                       make samples/sketches/ again from samples/sketches.json
uv run python tools/dev/pin_separation.py --engine rules|deal|model
                                       write tests/pinned/<engine>.json again (what the engine does with every
                                       sample sketch) and print each file's right and other beside the other engines'
                                       (model: the program's trained model; it stops when the model did not run, and
                                       writes tests/pinned/model.made-on.json beside its pin: where the pin was made)
uv run python tools/dev/pin_divisi.py [--out tests/pinned/divisi.json]
                                       write tests/pinned/divisi.json again: which notes the piano roll's divisi switch
                                       shows, by the rules engine's own reading, which web/state.js must equal
run.bat piece.mid [5961] [--engine model] [--no-open]
                                       the page, with a file open (or: uv run strings-separator serve [file] [--port N] [--no-open]);
                                       without a port it takes 5959 or the next free one up to 5978 and says which; the
                                       options of serve pass on as they are
run.bat serve piece.mid --port 5960 --engine model
                                       a server whose pieces open with that engine when none is kept for them; on the
                                       page the engine is a setting of the piece (beside Render: rules or neural network,
                                       each one's last render shown again at once), so one server is enough to hear one
                                       engine against the other; the page says once when the model cannot be used
kill.bat 5959                          end the server on that port (kill.bat list 5959: which servers run; always name the ports: see below)
node tools/dev/page_smoke.mjs [--shots=temp/shots] [--only=roll,hand] [--list]
                                       the page's smoke test: starts its own server on a free port of 127.0.0.1, opens
                                       the page in a headless Edge or Chrome, runs its steps, ends the server (about
                                       13 minutes in the balanced power mode; some steps start servers of their own,
                                       one with --engine model, one whose model is missing: STRINGS_SEPARATOR_MODEL,
                                       for tests only, names another model file);
                                       --only: the steps of those groups only (tools/dev/smoke/<group>.mjs; each begins as
                                       a first visit, so a group runs alone); --list: the steps' names in order, nothing run
node tools/dev/page_check.mjs <url> [--eval=… --click=… --shot=…]
                                       look at one thing in the page (its options are in the file's header comment)
node tools/dev/manual_shots.mjs [--lang=ko|en|ja|all] [--out=temp/manual-shots] [--only=name,name] [--list]
                                       take the manual's pictures from the page itself: every picture that
                                       docs/manual-source/shots.json names, into <out>/<lang>/<name>.webp with their
                                       sizes in <out>/<lang>/index.json; it starts its own server as the smoke test does
                                       and ends it (a window of 1600 × 900, the dark theme, the program's version blanked,
                                       as the demo GIF's); --lang: all (the default)
                                       takes the three; --only: those pictures (their scenes run whole); --list: the
                                       names in order, nothing started; a picture not taken is named, with why, and the
                                       tool ends with status 1 (about a minute a language in the balanced power mode)
node tools/dev/demo_gif.mjs [--lang=ko|en|ja|all] [--out=temp/demo] [--reuse] [--list]
                                       make the GIF that introduces the program (for the top of a README) from the
                                       page itself: a sketch, auto-arrange, a few notes fixed by hand, Render and what
                                       it moved, the score; <out>/demo.<lang>.gif (1000 × 616, about 32 s, at most 5 MB)
                                       and beside it <out>/<lang>/ with its plates, frames and a still of each moment;
                                       it starts its own server as the picture tool does and ends it, and needs ffmpeg
                                       on the PATH; --lang: ko (the default), en, ja or all; --reuse: the frames and
                                       the GIF made again from the plates of an earlier run, no server started (the
                                       stage is still drawn in a headless browser); --list: the moments with their
                                       seconds and captions, nothing started (about 25 s a language in the balanced
                                       power mode)
uv run python tools/dev/build_manual.py [--only ko|en|ja] [--shots FOLDER]
                                       build docs/manual.html, docs/manual.en.html and docs/manual.ja.html from
                                       docs/manual-source/ and the pictures (temp/manual-shots by default), each one file
                                       with its pictures inside and {{version}} as pyproject.toml says it; a picture or a
                                       size that is not there stops it, writing nothing
uv run python tools/dev/set_version.py <version>
                                       write a new version (three numbers, as 0.0.2) into pyproject.toml and the three
                                       READMEs, where it stands as a version (127.0.0.1 stays), then print what is left
                                       by hand: the lock files, the manuals (their pictures show no version), the
                                       release's notes, the zip's size in the READMEs, the tests
uv run --project research pytest research/tests -q
                                       the research tests (they need no fetched data)
```

The research commands run from `research/` as `uv run python <command>.py` (`research/README.md` has
them all, with their options and times):

```
fetch_data.py [--check | --pin <source>]
                                       fetch the training data into research/data/raw/ (the only use of the network)
convert_scores.py [musicnet] [--check] the scores as one MIDI file a movement, into research/data/parts/ (about 7 min)
crosscheck.py                          our MusicXML reader against partitura on twelve works
make_splits.py [--force]               splits.json is frozen (see Rules): it writes nothing when the rule gives
                                       another split, only what would move
evaluate.py --engine deal|rules|model|zones [--set … --variant … --divisi N --drop … --limit N --hints P]
                                       the score sheet, into research/runs/eval/ (model: the program's trained model)
fit_rules.py [--workers N] [--rounds 4] [--check]
                                       fit the rules engine's weights (src/strings_separator/separate/rules.json)
                                       on the validation works; --check scores the file's weights again and says
                                       whether its record holds
fit_rules.py --engine model [--passes] [--check]
                                       fit the model engine's weights into models/separator.json (about 30 min);
                                       --passes only its two last steps (the crossing set to the rules', then
                                       spill), --check as above
fit_doubling.py [--check]              the model engine's doubling threshold, chosen on val, into models/separator.json
score_file.py <file.mid> --sketch 4 --answer vn1=5,vn2=6,... [--engine rules|deal|model] [--divisi N]
                                       score an engine on one file that holds a sketch and its answer
report_data.py                         what the data holds, into research/runs/report/data.md
```

Training and anything else that imports PyTorch run as `uv run --group train python <command>.py`:

```
train.py --name <run> [--hidden 256 …] train the network on the train works, the best epoch on val kept in
                                       research/runs/train/<run>/ (the chosen model: --hidden 256, about 50 min)
evaluate.py --engine net --model runs/train/<run>/best.pt [--device cpu]
                                       the network alone (each note on its most probable instrument, no search)
calibrate.py --name <run>              the two temperatures of its probabilities, fitted on val
export.py --name <run> --models        the ONNX file and its description, checked against the network, into
                                       models/ (export.py --tiny: the tests' small model in tests/fixtures/)
```

uv makes the environment from `pyproject.toml` and `uv.lock` on the first run; nothing is installed
by hand (`research/` has its own pair). The program reads its version from `pyproject.toml`.

## Layout

- `src/strings_separator/`: the package. `midi_io.py` reads and writes MIDI (a file by its path
  only when it is a file of at most `LARGEST_FILE` bytes: `read_midi_file`; a track's name read as
  UTF-8, CP949, CP932 or Latin-1, told apart by its bytes; a time signature of no beats or of a
  denominator above 128 and a tempo of 0 read as none; a meta event mido cannot decode passed over,
  the file's own bytes still the ones written back), `tempo.py`, `meter.py`, `instruments.py` (the
  instrument a track's name plainly says, Japanese words too), `notes.py` which notes are music,
  `project.py` the state of a piece of work,
  `naming.py` the names of saved files, `separate/` the engines (`__init__.py` `separate`, the engine
  that renders and the divisi hint; `prepare.py` the notes as the computation takes them, legato and
  pedal, and the chords; `decode.py` the search: the rules engine's, the one the program renders with,
  and the model engine's, the same search with the network's two terms added; `rules.py` its terms
  and `rules.json` the rules engine's fitted weights; `features.py` each note's input to the network,
  the same function for training and the program; `model.py` the trained model read with ONNX Runtime
  (CPU, one thread), its scores, and why it cannot be used when it cannot (then the rules render),
  said on the terminal through `logging`, once a model file, and with each failure while it scores;
  `doubling.py` a resting track playing a phrase along; `auto.py` auto-arrange and its three
  settings; `deal.py` the dealing engine, kept to compare with; `report.py` what went to other and
  why; `progress.py` where the engines are, written for a watcher, and the stop it may ask for,
  which does nothing when nobody watches), `sketch.py` merges the parts of a piece into a sketch
  with its answers, `cli.py` the command line (with `serve`; `render` writes over no file its run
  reads, and writes each result whole, through a `.part` beside it), `server.py` the server of the
  page (standard library only; keeps nothing in memory between requests, but a render or
  auto-arrange that carries a `job` name is held in `server.jobs` while it runs, so that it can be
  asked how far it is and stopped; it answers HTTP/1.1 and keeps a browser's connections: closing
  each one itself left its loopback ports waiting, which now and then cost the browser a connect; a
  connection the other side breaks while it waits for a request, while its request line and headers
  are read, or while an answer is written ends there quietly, with no traceback; anywhere else a
  ConnectionError is a fault like any other: one the program's own code raises in a POST is answered
  with 500, and so is a ValueError, KeyError or TypeError raised inside the engines, while what a
  request itself gets wrong is a 400; every answer says `Cache-Control: no-store`,
  `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'`; what a refused
  request sends is read for two seconds and a MiB at most; a file opened by its path is read by
  `midi_io.read_midi_file`, and a save folder or name pasted with its quotes is taken without them;
  a POST /api/quit from this computer ends it after its answer (kill.bat asks so); off Windows it
  takes a port again at once while the connections of the server before it wait out their
  TIME_WAIT: `_reuse_address`, SO_REUSEADDR, which on Windows would let two servers share a port),
  `messages.py` its sentences in three languages, `userdata.py` the user's folder: the work state of
  each file.
- `web/`: the page, plain ES modules (and `theme.js`, a classic script that sets the theme before
  anything is drawn), no build step. Pure (no document; Node tests them): `state.js` the rules of
  the page's state (the targets and their own settings, the hand on notes, undo, what the roll
  shows and the staves of the score, the clef a viola's staff is shown in, what of the work is kept,
  the engine a file opens with and each engine's last result for a switch, the notes the two
  engines' last results place differently, what Escape takes, a number field's focus), `mix.js`
  mute, solo, volumes, view, what sounds and what is drawn pale, `geometry.js` time, places,
  colours, the roll's pitch axis, what a press or a box chooses, where the menu stands, the panes'
  heights and the score's bands, scroll, zoom and words, the mark of a note the engines place
  differently, `soundfont.js` reading a SoundFont, `i18n.js` every sentence in three languages,
  `notation.js` the score's arithmetic (the bars of a file, its ticks and the score's, a staff's
  notes on the grid as one voice, note values, the names of the notes and their accidentals, beams,
  clefs and octave lines, the two staves of a grand staff, the score of a staff), `engrave.js` a bar
  of it as what is drawn (places, stems, beams, rests, signs), `progress.js` how far a render or
  auto-arrange is (a job's name, the sentence and the bar of the server's answer, the time that
  remains, when Cancel is on, whether an answer still applies, when a stop is asked again).
  Touching the page: `app.js` the state, the start, the controls (the names of those drawn as signs,
  for screen readers), the progress bar and Cancel (the message line busy for screen readers while a
  request is watched), and the time axis, `rows.js` the track rows (with a viola's clef button),
  `roll.js` the piano roll's pane, `score.js` the score pane (its staves worked out and kept),
  `score_view.js` the staves drawn with Bravura (on the canvas it is handed, so that Node tests it on
  a stand-in), `choosing.js` the
  gestures that choose notes, `menu.js` the menu of the chosen notes (its entries in the page's
  language, as every sentence) and the hand's keys, `hand.js` the hand and undo, `keeping.js` the
  work on a file kept between visits, `panels.js` the source and range panels, `playing.js` the
  transport and the sound's controls, `sound.js` the player (Web Audio), `draw.js` the canvases,
  `api.js` the server's requests, `tips.js` help balloons, `theme.js` dark or light; with
  `index.html`, `style.css`, and `fonts/` the score's music font (Bravura, SIL OFL 1.1) with its
  licence.
- `models/`: `separator.onnx` the trained network of the model engine (about 10 MB) and
  `separator.json` its description: what it was trained on and how, its calibration and checks, the
  model engine's weights and centres, its doubling threshold, and the records of their fits. Written
  by `research/export.py`, `fit_rules.py --engine model` and `fit_doubling.py`, never by hand.
- `web-tests/`: Node tests of the pure modules and of the score's drawer (`score_view.test.js`, on
  a stand-in canvas that records what is drawn); `pieces.js` the seeded random pieces that several
  of them share; `manual_shots.test.js` (the picture tool and `docs/manual-source/shots.json` name the
  same pictures), `demo_gif.test.js` (the demo GIF's story, cameras, times and captions) and
  `first_page.test.js` (the root `index.html`'s own script, run with stand-ins for the browser's
  language). `tests/`: pytest; `tests/pinned/rules.json`,
  `deal.json` and `model.json` what each engine does with every sample sketch
  (`test_rules_pinned.py`, `test_deal_pinned.py`, `test_model_pinned.py`); `tests/pinned/divisi.json`
  which notes the divisi switch shows (`test_divisi_pinned.py`); `tests/pinned/model.made-on.json`
  where the model's pin was made (system, machine, processor as Python names it, ONNX Runtime's
  version; written with the pin by `pin_separation.py --engine model`): on a computer like that one the
  model's pin is compared to the note, elsewhere each sketch's `right` and `other` within 1% of its
  notes (at least 2), and the noted ONNX Runtime must be the installed one; `tests/helpers.py` what
  the tests share: `needs_runtime` marks a test that needs ONNX Runtime (it skips, with the one
  reason, where ONNX Runtime cannot be imported), `in_time` and `time_limit` a time limit as a
  multiple of a gauge timed just before the job (`python_gauge`, `runtime_gauge`: see Rules),
  `page_words` the page's words in a language, `names_in_brackets` and `not_the_pages` the names a
  document gives in square brackets and those of them that are no word of the page; `test_helpers.py`
  the measure of time, and that the gauges run nothing of the program; `tests/conftest.py` and
  `tests/fixtures/no_onnx/` (an `onnxruntime` that fails to import) are
  `STRINGS_SEPARATOR_TEST_NO_ONNX`; `tests/fixtures/tiny.onnx` and `tiny.json` a small untrained model
  the tests use; `test_readme.py` (the three READMEs: one outline, the manual and the zip of this
  version, every option of `render`, the page's controls named in square brackets as the page names
  them in that language) and `test_manual.py` (the three manuals: one outline, built from their
  sources, the page's own names, the menu's entries quoted in the manual's own language, the overlay
  a picture shown smaller than it is opens in, nothing fetched); `test_public_files.py` (no file of
  the repository points at a folder it does not hold or names a step of the work by a number or a
  code, and no document says who decided something or whose a file was: the documents say what the
  program does; and no file has a name outside ASCII, which some programs cannot unpack from a zip;
  its checks are functions of the files' names and texts: `HELD_TO` what is looked for,
  `kinds_holding` which file is held to what, `found_in` the lines found, `public_tree` this folder's
  files, `names_outside_ascii` the names outside ASCII, `tracked_public_names` the tracked files
  (`None` in a folder that is no git repository of its own, such as one unzipped from a zip, where
  the test of the names is skipped); the forms it knows: a stage's number in the three languages, a
  code in brackets or after a comma, and the word for a task, a ruling or a decision in the three
  languages with a number or a code after it).
  `soundfonts/`: MuseScore_General (`.sf3`, about 40 MB, in the repository) with its licence.
- `tools/dev/`: `make_sketches.py`; `pin_separation.py` (the pins of the engines); `pin_divisi.py`
  (the pin of the divisi switch's reading); `browser.mjs` (a headless browser over the DevTools
  protocol: a call on a connection that has closed is refused at once, and so are the calls waiting
  when it closes; the browser's end is waited for, a few seconds at most, before its temporary folder
  is removed, and a folder that still cannot be removed is named on stderr and changes no tool's
  status; a window drawn with more pixels than the page's when asked, for pictures that are enlarged),
  `page_check.mjs`, `page_smoke.mjs` (see Commands) with its steps in `smoke/`: a file a
  group (`frame`, `rows`, `sound`, `saving`, `roll`, `hand`, `keeping`, `kinds`, `auto`, `engines`,
  `score`, `progress`, `differs`), `machinery.mjs` (the servers, the browser, the run, what a group
  file is given; another tool takes from it the free port, the server of its own with a user's
  folder in the tool's temporary folder, the copies of the samples and a first visit) and what
  several groups use (`helpers.mjs`, with `holding`, which holds a function of the page, such as a
  request to the server, until the step lets it go; `helpers_roll.mjs` choosing and the menu;
  `helpers_keep.mjs` the work kept); `manual_shots.mjs` (the manual's pictures; its `UNVERSIONED`,
  which the demo GIF's tool takes too, blanks the program's version in them, its place kept) and
  `build_manual.py` (the manuals); `demo_gif.mjs` (the GIF that introduces the program) with
  `demo_stage.html` (the stage its frames are drawn on); `set_version.py` (a new version).
- `research/`: the training data, the score sheet, training and the fits, in a uv environment of its
  own (`research/pyproject.toml`; PyTorch only in its `train` group). `lab/` the modules its commands
  use (`fetch`, `musicxml` our MusicXML reader, `strings` instruments from part names, `corpus` the
  parts files and their index, the kept sketches and `train_works`, the only way training takes
  works; `guard` the check of added works against the works measured on; `splits`, `metrics`;
  `examples` the training examples, shaken anew each epoch; `net` the network (PyTorch);
  `baselines` the engines of the score sheet: the program's `model`, `rules` and `deal`, `zones`, and
  `net` the network alone), the commands (see Commands: `evaluate.py`, `fit_rules.py`,
  `fit_doubling.py`, `score_file.py`; `train.py`, `calibrate.py`, `export.py`; and the data's
  `fetch_data.py`, `convert_scores.py`, `crosscheck.py`, `make_splits.py`, `report_data.py`),
  `tests/`. Committed: `manifests/` (every file to fetch, pinned), `tables/` (tables checked by eye),
  `splits.json`. Not in git: `data/` (fetched, converted, kept sketches) and `runs/` (what the
  commands write: the sheets, the training runs and their weights, the fits' measures).
- The documents: the READMEs (`README.md` in Korean, `README.en.md`, `README.ja.md`); `docs/`:
  `manual.html`, `manual.en.html`, `manual.ja.html` (the built manuals, each one file with its
  pictures inside as WebP, under 6 MB; made by `tools/dev/build_manual.py` only) and `manual-source/`
  (`shell.html` the frame the languages share, with its looks and its script: the contents that follow
  the reading, the quick start's pictures that go on by themselves, and the one overlay in which a
  picture shown smaller than it is opens at its own size, by the mouse or the keyboard, its picture
  lent by the picture pressed; `ko.html`, `en.html`, `ja.html` the words, `shots.json`
  the pictures' names, a line each; the pictures themselves go to `temp/manual-shots/`, never into
  git), `licenses.md`, `separation-research.md`, and `demo/` (`demo.ko.gif`, `demo.en.gif`,
  `demo.ja.gif`: the GIF at the top of each README, in its language, made by `tools/dev/demo_gif.mjs`
  into `temp/demo/` and copied here as they are; made again and copied when a release changes what
  they show, not for every change of the page, since each remake adds about 13 MB to the history for
  good); at the root `index.html` (the first page of the site
  on GitHub Pages: it sends a visitor to the manual in the browser's language) and `.nojekyll` (empty).
- The launchers (`run.bat`, `run.sh`, `kill.bat`, `kill.sh`), `samples/` (the test pieces; their
  sketches in `samples/sketches/`), `LICENSE`.
- `user/` (or the folder `STRINGS_SEPARATOR_HOME` names), not in git: what the program keeps for the
  person who uses it, made when first needed; `sessions/` holds the work state of each file, found by
  the file's content. `temp/`, not in git either: what the tools and the checks make on the way, which
  may be deleted at any time. Neither goes into any repository.

## Rules

- **The original MIDI file is never overwritten** (nor, by `render`, any other file its run reads),
  and the source tracks are written back byte for byte. Notes are never moved, trimmed, quantized,
  merged or dropped: a target note has the start, length and velocity of its source note.
- **Nothing leaves the computer.** The server listens on 127.0.0.1 only; rendering and saving use
  no network. The network is used when uv installs, and in `research/` to fetch training data.
- **Licences.** What is shipped (the program's code, its libraries, the model, the SoundFont,
  fonts) and the data a model is trained on allow commercial use and redistribution: MIT, BSD,
  Apache-2.0, CC0, CC BY, public domain, OFL for fonts. Everything else may inform an idea, never
  supply code or data. A tool that only runs for research or training and is not shipped (in
  `research/`: PyTorch's own dependencies such as typing_extensions under PSF-2.0, and NVIDIA's CUDA
  libraries under NVIDIA's terms) needs only to allow that use. Whatever comes in, shipped or not, is
  entered in `docs/licenses.md` (`tests/test_licences.py` checks the packages); ffmpeg, which only
  the demo GIF's tool calls on the computer it runs on, is not.
- **Rendering has no randomness**: the same input and settings (and model file) give the same result.
- **A stop leaves nothing behind**: a render or auto-arrange stopped through its `job` leaves by
  `progress.Stopped`, which no `except` on the engines' paths may catch, and the page lays nothing
  of it: the piece stays as it was when the run began (when the render followed a change the page
  had just made, that change stands and Render stays on until a render is laid:
  `state.staleRender`); watched or not, a render gives the same result.
- **What the engines do with the sample sketches is pinned** (`tests/pinned/`): when an engine was
  changed on purpose, write its pinned file again with `tools/dev/pin_separation.py` and say in the
  commit message how `right` moved (the tool prints it); the divisi switch's reading likewise with
  `tools/dev/pin_divisi.py`, saying how each case's divisi count moved (the tool prints them).
- **When the model is trained again, `models/separator.json` is written again, then the sheets and
  the pins**, in this order: `train.py`, `calibrate.py`, `export.py --models` (the model and a new
  description, without weights), `fit_rules.py --engine model` (the weights; a doubling threshold
  chosen on the placements of other weights is dropped), `fit_doubling.py` (the threshold), the
  sheets on val (`evaluate.py --engine model`; the test set only for a gate, once), then
  `pin_separation.py --engine model`. The `--check`s of the two fits must hold after it.
- **The model engine's crossing weights are the rules engine's** (`cross`, `cross_step`): its fit
  lowers them on the printed scores of val, where parts cross, but played by hand the notes of a
  chord keep the order of their pitches (`docs/separation-research.md`, 2.11). `fit_rules.py
  --engine model` sets them after its search and keeps what the search found in the record;
  `tests/test_model.py` guards it.
- **Test first**: write the test, watch it fail, then implement. Tests clean up their temporary
  folders (pytest is set to remove them).
- **A test that guards how long a job takes fails on no fixed number of seconds**: its limit is a
  multiple of a gauge, a small fixed job of the same kind (plain Python of the kind the search is, or
  ONNX Runtime running the tiny model of `tests/fixtures/`) timed just before the job on the same
  computer and under the same load (`tests/helpers.py`: `in_time`, `time_limit`, `python_gauge`,
  `runtime_gauge`), so that the limits hold with `-n auto` as well. The
  multiple is H × (the job's slowest time ÷ the gauge's fastest, over the records), H being the
  headroom the test's limit in seconds once left in the balanced power mode and never more than 4, so
  that a job ten times slower still fails; but no limit is shorter than one gauge (a job far smaller
  than its gauge is held at one gauge, and its test guards a blow-up only), and the test of a stop,
  which guards that a stop is heard at all rather than a speed, keeps about the 1.5 s it had in the
  balanced mode (15 gauges). Each multiple stands beside its test with what was measured, in which
  power mode, and how; `STRINGS_SEPARATOR_TEST_TIMES` (see Commands) gives the records to measure
  them again. A wait that only ends a test that would otherwise hang is no such limit.
- **Tests, the smoke test and a server started for a check point the user's folder elsewhere**
  (`STRINGS_SEPARATOR_HOME`; for a check server, a folder under `temp/`): nothing is written into the
  repository's `user/`. The work kept for a piece is found by the file's content, so a check that
  opens a sample on a server with the real folder writes over the work kept there on that sample.
- **The work state kept for a file has a version** (`userdata.SESSION_VERSION`): it is raised whenever
  the stored shape changes (a field of the state or of the page's part added, renamed or given another
  meaning), and a program neither takes up nor writes over what a newer version kept.
- **Never run two pytest runs at the same time**, the program's and the research's included: they
  share pytest's temporary folder, and one removes the other's files. One run with `-n auto` is one
  run (its workers do not clash). One run after the other.
- **The test pieces and MusicNet's works are never trained on.** For the two score corpora it is
  enforced by their split (`research/splits.json`, pinned by its tests): the four quartets of
  `samples/` in test and the scores of MusicNet's works in `held`, by id; MusicNet itself never
  trains. A corpus added later is guarded by `research/lab/guard.py` (`clashes`): training takes its
  works only through `lab/corpus.py`'s `train_works`, which drops every added work whose notes are
  largely those of a protected file (the test pieces, MusicNet's recordings, the parts of the val,
  test and held works), or whose composer, catalogue number or title names a test piece, a MusicNet
  work, a test composer or a work the split keeps out of training, under the spellings it knows;
  in doubt it drops. It does not check licences (that is done by hand first) and knows only the
  spellings and catalogues written into it; an added corpus goes into training only, never into val
  or test, since `splits.json` stays as it is (`research/README.md`, "새 자료를 더할 때").
- **`research/splits.json` is a promise every score measured on it rests on**: changing it makes
  every earlier score incomparable. Data added later goes into training only.
- **Text.** The page's sentences live in `i18n.js` and the server's in `messages.py`, in Korean,
  English and Japanese from the start; none are written into scripts or HTML, and the `title`
  attribute is not used. The command line speaks English. In a document or on the page a word is chosen
  by its context in that language; a term is made uniform only where two words for one thing would
  mislead (Japanese says 戻す or 復元 for restore, as the sentence asks).
- **The three languages of a document are changed together**, in one commit: the READMEs and the
  manuals' sources, each written as that language is naturally written, naming a control as
  `web/i18n.js` names it in that language. `tests/test_readme.py` and `tests/test_manual.py` hold
  their skeletons to each other. The READMEs give a control's name in square brackets (`[Render]`)
  and use square brackets for nothing else outside code (a link's words are followed by its address):
  `tests/test_readme.py` holds every name in brackets to the page's words in that language and asks
  for each control it lists. The one exception is an image's words (`![…](docs/demo/…)`, the README's
  GIF): they are a link's words, and a control named in them stands without brackets, which would break
  the Markdown.
- **The manuals are built, never written**: `docs/manual*.html` are made by `tools/dev/build_manual.py`
  from `docs/manual-source/` and the pictures of `tools/dev/manual_shots.mjs` (`tests/test_manual.py`
  holds each to its source); a change of the page that a picture shows means taking the pictures again
  and building. The pictures are taken of copies of the samples on a server of the tool's own and show
  no path of the computer they were taken on: a save folder is shown as `C:\Music\strings`, and a
  picture whose page still shows a path of the home folder, the temporary folder or the repository is
  not taken. Nor do they show the program's version (its label blanked, its place kept), so that a new
  version alone calls for no new pictures. A manual holds each picture once: its overlay, where a
  picture shown smaller than it is opens at its own size, borrows the picture pressed.
- **The version is changed with `tools/dev/set_version.py` only**, then what it prints is done.
- **Every rule of the page lives in a pure module** (`state.js`, `mix.js`, `geometry.js`,
  `soundfont.js`, `i18n.js`, `notation.js`, `engrave.js`, `progress.js`) with a Node test; the code
  that touches the page never repeats one.
- **The page's sentences are keys of `web/i18n.js`**, written in the code only as a literal
  `t('…')` or as a family put together where it is used (`` t(`theme.to.${to}`) `` names every key
  that begins with `theme.to.`), or in HTML as `data-i18n*` or `data-tip` (tests read them that way).
- **Playing never writes on the message line** (`#message`): the sound speaks in `#sound-status`.
- **A change of the page is proven by a step of the smoke test** (`tools/dev/smoke/`) and by looking
  at the pictures it takes. Its steps open copies of the samples in its own temporary folder
  (`piece(name)`), never the files of `samples/`. The sound itself cannot be checked by an agent:
  a person listens.
- **Keys are read with `e.code`** (with a Korean input method `e.key` is "Process"). After a select
  or a checkbox changes, focus is dropped so that Space always plays; a number field keeps it
  while its arrow (spin button or arrow key) is held, and drops it when the arrow is let go after a
  step (`state.numberFieldFocus`).
- **The unit of choosing is the note**, and a hand action (fix, delete) touches only the side of a
  note the piano roll shows: of a note on two tracks, the one whose row is in view.
- **The score only reads**: it shows exactly the tracks the roll shows (`state.shownTracks` is the
  one rule of both), its grid moves no note of the file or the work, nothing on it makes Render due,
  and notes are chosen in the roll only.
- **Doubling** is the name of what was once called unison (the piece's setting and the roll's mark),
  and a target track has its own divisi, doubling main and doubling sub (none: the piece's).

## On Windows

The program was made and tested on Windows; most of these hold on any computer.

- `.bat` files must have CRLF line endings (a test checks it): with LF, `goto` in cmd goes astray.
  `.sh` files have LF and are marked executable in git (`git update-index --chmod=+x`).
- **Never listen on any address but 127.0.0.1**, not even in a throwaway experiment: a listener on
  `0.0.0.0`, `""` or `::` makes Windows put a firewall prompt on the screen. The program needs no
  firewall rule at all.
- **Never start a bare `python`, `python3` or `py`**: it may be another interpreter than the one uv
  gives the project, and `python -` hangs waiting for input. Always `uv run python`.
- **Never run `kill.bat` or `kill.sh` without ports in a test or a check.** Without ports it asks
  every listener of the computer and ends each real Strings Separator server, including one someone
  is working with.
- Both kill scripts go by the server's own answer (`Server: strings-separator/…`) and by nothing
  else, end the server's process only (not what it started, such as a browser), and `kill.sh` refuses
  to work without curl. kill.bat first asks the server to end itself (POST /api/quit), so that the
  window run.bat started closes by itself, and ends it outright when it does not (a server that does
  not know the request answers no `"ending": true`; one that says so and still listens on its port
  after 10 s: a process that no longer does may be another program that Windows gave the server's
  number, and is left, the server said to have ended); kill.sh sends SIGINT, as Ctrl+C does. Off
  Windows the server takes its port again at once (`server._reuse_address`; on Windows only the
  rule's value for macOS and Linux is tested, and the test that binds again is skipped). On Windows
  `run.sh` can be tried only in Git Bash (`--version`), which has neither `lsof` nor `ss`.
- When a Python script prints Korean to a console that is not UTF-8, set `PYTHONUTF8=1`.

## What nobody has confirmed

Be plain about these when you report, and do not claim more than was run. The READMEs list the same
for the people who use the program ("Not yet confirmed").

- The program has been run on one Windows (x64) computer and one Apple Silicon Mac (M5, macOS 26
  Tahoe, uv already installed) only. On that Mac, `./run.sh`, the page, both engines, `./kill.sh` and
  Ctrl+C all worked (a server ended either way and started again at once took the same port), and
  the Python tests passed (those that run only on Windows are skipped on a Mac; in a folder unzipped
  from a zip the test of the files' names is skipped too, since it needs the repository's list of
  files). It has not been tried on a Mac without uv, an Intel Mac, macOS 13 or older, Linux, or
  Windows on ARM64.
- That an Intel Mac, or macOS 13 or older, installs without the neural network (and separates with
  the rules) is known only from the install conditions in `pyproject.toml` (for an Intel Mac, also
  from the packages uv works out from them) and from tests that pretend ONNX Runtime is missing.
- The page has been checked in Edge and Chrome on Windows (the smoke test ran in Edge) and used in
  Safari and Naver Whale on the Mac above; it has not been checked in Firefox.
- On the computer the program was made on, the model engine gives exactly the results pinned in
  `tests/pinned/model.json`. On a computer with another processor, tiny differences in the
  arithmetic may place a few notes differently; there the tests accept differences of up to 1% of a
  piece's notes, and on the Mac above they passed that way.
- The sound has been listened to only on the computer the program was made on and on the Mac above;
  the smoke test only checks, in a muted browser, that playback runs.

## How to work here

- **Write the test first** and watch it fail (see Rules). Run the tests in proportion to the change:
  - while working, only the tests of what was touched (`uv run pytest tests/test_x.py -q`, and the
    smoke test's groups for the parts of the page touched, `--only=<group>`);
  - when a change is done, once: the whole Python suite on every core (`uv run pytest -n auto -q`,
    about a minute on many cores), `node --test "web-tests/*.test.js"` and the smoke groups touched;
  - before a release, or when what they all share changed, everything, one after the other (never
    two pytest runs at once): the whole suite, the same with `STRINGS_SEPARATOR_TEST_NO_ONNX=1`,
    `uv run --project research pytest research/tests -q`, the page's tests, and the whole smoke test
    (`node tools/dev/page_smoke.mjs --shots=temp/shots`, about 13 minutes).
- **Look at the page without a window:** run the smoke test with `--shots=temp/shots` (or only the
  groups a change touches, with `--only=`), then open the pictures and look at them. A change of the
  page gets a step in the group of `tools/dev/smoke/` it belongs to; say what the pictures show. For
  one thing at a time there is `tools/dev/page_check.mjs`.
- **A server started for a check** gets a port and a user's folder of its own
  (`STRINGS_SEPARATOR_HOME=temp/check-home uv run strings-separator serve --port N --no-open`: with
  the real folder, a sample opened there writes over the work kept on it, since kept work is found by
  the file's content), and only that port is ended (`kill.bat N`). Tests open no visible browser.
- **Say in which power mode a time was measured.** The smoke test's 13 minutes are of Windows'
  balanced power mode; a quieter mode runs the searches and the tests much slower.
- **An agent cannot hear.** The sound is judged by a person who listens; say what was measured
  instead, and ask the person who listened for bar numbers when something sounds wrong.
- **The documents.** Code, comments, commit messages and this file are in English;
  `docs/licenses.md`, `docs/separation-research.md`, `research/README.md` and `samples/SOURCES.md`
  are in plain, everyday Korean. The READMEs and the manuals are in Korean, English and Japanese,
  each written as that language is naturally written, in plain words; they change together when the
  program changes, and they name a control as the page names it in that language (`web/i18n.js`).
  The manuals are changed in `docs/manual-source/` and built (see Rules).
