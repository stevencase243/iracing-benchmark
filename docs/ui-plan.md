# iRacing Benchmark: UI improvement plan

7 Dec 2026, after v0.6.0. A plan for review, nothing here is built yet.

The app measures well, but it hides its main job. Finding settings for an fps goal is split across Settings, a pop-up and the Sweep tab, and Results never says why a run was slow or what to do next. The five changes that would help most:

1. **One Tune page for the fps goal:** goal box, Quick recommend, and Measure my PC (Full sweep), with costs shown in fps.
2. **Results says why and what next:** "CPU limited: main thread at 96% of a core", then buttons for Hit a goal, Analysis files and Submit.
3. **Each recommended change shows its own fps gain**, biggest first, so you can choose what to keep.
4. **Sweep results lead with fps and are sorted by cost**, with the milliseconds and noise figures behind a Details toggle.
5. **Quick fixes:** no league numbers in the app, Submitted remembered, status messages that fit, consistent wording.

League results belong on the leaderboard only, not in the app.

## Home page

Home works, but it gives a lot of space to things you set once (account, PC name) and the run panel is tight. The biggest gap is that the app's main purpose, finding settings for an fps goal, doesn't appear on Home at all.

**Problems found**

- The scene card has a "LEAGUE BEST" fact. League results belong on the leaderboard, not in the app.
- "LENGTH" always says "3 passes of 45 s, about 5 min", even for a sweep or a shorter test.
- The account card takes a full row for something done once. When you're signed in it still shows the PC name and nickname fields. Now that Discord sign-in is needed to submit, it isn't clear what the nickname is still for.
- The status line under Run benchmark is only two lines tall, so longer messages (errors, "close the sim first") get cut off.
- Presets can be picked in two places, the Home rows and the segmented control on Settings. They stay in sync, but it's one more thing to learn.
- **Leaderboard** in the top bar looks like a tab but opens the browser instead.

**Proposed changes**

1. Add a third panel, "Hit my fps goal", under the scene: goal box, Average or 1% low, and two buttons, **Quick recommend** (minutes) and **Measure my PC** (the full sweep, about 3 hours). This puts the app's main job on the first screen.
2. Fold the account card into the top-right chip once signed in. Clicking the chip opens a small menu: PC name, sign out. Only show the big card while not signed in, since sign-in is needed to submit.
3. Remove LEAGUE BEST from the scene card.
4. Make the status area grow to fit its message, and show errors in the accent colour with a "what to do" line.
5. Mark Leaderboard with an outward arrow (↗) so it's clear it opens the browser.

## Results page

Results shows the score clearly now, but it stops at "how fast" and never says "why" or "what next", which is what people want after a run.

**Problems found**

- Nothing in plain words says what limited the run. The table has a "LIMITED BY" column (CPU or GPU), but the score card doesn't, and that's the first question everyone asks.
- After a run there's no route to fixing it. Recommend settings is on another page.
- "Submitted ✓" isn't remembered. Open the same run later and the button says Submit again, so it's easy to send a run twice.
- The compare chart only compares presets on one screen test. You can't put two runs of the same preset side by side, such as before and after a Windows change.
- Half the score card is league numbers: the verdict ("Above league average"), League avg, Best same CPU and the spread chart. League results belong on the leaderboard.
- History is a separate pop-up with no filter by scene or screen, no PC column and no way to delete a bad run.

**Proposed changes**

1. Add a "What held it back" line under the gauge, for example "CPU limited: iRacing's main thread was at 96% of a core", with a link to the matching tip.
2. Add a **Next step** row: "Hit a goal" (opens Recommend with this run), "Analysis files", "Submit".
3. Store the submitted state in the result file, so Submit shows "Submitted ✓" for good.
4. Let the compare chart pin any two runs from History, not just the latest of each preset.
5. Move History into the Results page as a list under the switchers, with filters and a delete button (move to a Deleted folder, so it can be undone).
6. Remove the league verdict, League avg, Best same CPU and the spread chart. Use the space for your own numbers: 1% and 0.1% lows, CPU and GPU time per frame, and the "What held it back" line.

## Settings and recommendations

The Settings page mixes three jobs (editing test settings, the fps goal, and tools such as the log), and the fps goal, the app's main purpose, is squeezed into its side panel.

**Problems found**

- The side panel holds preset picker, Load/Save profile, fps goal, Undo, "Make replay settings match in-car", Results and analysis files, the log and a disclaimer. Too much for one column, and the fps goal doesn't stand out.
- The word "profile" means two things: Load/Save profile here (a saved set of test settings), and a sweep profile on the Sweep page (measured costs). Easy to mix up.
- There are two fps goal boxes, one here and one on the Sweep page. The Sweep page one is copied over when you press Find settings.
- The recommendation window lists changes but not what each one is worth. You see the total, not "Night shadows off: +6 fps", so it's hard to choose which to keep.
- "(rough)" is explained only in small print at the bottom. When most lines are rough there's no nudge to measure them.
- "Results and analysis files" is now also on Results (Analysis files), so the copy here is a duplicate.
- The log is useful for us but looks like developer output to a league member.

**Proposed changes**

1. Give the fps goal its own page, **Tune** (see the order of work), and keep Settings for editing the test's settings only.
2. Show each recommended change's own fps gain in the recommendation window, sorted biggest first, with a small bar.
3. When three or more lines are rough, show a banner: "Some of these are guesses. Measure my PC (about 3 h) for exact numbers" that starts a Full sweep.
4. Rename Load/Save profile to Load/Save settings file.
5. Remove the duplicate Results and analysis files button, and move the log behind a small "Show log" link.

## Sweep page

The Sweep page is solid underneath, and the Full sweep option already exists. The page speaks in engineer terms, though, and its results lead with milliseconds instead of fps.

**Problems found**

- The cost table's first number columns are "CPU ms" and "GPU ms". Most people only care about the fps column, which sits fifth.
- Rows are in the settings' own order, not by cost, so the expensive ones don't stand out.
- Words like "baseline drift", "noise ±0.12 ms" and "worst 1% work" are fine for us but mean nothing to most league members.
- The display mode is a dropdown of long labels, while Home uses the screen tiles with icons.
- The replay dropdown has no label.
- There's no clear finish time. It says "about 1.5 h" in the menu and then "N min left" once running, but never "done around 4:30 PM".
- "Find settings for my goal" sits above the table, separate from the fps goal box on the left.

**Proposed changes**

1. Lead the cost table with fps change and the bar, sorted biggest cost first. Move CPU and GPU ms to a "Details" toggle.
2. Put the jargon lines (drift, noise, worst 1%) under the same Details toggle, with one plain sentence on top, such as "Measured on your PC on 7 Dec, results are reliable to about ±0.5 fps".
3. Use the same screen tiles as Home for the display mode, and label the replay menu.
4. Show "Finishes around 4:30 PM" before you press Start and while it runs.
5. Fold this page into the Tune page, so goal, quick estimate and full measurement live together.

## Overlay, pop-ups and wording

These are smaller fixes that make the app feel finished.

- **Overlay:** the ✕ hides it with no way to bring it back during that run. Make ✕ shrink it to a small fps pill instead. It also sits top-centre, which on triples is the middle of the main screen. Remember where it was dragged to.
- **Same idea, different words:** Home says "screen test", Sweep says "display mode", the leaderboard says "Own screens" and Home says "My own screens". Use "screen test" everywhere, and "My own screens" everywhere.
- **Plain Windows pop-ups:** sign-in, errors and "close the sim first" use grey Windows message boxes that look out of place. Use one dark in-app dialog style.
- **First run:** there's no first-run guide. A three-step strip on Home (sign in, pick a screen test, run) would replace most of the README for new members.
- **Units and labels:** fps numbers sometimes have "fps" and sometimes not. Always show the unit next to big numbers.

## Found on screen

Every page opened at the normal size (1400×900) and the smallest the window allows (1240×780).

- **Fixed already in v0.6.0:** Settings estimated Medium at 59 fps from a High run when it measures 42. Estimates made from a heavy run were badly inflated. Checked against 12 pairs of measured preset runs, the worst error is now 13%, down from up to 160%.
- **At the smallest size, Home cuts off the bottom of the run panel.** The status line and progress bar are hidden, so you can't see what a run is doing. The account card's text is also clipped.
- **At the smallest size, Results hides part of the score card.** Removing the league numbers fixes this.
- **The fps chart starts with a spike to about 80 fps** in the first second of every pass, which squashes the rest of the chart. Drop the first second from the chart.
- **Settings shows an empty gap** in the side panel where Undo sits when there's nothing to undo.
- **Each setting shows its raw iRacing key**, such as [MaxCarsToDraw]. Useful for us, noise for most people. Show it on hover instead.

## Order of work

Three releases, smallest risk first.

| Release | What's in it | Size |
| --- | --- | --- |
| 1. Quick fixes | Remove league numbers from Home and Results, status area that fits, ↗ on Leaderboard, remembered Submitted state, units, duplicate button and log tidy-up, Load/Save settings file rename | About an hour |
| 2. Results says why and what next | "What held it back" line, Next step row, each change's own fps in the recommendation window, "measure my PC" banner when most lines are rough | Half a day |
| 3. Tune page | One page for the fps goal: goal box, Quick recommend, Measure my PC (Full sweep), measured cost table in fps, finish time. Replaces the Sweep tab and the goal panel on Settings | A day |

History inside Results, compare any two runs, the in-app dialogs, the overlay pill and a first-run strip can follow in any order after that.

**Open questions**

- [ ] Merge Sweep and the fps goal into one **Tune** page? It's the biggest change, and Sweep is Max's work, so the layout needs his agreement.
- [ ] Is the nickname still needed now that submitting needs Discord? If the leaderboard shows the Discord name, drop the field.
