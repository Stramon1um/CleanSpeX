# Changelog

## Desktop app 0.2.0 (2026-12-09)

### Fixed
- **Slow bench map**: every pot clicked recomputed, on the hidden Charts page, the chart and the tests of every day (one Tukey test per day and parameter), and refilled the hidden Export preview. On a trial of 384 pots and 25 days a click took 3.6 s; now 0.3 s (0.06 s on the example data). Hidden pages are updated when they are shown; several quick clicks draw the map once; the map itself is drawn a third faster.
- **Slow Charts page**: the p-values of Tukey's HSD are computed with the algorithm of R's `ptukey`, about 40 times faster than with scipy, and the area under the curve and growth rates per plant ten times faster. On the same trial the time course with the stars over the days opens in 0.5 s instead of 2.7 s, growth and AUC in 0.6 s instead of 1.1 s. The p-values are now those of R's `TukeyHSD` (they differ from scipy's by less than 1e-7 between 10 and 25 000 residual degrees of freedom, by up to 2e-4 with 2 or 3).
- Selecting or excluding a possible outlier no longer draws the map twice.
- The tooltip of a pot shows its new state (excluded or included) as soon as the mouse moves after the click.
- The mixed model is no longer fitted again in the background after every click when nobody looks at it; a rare race at the end of a fit could leave the report waiting for it.
- Results of earlier selections of pots are dropped instead of piling up in memory.
- **Report without charts**: the tables started at the top of the first page, over the title and the notes, and a long table ran past the bottom margin. They now start under the notes; notes that fill the first page move the tables to the second.
- **Export for R and Python**: treatments coded as numbers (01, 02, 03) became 1, 2, 3 in the scripts and no longer matched the order of the groups, so in R every treatment became a missing value; a genotype called NA was read as a missing value. Both scripts now read treatment, genotype and plant as text, and the CSV leaves missing values empty.
- **Projects**: the Load page named the project only after it was saved again; a saved project could be read only by its owner (permissions 600) and now has those of any new file, or keeps those of the file it replaces. A project with damaged or hand-edited settings opens with what can be read instead of stopping half way.
- **Mixed model**: an error during the fit left *Fitting the mixed model...* in the status bar and the Report page waiting; both now say that the fit failed. The Report page shows that the fit is running. The Charts page shows the table of every pair of groups on every day (it was computed but not shown). The buttons under the tables are named after them (*Terms (CSV)...*, *Means (CSV)...*), so that four fit in the tab.
- The notes of the growth values go under the chart they refer to (the note on the area under the curve no longer appears under the growth rates).
- Names of pots, groups and reasons with `<` or `&` are shown as written in the tooltip of the bench map and on the Load page.
- Settings: the defaults of a new experiment also include alpha, error bars, text size, width and height of the charts (they had no control), and a file opened afterwards starts with them (they were read only when the app started).
- Unused code removed.

## Desktop app 0.1.0 (2026-11-29)

First version of the desktop application (`desktop/`, Python and Qt), tested on macOS.

### Same as the web app
- Reading the PlantEye file, daily mean per plant, grouping by treatment, genotype or both, bench map with pot exclusion, colours by value or deviation from the group, possible outliers, time-series and day charts, cleaned and final CSV. The Python functions give the same numbers as the R functions of the web app on the example data (checked by the tests).

### New
- **Statistics**: ANOVA + Tukey HSD or Kruskal-Wallis + Mann-Whitney (Holm) on any day, with Shapiro-Wilk, Levene and significance letters; two-way tests (type II, Scheirer-Ray-Hare) for treatment × genotype; the same test on every day, adjusted across days with Holm's method, with stars on the time course.
- **Mixed model** over the days: value ~ group × day + (1 | plant), likelihood-ratio tests of type II, estimated means and comparisons within each day; optional logarithm. Checked against lme4.
- **Growth**: area under the curve and absolute and relative growth rates per plant, compared between groups.
- **Correlation matrix and PCA biplot**.
- **Report** as PDF, Word or HTML: bench map and charts with captions written from the data (editable), tables of the tests, of the mixed model and of the excluded pots with their reasons.
- **Export for R and Python**: long CSV with example scripts (lme4/lmerTest/emmeans, statsmodels).
- **Project files** (`.cleanspex`): the data and every choice, to reopen or share.
- Reason for every excluded pot, undo and redo of the exclusions, order and colours of the groups, light and dark theme, user manual.

### Same numbers as the web app
- The outlier check uses the corrected comparison with the previous scan day (see the web app entry below): on the example data the Python and the R functions give the same daily means, group means, map values and outliers.

## Web app, not released yet

### Fixed
- **Unusual change from the previous day** (outlier check). Up to v1.3 each plant was compared with the wrong day: the rows of the first scan day were dropped when the previous day was looked up and the dates shifted, so the change was 0 on the intermediate days and the last day was compared with the first. Now every scan day is compared with the one before, as the README describes. On the example data the sick plant is flagged from the day it gets sick (one day earlier than before); grouped by treatment × genotype (8 plants per group) two healthy plants also come out just beyond the limit on one day.
- New test of the change from the previous day on three days.

## v1.3 (2026-11-11)

### New
- **Group by genotype.** When the file has at least two genotypes, step 4 offers *Group by* treatment, genotype or treatment × genotype. The bench map, both charts and the outlier check follow the choice. In v1.2 the charts always grouped by treatment only, so in a genotype × treatment experiment the genotypes were averaged together and the SE included the differences between them.
- **Bench map colored by parameter.** After processing, pots can be colored by the value of a parameter on a chosen day, or by the *deviation from the group*: the value minus the mean of its group on that day, computed on the selected pots. The deviation removes the treatment effect and leaves the effect of position, so border effects and gradients across the bench become visible. The pot border keeps the group color, and the tooltip shows value and deviation.
- **Possible outliers.** For the parameter chosen in the map, pots far from the median of their group on the same day, or with an unusual change from the previous scan day, are flagged with `!` on the map and listed under it (robust z-score beyond ±3.5; method in the README). They are only flagged: excluding a pot stays the user's choice, and excluding one updates the check at once.

### Data
- `g_alias` is kept in the cleaned and final files. In v1.2 it was dropped.
- New example data: 48 pots, 3 treatments × 2 genotypes placed at random on the bench, with a border effect and one plant that gets sick, so grouping, map and outlier check can be tried. The old example had one treatment per bench row and a single genotype. The data are generated by `tests/data/make_example_planteye.R`.

### Interface
- A chart already generated shows a warning when the grouping changes, as it already did when the selected pots change.
- Steps 5 and 5b say which grouping is used when it is not the treatment.
- Pot names and treatment names are escaped in the map tooltips, and pot identifiers are made safe for the page scripts.

## v1.2 (2026-11-05)

### Data integrity
- **Final export always matches the selection.** In v1.1, pots excluded after generating the final file were still in the downloaded CSV. Changing the pots or the wide/long format now discards the generated file, which has to be generated again.
- **Metadata are kept exactly as written.** In v1.1, treatments `T`/`F` became `TRUE`/`FALSE`, `01` became `1`, genotype `001` became `1` and a treatment named `NA` became empty.
- Pots with an empty treatment are shown as `(none)`. In v1.1 they had an invalid colour in the map and no line in the chart.
- Values that are not valid numbers (e.g. the decimal comma in `1,5`) are counted in a warning. In v1.1 they silently became missing.
- One unreadable date no longer rejects the whole file: those rows are excluded and counted in a warning.
- A warning appears when dates could be read as either `DD/MM/YYYY` or `MM/DD/YYYY`.
- Files that are not UTF-8 are read as Latin-1. In v1.1 they stopped with a technical error.

### Bench map and charts
- Pots with the same `x:y` but a different `a` no longer overlap: each value of `a` has its own block in the map.
- The time-series chart with a single day shows a point and an SE bar. In v1.1 it was empty.
- The unit on the Y axis is shown only for recognised units. In v1.1 `NDVI average` was labelled `[average]`.
- Step 6 shows the number of parameters. In v1.1 it showed the number of columns, including identifiers.

### Privacy
- Google Analytics loads only after consent. In v1.1 `gtag.js` was requested from Google before the visitor answered the cookie banner.
- Montserrat is no longer loaded from Google Fonts: the page title and navigation bar use the system font.

### New
- **Example data:** a link in step 1 loads a synthetic data set, so the app can be tried without a file.
- **Download as PDF and SVG** as well as PNG, for both charts, always matching the chart on screen.
- **Three color palettes** for the bench map and the charts: NPG (default), colorblind-friendly Okabe-Ito and grayscale, the same as CleanRhizo. The map changes at once; a chart already generated keeps its colors until it is generated again.

### Interface
- A chart already generated shows a warning when the selected pots change, until it is generated again or the same pots are selected. The files stay available for comparison.
- Excluded pots have a dashed border, and pot labels switch to dark text on light colors, so the map stays readable with every palette.
- Deselecting every parameter now gives a clear message. In v1.1, step 3 and the charts silently fell back to the main parameters.
- Distribution parameters kept in step 2 can be drawn in the charts. They are off by default and shown with a dashed border.
- Charts are limited to 40 parameters at a time, with a clear message. Above about 42, the image exceeds the size PNG files can reach here and the app stopped with a technical error.
- The data preview shows the first selected parameters, including distribution ones. In v1.1 it showed only the first main parameters of the file.
- The bench map legend wraps onto more rows instead of being cut off on small benches; very long treatment names are shortened, with the full name in a tooltip.
- The file name stays in the upload field after changing language.
- The ±SE band is described as the standard error, not as a confidence band, and the jitter points as plants, not measurements.

### Repository
- New test script (`tests/run_tests.R`), run on GitHub Actions.
- Removed unused code.

## v1.1 (2026-10-18)

### Statistics
- **One row per plant and day, always.** Daily means are now computed per pot (`unit`) and date only. In v1.0 the grouping also included `sensor`: when the same pot was read by more than one sensor head, each plant appeared twice per day and the SE was computed with an inflated *n* (pseudoreplication). Readings from different sensors are now averaged as technical replicates, and a note is shown when this happens.
- New column `n_scans` with the number of scans averaged for each plant and day.
- Number of plants per treatment (*n*) shown in the time-series legend and under each box of the boxplot.
- French interface: the standard error is now labelled `ES` (erreur standard) instead of `ET`, which in French denotes the standard deviation.

### Reading the PlantEye file
- Empty metadata columns (e.g. no `genotype` assigned) no longer make all data disappear. In v1.0 such a column was read as logical `NA` and the aggregation silently returned zero rows.
- Dates are read from ISO (`YYYY-MM-DD`) as well as `DD/MM/YYYY` and `DD.MM.YYYY` timestamps.
- A UTF-8 byte order mark at the start of the file is handled.
- Clear error messages (in all 4 languages) for missing required columns (`unit`, `timestamp`, `treatment`), unreadable dates, `unit` values without a bench position, and selections without numeric data.

### Charts
- Parameters with negative values (e.g. PSRI) are drawn correctly. In v1.0 the Y axis was forced to start at 0, which inverted the axis and clipped the SE ribbon for negative means; the boxplot range was also computed incorrectly for negative values.
- Date ticks adapt to the length of the experiment (in v1.0 one tick every 7 days, so short experiments showed a single date).
- The Y-axis unit is taken from the parameter name only when the name has more than one word (in v1.0 a name such as `PSRI` was shown as `[PSRI]`).
- Colours are recycled when there are more than 10 treatments.

### Interface
- Changing language no longer resets the user's choices: selected parameters, pots excluded in the bench map, chart parameters, date range, SE ribbon, jitter and long-format toggles are all kept.
- The bench map follows dark mode.
- Pot labels in the map turn grey when the pot is excluded and white again when it is re-included.
- The counter of selected parameters (step 2) now updates when parameters are toggled.
- Error messages are shown in the step where they occur. In v1.0 only the status badge turned red, without explanation (e.g. when no pot was selected).
- Charts, boxplot and final export consistently require at least one selected pot.
- Dates in the preview tables are shown as dates (v1.0 showed the number of days since 1970); preview values are shown with 3 decimals.
- The "select at least one pot" error disappears as soon as a pot is selected again.
- Status badge shows "Final file ready" after the final export (it showed "Chart ready").
- Typo fixed in the French description ("le phénotypage").
- Version shown in the footer: v.1.1.

### Export
- The parameter count in the summary no longer includes an identifier column (it was off by one).
- CSV: fields are quoted only when they contain commas, quotes or line breaks (in v1.0 a treatment name with a comma shifted the columns).
- The final export contains the same columns as the cleaned file, restricted to the selected pots.

### Repository
- README rewritten: link to the app, DOI badge, workflow, input format, replicates, output files, how to cite.
- `CHANGELOG.md` added.
- `CITATION.cff` added: GitHub shows a "Cite this repository" button and Zenodo reads the citation metadata from it.
- `_quarto.yml`: only `CleanSpeX.qmd` is rendered, so README and CHANGELOG do not become pages of the site.

## v1.0 (2026-10-12)
- First public release. DOI: [10.5281/zenodo.23317334](https://doi.org/10.5281/zenodo.23317334)
