# beautiful-py handoff

Updated 2027-01-01 06:18 UTC.

## Published state
- Repository `D:/ProgramsGroup/beautiful-py`, origin `https://github.com/hellotian523/beautiful-py.git`. Branch `main` was clean and aligned with `origin/main` at `43e5368d100c8f06dceee5c1da27af5c88bcfc20` before this handoff update.
- Round 10 is published in `43e5368`. The catalog has 72 Web and 27 Python works, 99 total. Four original Python/Tkinter works are registered with explanations and previews.
- The Pages workflow run [#42](https://github.com/hellotian523/beautiful-py/actions/runs/53081279382) was triggered by `43e5368` and succeeded. `build-and-test` and `deploy` both passed. GitHub displays Node.js 20 deprecation warnings for the existing Actions versions, which are currently forced onto Node.js 24.
- Live site [Visual Art Gallery](https://hellotian523.github.io/beautiful-py/) returned HTTP 200 and displayed 99 of 99 works. Python filtering displayed 27 works. The four Round 10 detail views opened and all four 960×600 preview images loaded. At a 360×800 viewport, the document width was 345px with no page-level horizontal overflow.

## Deployment diagnosis
- Pages run #40, triggered by `e9aef57`, failed in `build-and-test` at `Run Repository Tests`. The fetched catalog had 72 Web, 23 Python, and 95 total entries while tests still pinned 70, 23, and 93. The same workflow commands reproduced 20 count assertion failures. Catalog checking and the build passed.
- Commit `2922b6b` removed the stale count pins and fixed count-sensitive copy. Python 3.11 validation passed with 132 tests, then Round 10 passed with 139 tests plus `run.py --check` and `run.py --build`.
- `gh` is unauthenticated in this environment. The public run page shows the failed step and current successful job graph, while GitHub hides complete logs behind sign-in. No credentials were read. Local test evidence is in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/phase1-tests.txt` and `round10-tests.txt`.

## Performance round
- Baseline at `a0803cf` was 8,736,216 bytes across 99 preview images (8.332 MiB). The four PNG previews totaled 2,071,745 bytes.
- Converted only the opaque, photo-like `celestial_phoenix.png` and `firework_text.png` previews to JPEG using the existing FFmpeg quality setting. Sizes changed from 630,993 to 136,080 bytes and from 1,200,572 to 309,237 bytes. The catalog now totals 7,349,968 bytes (7.009 MiB), a reduction of 1,386,248 bytes (15.87%). The other two PNG previews remain unchanged because their fine line art did not benefit enough from JPEG.
- Gallery cards already use native `loading="lazy"` and `decoding="async"`, so no loading code needed to change.
- Local verification used Python 3.11.15. `run.py --check`, all 139 unittest cases, `run.py --build`, and `git diff --check` passed. Logs are in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/performance-check-311-a0803cf.txt`, `performance-tests-311-a0803cf.txt`, and `performance-build-311-a0803cf.txt`.
- In the local browser, the 99-item gallery and both changed detail previews loaded. The JPEGs rendered at 1280×720 and 1490×989. The previous 360×800 mobile check remains applicable because this round only changed preview assets and references.
- Release status: local checks are green. The asset changes and this handoff update still need a commit, push, successful Pages run, and live-site verification before the next optimization round.
