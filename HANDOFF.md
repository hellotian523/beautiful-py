# beautiful-py handoff

Updated 2027-01-01 13:26 UTC.

## Current round — preview image fallback coverage
- Base version `1e697b4`; `main` matched `origin/main` before this round. Only `tests/test_gallery_core.py` is changed so far. The daily fallback implementation was published in `7f039ec`, and handoff commit `1e697b4` passed Pages run [#55](https://github.com/hellotian523/beautiful-py/actions/runs/53143260723).
- Failure injection verified placeholders in the daily feature, cards, and detail modal after their `spring_wave.jpg` or `lantern_sky.jpg` request was blocked. Removing the route and reloading restored the 960px image. Axe found 0 violations with the failed image and modal visible.
- Expanded the regression test to require fallback handlers and hidden-image placeholder styling on all three preview surfaces. Python 3.11.15 `run.py --check`, all 142 tests, `run.py --build`, and `git diff --check` passed. Logs are `D:/ProgramsGroup/wangjv/beautiful-proof-1231/image-fallbacks-check-311-1e697b4.txt`, `image-fallbacks-tests-311-1e697b4.txt`, and `image-fallbacks-build-311-1e697b4.txt`.
- Browser evidence is in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/card-image-fail-live.txt`, `modal-image-fail-live.txt`, `daily-image-fail-live-7f039ec.txt`, `daily-image-fail-live-a11y-7f039ec.json`, and `daily-image-recovery-live-7f039ec.txt`. Local daily failure/recovery evidence is in `daily-image-fail-local.txt` and `daily-image-recovery-local.txt`.
- Commit `5e9c2d2` is pushed to `main`; `origin/main` matches. Pages run [#56](https://github.com/hellotian523/beautiful-py/actions/runs/53144498671) passed `build-and-test` and `deploy`.
- The fallback regression test covers all three preview surfaces. Live failure injection on the daily view, first card, and detail modal showed the placeholder in each case; a reload after unblocking restored the image. Axe reported 0 violations with the failed modal preview. Evidence is linked above.
- Release status: complete. Next, begin the next four-piece original artwork round with distinct subjects and preview images, then continue performance and mobile checks.

## Previous round — dark-theme contrast regression coverage
- Base version `e7d8c03`; `main` matched `origin/main` before this round. The only code change is `tests/test_gallery_core.py`.
- Expanded the tertiary-text contrast regression test to cover the dark root palette plus both light-theme declarations, and both `--bg` and `--bg-glow` for every palette.
- Python 3.11.15 `run.py --check`, all 141 tests, `run.py --build`, and `git diff --check` passed. Logs are `D:/ProgramsGroup/wangjv/beautiful-proof-1231/theme-contrast-check-311-e7d8c03.txt`, `theme-contrast-tests-311-e7d8c03.txt`, and `theme-contrast-build-311-e7d8c03.txt`.
- Manual `--ink-3` contrast measurements are recorded in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/theme-contrast-endpoints.txt`. Ratios at `--bg` and `--bg-glow` are 5.5967:1 and 4.5701:1 in dark mode, and 5.4016:1 and 4.7363:1 in light mode.
- Commit `adb96ef` is pushed to `main`; `origin/main` matches. Pages run [#52](https://github.com/hellotian523/beautiful-py/actions/runs/53140198763) passed `build-and-test` and `deploy`.
- Live verification at 360×800 found 99 cards, both named regions, no page overflow, and 0 axe violations. Evidence is `D:/ProgramsGroup/wangjv/beautiful-proof-1231/theme-contrast-live-360x800-adb96ef.txt` and `theme-contrast-live-a11y-adb96ef.json`. A first browser load-state wait timed out, but a follow-up check reached `document.readyState=complete` and the gallery remained fully interactive. Below-fold previews remain intentionally lazy.
- Release status: complete. Next, exercise the gallery's image-failure fallback and verify keyboard and touch behavior at narrow widths.

## Previous round — named navigation landmarks
- Base version `c13e917`; `main` matched `origin/main` before this round. The only code changes are in `index.html` and `tests/test_gallery_core.py`.
- Axe on the deployed gallery initially found five unlabelled toolbar controls and one keyboard-help paragraph outside a landmark. Added named regions for the filter toolbar and result/shortcut row, plus a regression test for both.
- Python 3.11.15 `run.py --check`, all 141 tests, `run.py --build`, and `git diff --check` passed. Logs are `D:/ProgramsGroup/wangjv/beautiful-proof-1231/landmark-check-311-c13e917.txt`, `landmark-tests-311-c13e917.txt`, and `landmark-build-311-c13e917.txt`.
- Local axe found 0 violations in light and dark themes. Its color-contrast rule still reports one incomplete group because the body uses a radial gradient, so text over that gradient needs human evaluation. The affected theme tokens are covered by the prior contrast calculation and regression test. Evidence is `D:/ProgramsGroup/wangjv/beautiful-proof-1231/landmark-a11y-light-c13e917.json` and `landmark-a11y-dark-c13e917.json`.
- At 360×800 the local page stayed 360px wide, rendered all 99 cards, and exposed both named regions. Evidence is `D:/ProgramsGroup/wangjv/beautiful-proof-1231/landmark-browser-360x800-c13e917.txt`.
- Commit `b94e75b` is pushed to `main`; `origin/main` matches. Pages run [#50](https://github.com/hellotian523/beautiful-py/actions/runs/53132149063) passed `build-and-test` and `deploy` for that commit.
- Live gallery shows all 99 works, with 27 after Python filtering. At 360×800 both the document and body remain 360px wide. Named regions are present. Axe reports 0 violations in the default and dark themes. Color contrast remains one incomplete axe rule because it cannot resolve text backgrounds through the radial gradient. Manual token-pair measurements are recorded in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/landmark-light-color-matrix.txt`; `--ink-3` is at least 4.74:1 over the gradient endpoints and 5.16:1 on the light secondary surface.
- Browser evidence is in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/landmark-live-360x800-b94e75b.txt`, `landmark-live-python-filter-b94e75b.txt`, `landmark-a11y-live-default-b94e75b.json`, and `landmark-a11y-live-dark-b94e75b.json`. Local axe evidence is in `landmark-a11y-light-c13e917.json` and `landmark-a11y-dark-c13e917.json`.
- Release status: complete. Next, inspect the remaining accessibility and mobile interaction surface for a verified, small improvement.

## Previous round — light-theme text contrast
- Base version `0dfb98c`; `main` matched `origin/main` before this round. Only `index.html` and `tests/test_gallery_core.py` are changed for this round so far.
- Both light-theme `--ink-3` declarations now use `#56647a`. The regression test checks both the page base `#f1f3f7` and radial-glow color `#dbe5f8`. The prior in-progress color `#616d83` measured 4.1196:1 on the glow. The new color measures 5.4016:1 on the base and 4.7363:1 on the glow.
- Python 3.11.15 local checks passed: `run.py --check`, all 140 tests, `run.py --build`, and `git diff --check`. Logs are `D:/ProgramsGroup/wangjv/beautiful-proof-1231/a11y-contrast-check-311-0dfb98c.txt`, `a11y-contrast-tests-311-0dfb98c.txt`, and `a11y-contrast-build-311-0dfb98c.txt`.
- Local browser check at 360×800 selected the light theme. The statistics text and search placeholder both rendered as `rgb(86, 100, 122)`, while document and body widths stayed 360px. Evidence is `D:/ProgramsGroup/wangjv/beautiful-proof-1231/a11y-contrast-browser-360x800-0dfb98c.txt`.
- Commit `591ad06` is pushed to `main`, with `origin/main` matching. Pages run [#48](https://github.com/hellotian523/beautiful-py/actions/runs/53111225521) passed both `build-and-test` (13s) and `deploy` (9s).
- Live site [Visual Art Gallery](https://hellotian523.github.io/beautiful-py/) rendered 99 works. The Python filter showed 27, and at 360×800 the body and document stayed 360px wide. The statistics text and search placeholder used the new light-theme color. No non-empty image source failed to load. Browser evidence is in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/a11y-contrast-live-360x800-591ad06.txt`, `a11y-contrast-live-image-audit-591ad06.txt`, and `a11y-contrast-live-python-filter-591ad06.txt`.
- Release status: complete. Next, run a WCAG-focused browser audit on the live gallery and fix any verified high-impact issue.

## Published state
- Repository `D:/ProgramsGroup/beautiful-py`, origin `https://github.com/hellotian523/beautiful-py.git`. Performance commit `2849919` and Pages action update `e7c144d` are pushed to `main`. `origin/main` matched after each push.
- Round 10 is published. The catalog has 72 Web and 27 Python works, 99 total. Four original Python/Tkinter works are registered with explanations and previews.
- Pages runs [#42](https://github.com/hellotian523/beautiful-py/actions/runs/53081279382), [#43](https://github.com/hellotian523/beautiful-py/actions/runs/53087168078), [#44](https://github.com/hellotian523/beautiful-py/actions/runs/53100007863), [#45](https://github.com/hellotian523/beautiful-py/actions/runs/53102217826), and [#46](https://github.com/hellotian523/beautiful-py/actions/runs/53103202263) all succeeded. Performance run #44 was triggered by `2849919`; CI update run #46 was triggered by `e7c144d`. Both jobs in #46 passed in 10s each, with no deprecation annotations.
- Live site [Visual Art Gallery](https://hellotian523.github.io/beautiful-py/) displays 99 of 99 works. Python filtering displays 27. The four Round 10 detail views and both changed preview details loaded. At 360×800, the live document stayed 360px wide with no page-level horizontal overflow. Modal ArrowRight navigation, Escape close, and focus restoration worked in the live browser.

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
- Release status: preview commit `2849919` and CI action update `e7c144d` are published. Run #46 is green and live checks after Pages deployment run #49 passed. Next, continue with a measured interaction or accessibility improvement.

## CI workflow maintenance
- Updated only `.github/workflows/deploy.yml` to `actions/checkout@v7`, `actions/setup-python@v7`, `actions/configure-pages@v6`, `actions/upload-pages-artifact@v5`, and `actions/deploy-pages@v5`. Python stays at 3.11. Workflow permissions and job structure are unchanged.
- Local `run.py --check`, all 139 unittest cases, `run.py --build`, and `git diff --check` passed. Logs are in `D:/ProgramsGroup/wangjv/beautiful-proof-1231/ci-node24-check-311-b373120.txt`, `ci-node24-tests-311-b373120.txt`, and `ci-node24-build-311-b373120.txt`.
- Run #46 passed `build-and-test` and `deploy` in 10s each and the run summary had no annotations. Pages artifact remained 10.3 MB.
- `.github/workflows/trend_tracker.yml` was left unchanged. It is a separate scheduled workflow that creates or updates a public issue, so it was not dispatched during this Pages-focused change.
