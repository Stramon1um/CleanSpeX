# CleanSpeX User Manual

CleanSpeX cleans, explores and analyses the data of the PlantEye F600 multispectral 3D scanner
(Phenospex) on your computer: from the exported `.csv` file to the daily values of every plant,
a map of the bench to exclude pots and spot outliers, charts, statistics over time and a report.
Nothing is sent anywhere.

The desktop app follows the steps of the [CleanSpeX web app](https://www.mauromaver.eu/CleanSpeX/)
and adds the statistics and the report of Root2Data, plus statistics made for time series: tests
on every day, a mixed model over the days, growth rates and the area under the curve per plant.

## 1. Getting started

### Installing

Open `CleanSpeX.dmg` and drag **CleanSpeX** to **Applications**. The app is not signed with an
Apple developer certificate: on another Mac the first launch needs right-click > *Open*.

To check an installation: `/Applications/CleanSpeX.app/Contents/MacOS/CleanSpeX --self-test`
runs the whole pipeline on the example data and prints `OK`.

### The window

The sidebar lists the steps, from 1 *Load* to 6 *Export*, and *Settings*. Under the steps it shows
the open file or project, how many pots it has and how many are excluded; a dot after the name
means there are unsaved changes. Every step uses what the previous ones left: the parameters kept
in step 2, the pots selected and the grouping of step 3.

### Quick start

1. **Load**: *Try the example data* (or *Open PlantEye file...*).
2. **Parameters**: keep the main parameters, add distribution bins if you need them.
3. **Bench map**: click the pots to exclude (a dead plant, a border pot); look at the possible
   outliers; choose the grouping.
4. **Charts & statistics**: time course, a day, growth; the tests and the mixed model.
5. **Report**: tick charts and tables, *Save report...* as PDF, Word or HTML.
6. **Export**: the final dataset, and the files for R and Python.

*File > Save Project* (Cmd+S) keeps all of it in one file, to reopen later.

## 2. The input file

A comma-separated `.csv` exported from the PlantEye/Phenospex software, one row per scan:

| Column | Required | Content |
|---|---|---|
| `unit` | yes | pot identifier `a:x:y`; `x` and `y` are the column and the row on the bench. Different values of `a` are drawn as separate benches |
| `timestamp` | yes | date and time of the scan: `YYYY-MM-DD hh:mm:ss`; `DD/MM/YYYY`, `DD.MM.YYYY` and `DD-MM-YYYY` are also accepted. `MM/DD/YYYY` is used only when the dates cannot be `DD/MM/YYYY`; a warning appears when both readings are possible. Rows without a readable date are left out and counted |
| `treatment` | yes | treatment name, kept exactly as written (`T`, `01`, `NA`). Empty values are shown as `(none)` |
| `genotype` | no | with two or more genotypes the data can be grouped by genotype or by treatment × genotype |
| `sensor`, `g_alias` | no | metadata; `g_alias` is kept in the exported files |
| any other column | | a parameter; names containing `[...]` are distribution bins. Decimals must use a dot: values that are not numbers (e.g. `1,5`) become missing and are counted in a warning |

The unit of a parameter is read from the last word of its name when it is a known unit (`Height
mm` gives `mm`). UTF-8 files with or without a byte order mark are read; lines that are not UTF-8
are read as Latin-1, with a warning.

## 3. Load

![Load](screenshots/load.png)

Drop a `.csv` file (or a `.cleanspex` project) on the dashed area, or use the buttons. *Try the
example data* loads a synthetic data set: 48 pots (3 treatments × 2 genotypes × 8 plants, placed
at random on an 8 × 6 bench), 6 days, two scans per pot and day. Plants on the border of the bench
are 15 % larger and one plant (`1:6:3`) gets sick from the fourth day.

The summary gives scans, plants, treatments, genotypes, scan days and parameters, and the
warnings: unreadable or ambiguous dates, Latin-1 lines, pots read by more than one sensor head on
the same day. *Recent projects* reopens a project with a double click.

## 4. Parameters

![Parameters](screenshots/parameters.png)

Tick the parameters to keep. The main parameters are ticked at first; distribution bins (colour
classes such as `Hue [0-20]`) can be added. *Main only*, *All* and *None* change them all.

The experimental unit is the **pot** (one plant per pot). All scans of the same pot on the same
day, repeated scans and the readings of different sensor heads, are **technical replicates**: they
are averaged first, so every plant gives exactly one row per day. `n_scans` counts the scans
behind each row. The table shows these daily means; *Save cleaned CSV...* writes them
(`<name>_clean.csv`).

## 5. Bench map

![Bench map](screenshots/bench_map.png)

Every pot at its place on the bench. **Click a pot** to exclude it from charts, statistics, report
and export; click again to include it. *Edit > Undo* (Cmd+Z) and *Redo* (Shift+Cmd+Z) work on the
exclusions. Excluded pots are gray with a dashed border.

**Groups**

- **Group by**: *Treatment*, *Genotype* or *Treatment × genotype* (with at least two genotypes).
  The choice holds for the map, the charts, the tests, the outlier check and the export for R and
  Python. With treatment × genotype the tests become two-factor tests (see 6).
- **Order**: drag the groups to change their order in charts, tables and report. The default
  puts control-like names first (`Control`, `CTRL`, `WT`, `0`, ...), then the others in natural
  order (`T2` before `T10`).
- **Colours...**: a colour for a group by hand; **Palette**: *NPG*, *Okabe-Ito* (readable with
  colour-vision deficiency) or *Grayscale*. Colours follow the order of the palette.

**Colour pots by**

- *Group*; *Value of a parameter* on a chosen day (viridis scale);
- *Deviation from the group*: the value minus the mean of its group on that day, computed on the
  selected pots. It removes the effect of the group and leaves that of the position: border
  effects and gradients across the bench become visible. The scale is red below the mean and blue
  above; three robust standard deviations use the whole scale, so one outlier saturates instead of
  flattening the colours of the others. The border of the pot keeps the colour of its group.
- **Labels**: the pot name, the value, or none. The tooltip of a pot gives group, value,
  deviation and the outlier flags.

![Deviation](screenshots/bench_deviation.png)

**Possible outliers**

For the parameter chosen in *Colour pots by*, CleanSpeX looks among the selected pots, separately
for each group and scan day, for:

- an **unusual value**: the plant is far from the median of its group on that day;
- an **unusual change from the previous scan day**: its change differs from the changes of the
  other plants of the group (a plant that suddenly shrinks).

The distance is a robust z-score (Iglewicz and Hoaglin): the deviation from the group median
divided by 1.4826 × MAD of the deviations of all pots on that day. A pot is flagged when |z| > 3.5.
The scale is pooled across groups because the MAD of 4-8 plants alone is too unstable. For
parameters that are always positive the check works on the logarithm (relative deviations), so
small and large plants are compared fairly. Groups with fewer than 3 selected plants and days with
fewer than 8 values are not checked. Flagged pots carry a `!` on the map and are listed; selecting
one shows its day and frames it on the map. *Exclude this pot* excludes it and writes the reason.

The check is a quality-control aid, not a statistical test: look at the plants before excluding
them. Excluding a pot changes the check of the others.

**Excluded pots**: the list of the excluded pots with an optional **reason** (type in the third
column). The reasons go into the project and into the report.

![Treatment × genotype](screenshots/bench_genotype.png)

*Save PNG/PDF/SVG...* saves the map as a figure, always on a white background.

## 6. Charts & statistics

![Charts](screenshots/chart_time.png)

The selected pots of the bench map, grouped and ordered as there. Tick the **parameters** (one
panel each, at most 40) and choose the **type**:

- **Time course**: the mean of each group on every scan day with its SE, SD or 95 % CI (as a band,
  or as bars), n in the legend; optionally a thin line for every plant, and **stars** over the
  days on which the groups differ (the test of every day, p adjusted across the days of the range
  *From-To* with Holm's method: `*` < 0.05, `**` < 0.01, `***` < 0.001).
- **Chosen day**: boxplot, bars or points of the daily means of the plants on one **Day**, with
  the significance letters of the post hoc test.
- **Growth and area under the curve**: one value per plant over the days *From-To* (see below),
  compared between groups.
- **Correlation matrix** and **PCA biplot** of the ticked parameters, on the plants of the chosen
  day or on a growth value (*Plants by*).

![Chosen day](screenshots/chart_day.png)

### Statistics

- **Test**: *ANOVA + Tukey HSD* or *Kruskal-Wallis + Mann-Whitney (Holm)*; **Alpha**: 0.05, 0.01,
  0.10. Shapiro-Wilk (normality of the residuals) and Levene (equal variances) are given with
  every test: when either p is small, prefer Kruskal-Wallis. Letters follow the compact letter
  display of Piepho (2004): groups sharing a letter do not differ.
- **Treatment × genotype**: besides the comparison of every combination, the two-way test of the
  two factors and of their interaction: ANOVA with type II sums of squares (unbalanced designs and
  missing combinations are handled) or, with Kruskal-Wallis, the Scheirer-Ray-Hare test. In the
  charts the bars are grouped by genotype on the x axis and coloured by treatment (*Colour by*
  swaps them); in the time course the line style tells the genotypes apart.
- **Tests on every day**: the same test on each day of the range, with p adjusted across the
  days (Holm). The same plants are measured every day, so the days are not independent: they say
  *when* groups differ; the mixed model tests the time course as a whole.

The **Statistics** tab holds the tests of the chart shown (and, below, every pair with its
adjusted p); the button under each table (*Tests (CSV)...*, *Pairs (CSV)...*) saves it.

### Mixed model

![Mixed model](screenshots/stats_mixed.png)

`value ~ group × day + (1 | plant)`, on the days *From-To*: the groups and the day (as a factor:
no assumption on the shape of the growth curve) are fixed effects with their interaction; the
plant has a random intercept because it is measured every day. With treatment × genotype the fixed
part is `treatment × genotype × day`.

- Every term is tested with a **likelihood-ratio test of type II**: the model with the term
  against the same model without it, both holding every term that does not contain it, fitted by
  maximum likelihood. A significant *group × day* interaction means the groups grow differently.
- The **estimated means** of every group on every day and the **comparisons within each day**
  (Wald z tests, Holm-adjusted within the day, with letters) come from the model fitted by REML.
- Four tables: the tests of the terms; the variance between plants, the residual variance, the
  ICC (share of the variance due to the plants), the Shapiro-Wilk test of the residuals and the
  notes of the fit; the estimated means with their letters; every pair of groups on every day,
  with the difference (the ratio on the logarithm), its standard error and the adjusted p.
- *Mixed model on the logarithm*: for parameters that are always positive and grow exponentially
  (leaf area, biomass), the model works on relative differences; means become geometric means and
  differences become ratios.

The model is fitted in the background when the tab is opened (*Fit the mixed model* fits it
again). It is fitted as lme4 does: with one random intercept per plant the likelihood
depends on the variances only through their ratio, so its maximum is found by a search on that
single number, with the same result on every computer. On the example data the likelihood-ratio
tests, the variances and the estimated means agree with lme4 in R. R's lmerTest reports F tests
with Satterthwaite's degrees of freedom instead: p values can differ slightly.

### Growth and area under the curve

![Growth](screenshots/chart_growth.png)

Over the days *From-To*, for every plant:

- **Area under the curve** (AUC): the trapezoid rule on the real dates (unit of the parameter ×
  day). A plant needs a value on the first and the last day of the range, otherwise its area would
  not cover the same period as the others; such plants are counted in a note.
- **Absolute growth rate**: the least-squares slope of the value against the day (unit per day).
- **Relative growth rate**: the slope of the natural logarithm (per day), only for values that
  are all positive.

These values are compared between groups with the chosen test, letters included.

### Correlation and PCA

![PCA](screenshots/chart_pca.png)

On the plants of the chosen day, or on a growth value, every group together.

- **Correlation matrix**: Pearson or Spearman r of every pair, stars for p adjusted for the
  number of pairs (Holm). A correlation can come from the differences between groups as well as
  from those within them.
- **PCA biplot**: principal components of the standardised parameters. Points are the plants in
  the colour of their group, arrows the parameters; *Axes* chooses the components, the 95 %
  ellipse of each group can be drawn. The *Multivariate* tab has the pairs and the loadings.

### Style and saved file

**Title**, **Error** (SE, SD, 95 % CI, none), **Text size**, **Letter size** (automatic: larger than
the text) and bold letters, **Labels** angle, n in the labels, y axis from zero, grid lines,
**panel letters** (A, B, C, ...) for figures in a paper. **Saved file**: width and height in cm and
the PNG resolution, independent of the window; *Save PNG/PDF/SVG...* under the chart. PDF and SVG
are vector files that can be edited in Illustrator or Inkscape.

## 7. Report

![Report](screenshots/report.png)

The last step: charts with their captions and the tables of the statistics in one file. The
parameters, days, tests and style are those of *Charts & statistics*; the bench map is the one on
screen in step 3.

- **Title** and **Notes** (aim, growth conditions, remarks) at the top of the first page.
- **Charts**: the bench map, then for every parameter the time course and the chosen day, the
  growth values, the correlation matrix and the PCA biplot.
- **Tables**: excluded pots with their reasons, tests on the chosen day, tests on every day, the
  mixed model (fitted first if needed), the tests of the growth values.
- **Captions** are written from the data: what the lines, bars and points are, n, the test, the
  letters, the stars, the mixed model. Select a figure to read its caption and type to change it;
  an edited caption is marked *(edited)* and no longer follows the data. *Automatic caption*
  brings back the written one. In the PDF a caption longer than half of its place is cut.
- **Layout**: 1 or 2 charts per page; **Format**: PDF (ready to print), Word (editable text) or
  HTML (one file with the charts inside).

The preview on the right shows the pages as in the PDF; *Previous* and *Next* move between them.

## 8. Export

![Export](screenshots/export.png)

- **Final dataset**: the daily means of the selected pots for the kept parameters, **wide** (a
  column per parameter) or **long** (`parameter`, `value`): `<name>_final.csv`, the same file as
  the web app.
- **Export for R and Python...** writes a long CSV (plant, bench position, treatment, genotype,
  date, day, parameter, value) and two scripts written for these data: the mixed model in R
  (lme4, lmerTest, emmeans with the comparisons within each day) and in Python (statsmodels, with
  the likelihood-ratio tests), with the grouping and the order of the groups. Both read
  treatments, genotypes and plants as text, as written (a treatment *01* stays *01*, a genotype
  called *NA* is not a missing value); an empty value is missing. A script you edited is never
  replaced: a new one gets a number.

CSV files use `,` as separator (or `;`, in Settings) and `.` as decimal mark.

## 9. Projects

*File > Save Project* writes a `.cleanspex` file: the PlantEye file exactly as it was read, and
every choice made on it: parameters, excluded pots with their reasons, grouping, order and colours
of the groups, the options of the map, of the charts and of the report, the captions typed by
hand. *File > Open Project...* (or a double click on the file) brings it all back; the daily
means, tests and charts are computed again from the same file, so they come out the same. A
project can be sent to a colleague: it holds the data.

## 10. Settings

Theme (light, dark, same as the system), accent colour, text size, CSV separator, and the defaults
of a new experiment: palette, test, alpha, error bars, text size, width and height of the saved
charts, PNG resolution. A file opened afterwards starts with them; a project keeps the choices
saved in it. The texts of the app are ready for other languages; only English is available for
now.

## 11. Files written by CleanSpeX

| File | Content |
|---|---|
| `<name>_clean.csv` | daily mean per plant for the kept parameters, with `n_scans` |
| `<name>_final.csv` | final dataset of the selected pots, wide or long |
| `<name>_<chart>.png/.pdf/.svg` | charts and bench map |
| `<name>_report.pdf/.docx/.html` | report |
| `<name>_long.csv`, `_analysis.R`, `_analysis.py` | export for R and Python |
| `<name>.cleanspex` | project |

## 12. Keyboard shortcuts

| Shortcut | Action |
|---|---|
| Cmd+O | Open PlantEye file |
| Shift+Cmd+O | Open project |
| Cmd+S / Shift+Cmd+S | Save project / Save project as |
| Cmd+W | Close |
| Cmd+Z / Shift+Cmd+Z | Undo / Redo the exclusion of a pot |
| Cmd+1 ... Cmd+6 | Go to a step |
| Cmd+, | Settings |
| Cmd+? | This manual |

## 13. Notes on the methods

- **Biological and technical replicates.** Means, SE, n, tests and models are computed across
  plants: the plant is the experimental unit. The scans of a plant on one day are technical
  replicates and are averaged first.
- **Many days, many tests.** A test on every day multiplies the chances of a false difference:
  the p values are adjusted with Holm's method across the days. The mixed model answers the
  question for the whole time course.
- **Outliers** are only flagged: excluding a pot is always your choice, and its reason is kept.
- **Same numbers as the web app.** The functions of the web app were translated from R and are
  checked against it on the example data. The *unusual change from the previous day* was
  corrected in both after web app v1.3, which compared each plant with the wrong day (in practice
  the last day with the first).

## 14. Troubleshooting

- *The file cannot be used*: the message names the missing column, or says that no date or no
  pot position could be read.
- *Values that are not numbers*: a decimal comma in the PlantEye export; change it to a dot.
- *The variance between plants is estimated at (almost) zero*: read the results with care, use
  fewer days, or the logarithm for parameters that grow exponentially.
- *The mixed model could not be fitted*: the Report page says so; untick the table of the mixed
  model to save the report without it.
- Unexpected errors are shown in a window and written to the log
  (`~/Library/Application Support/CleanSpeX/CleanSpeX/CleanSpeX.log` on macOS).
- Bug reports and suggestions: [GitHub issues](https://github.com/Stramon1um/CleanSpeX/issues).
