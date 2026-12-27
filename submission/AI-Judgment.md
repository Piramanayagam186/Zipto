# AI judgment

## Where AI helped
Generative AI helped trace each answer back to its SQL, connect the saved experiment output to the dashboards, write regression tests and prepare this report. The decision to limit subsidies is a recommendation based on measured contribution and the eight-week experiment.

## How the numbers were checked
The export reruns all 12 queries read-only and compares result rows, SQL and summaries with the saved evidence. It checks nine raw file digests, reconciles the cleaning stages and compares city-hour contribution with the cost report. The experiment tests check assignment denominators, point estimates, intervals and adjusted p-values against Phase 2.

## An error found and corrected
The Markdown exporter inserted answer separators directly into a four-column table. Inspecting the Q2 ranking showed that its three internal pipes created extra cells. Six summaries were affected. The exporter now escapes those pipes in the table. Comparing the regenerated Markdown after removing only those escapes confirmed that the source text and numbers did not change.

## A PDF error during this build
The first AI-generated PDF looked right, but the text check found different Unicode characters for hyphens and parentheses. That could break a copied query. The generator now records the intended characters in the PDF font mapping. Extracting and rerunning all 12 queries reproduced the saved result rows.

## Why original fields matter
Repeating the duplicate check with canonical city names produced 2,155 apparent exact copies. Comparing the original fields yielded 1,133 exact copies and 2,569 disguised copies. Normalization hid 1,022 differences. Phase 1 preserves raw city and timestamp values for this count and uses normalized fields for equivalence. Both methods identify 3,702 extra rows in total. The available history shows the safeguard but does not establish who made the earlier mistake.

## What still needs judgment
Agreement between code and reports cannot establish unmeasured customer balance, the absence of rider congestion, or the effect of changing operating hours. Conditional baskets may reflect changes in who ordered. The repeat rate cannot establish a lasting habit. Finance should check which shift costs are avoidable before changing coverage.
