# beautiful-py handoff

Updated 2027-01-01 06:38 UTC.

## Published state
- Repository `D:/ProgramsGroup/beautiful-py`, origin `https://github.com/hellotian523/beautiful-py.git`. Performance commit `2849919` is pushed to `main`, and `origin/main` matched it after push. This record contains the deployment checks for that commit.
- Round 10 is published. The catalog has 72 Web and 27 Python works, 99 total. Four original Python/Tkinter works are registered with explanations and previews.
- Pages run [#42](https://github.com/hellotian523/beautiful-py/actions/runs/53081279382) for Round 10, [#43](https://github.com/hellotian523/beautiful-py/actions/runs/53087168078) for its handoff, and latest performance run [#44](https://github.com/hellotian523/beautiful-py/actions/runs/53100007863) all succeeded. Run #44 was triggered by `2849919`. Its `build-and-test` and `deploy` jobs passed in 14s and 9s. Node.js 20 deprecation warnings remain for the existing Actions versions, which GitHub currently forces onto Node.js 24.
- Live site [Visual Art Gallery](https://hellotian523.github.io/beautiful-py/) displays 99 of 99 works. Python filtering displays 27. The four Round 10 detail views and both changed preview details loaded. At 360×800, the live document stayed 360px wide with no page-level horizontal overflow.

## Deployment diagnosis
- Pages run #40, triggered by `e9aef57`, failed in `build-and-test` at `Run Repository Tests`. The fetched catalog had 72 Web, 23 Python, and 95 total entries while tests still pinned 70, 23, and 93. The same workflow commands reproduced 20 count assertion failures. Catalog checking and the build passed.
- Commit `2922b6b` removed the stale count pins and fixed count-sensitive copy. Python 3.11 validation passed with 132 tests. Round 10 then passed with 139 tests plus `run.py --check` and `run.py --build`.
- `gh` is unauthenticated in this environment. The public run page shows the failed step and successful job graph, while GitHub hides complete logs behind sign-in. No credentials were read. Local test evidence is in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/phase1-tests.txt` and `round10-tests.txt`.

## Performance round
- Baseline at `a0803cf` was 8,736,216 bytes across 99 preview images (8.332 MiB). The four PNG previews totaled 2,071,745 bytes.
- Converted only the opaque, photo-like `celestial_phoenix.png` and `firework_text.png` previews to JPEG using the existing FFmpeg quality setting. Sizes changed from 630,993 to 136,080 bytes and from 1,200,572 to 309,237 bytes. The catalog now totals 7,349,968 bytes (7.009 MiB), a reduction of 1,386,248 bytes (15.87%). The other two PNG previews remain unchanged because their fine line art did not benefit enough from JPEG.
- The Pages artifact decreased from 11.6 MB in run #43 to 10.3 MB in run #44, approximately 11.2% smaller. Gallery cards already use native `loading="lazy"` and `decoding="async"`, so no loading code needed to change.
- Local verification used Python 3.11.15. `run.py --check`, all 139 unittest cases, `run.py --build`, and `git diff --check` passed. Logs are in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/performance-check-311-a0803cf.txt`, `performance-tests-311-a0803cf.txt`, and `performance-build-311-a0803cf.txt`.
- Local and live browser checks confirmed the 99-item gallery and both changed previews load. The JPEGs rendered at 1280×720 and 1490×989. The live Python filter showed 27 works and the 360×800 viewport had no horizontal overflow.
- Release status: commit `2849919` is published, run #44 and both jobs are green, and live checks passed. Next, continue with a measured interaction or CI quality improvement.
