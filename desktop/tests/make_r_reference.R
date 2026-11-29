# Valori di riferimento della web app per i test di parità del Python.
# Si lancia dalla cartella desktop/:
#   Rscript tests/make_r_reference.R
# Carica le funzioni da ../CleanSpeX.qmd come tests/run_tests.R e scrive in
# tests/data/r_reference/ i risultati sui dati di esempio. Va rilanciato quando
# cambiano le funzioni della web app o i dati di esempio.

lines <- readLines("../CleanSpeX.qmd", encoding = "UTF-8", warn = FALSE)
start <- grep("^# ── Palette", lines)[1]
end   <- grep("^# ── UI ──", lines)[1] - 1
eval(parse(text = lines[start:end], encoding = "UTF-8"), envir = globalenv())

out_dir <- "tests/data/r_reference"
dir.create(out_dir, showWarnings = FALSE, recursive = TRUE)
save <- function(df, name) {
  for (c in names(df)) if (inherits(df[[c]], "Date")) df[[c]] <- format(df[[c]], "%Y-%m-%d")
  for (c in names(df)) if (is.numeric(df[[c]]))
    df[[c]] <- ifelse(is.na(df[[c]]), NA, sprintf("%.17g", df[[c]]))
  write.csv(df, file.path(out_dir, name), row.names = FALSE, na = "", fileEncoding = "UTF-8")
}

raw    <- parse_planteye("../tests/data/example_planteye.csv")
params <- classify_params(raw)$all
daily  <- daily_mean_per_plant(raw, params)
save(daily, "daily.csv")

units <- unique(daily$unit)
sick  <- "1:6:3"
selections <- list(all = units, nosick = setdiff(units, sick))
days <- sort(unique(daily$date))

for (by in GROUP_BY) {
  g <- apply_grouping(daily, by)
  for (s in names(selections)) {
    sel <- selections[[s]]
    a <- agg_trt_day(g, params, sel)
    save(a, sprintf("groupmeans_%s_%s.csv", by, s))
    out <- do.call(rbind, lapply(params, function(p) {
      o <- find_outliers(g, p, sel)
      if (nrow(o)) o$param <- p
      o
    }))
    if (is.null(out) || !nrow(out))
      out <- data.frame(unit = character(0), date = character(0), treatment = character(0),
                        value = numeric(0), z = numeric(0), type = character(0), param = character(0))
    save(out, sprintf("outliers_%s_%s.csv", by, s))
    # mappa: un parametro sempre positivo e uno con valori negativi
    mv <- do.call(rbind, lapply(c("Height mm", "PSRI"), function(p) do.call(rbind, lapply(days, function(d) {
      m <- map_values(g, p, d, sel)
      m$param <- p; m$date <- d
      m
    }))))
    save(mv, sprintf("mapvalues_%s_%s.csv", by, s))
  }
}
# scala dei colori degli scarti, per ogni parametro sull'ultimo giorno
caps <- do.call(rbind, lapply(params, function(p) {
  m <- map_values(daily, p, max(days), units)
  data.frame(param = p, cap = resid_cap(m$resid[m$unit %in% units]))
}))
save(caps, "resid_cap.csv")
cat("Reference written to", out_dir, "\n")
