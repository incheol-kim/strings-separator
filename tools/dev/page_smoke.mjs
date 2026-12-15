// The smoke test of the page: starts the server itself, opens the page in a headless browser and
// goes through the steps of the groups below, in this order.
//
//   node tools/dev/page_smoke.mjs [--shots=<folder>] [--only=<group>,<group>] [--list]
//
//   --shots=<folder>  pictures of the page: `context.shot("name")` saves <folder>/name.png
//   --only=<groups>   only the steps of these groups (in the order below); each begins as a first visit
//   --list            the names of the steps, in the order they run, and nothing else
//
// It prints each step's name with `ok` or `FAILED: <why>`, stops at the first failure and ends with
// status 0 (all ok) or 1. The steps live in smoke/, a file a group (smoke/machinery.mjs says what a
// group file is and what its steps are given; smoke/helpers*.mjs hold what several groups use). A
// step goes into its group's file, at the place it is to run; a new group is a new file, named here.

import { run } from './smoke/machinery.mjs';
import frame from './smoke/frame.mjs';
import rows from './smoke/rows.mjs';
import sound from './smoke/sound.mjs';
import saving from './smoke/saving.mjs';
import roll from './smoke/roll.mjs';
import hand from './smoke/hand.mjs';
import keeping from './smoke/keeping.mjs';
import kinds from './smoke/kinds.mjs';
import auto from './smoke/auto.mjs';
import engines from './smoke/engines.mjs';
import score from './smoke/score.mjs';
import progress from './smoke/progress.mjs';
import differs from './smoke/differs.mjs';

await run({ frame, rows, sound, saving, roll, hand, keeping, kinds, auto, engines, score, progress, differs });
