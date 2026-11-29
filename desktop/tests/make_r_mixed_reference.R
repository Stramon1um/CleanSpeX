# Riferimento lme4 per il modello misto dell'app desktop.
# Si lancia dalla cartella desktop/ (servono lme4 e, per i dati, le funzioni della web app):
#   Rscript tests/make_r_mixed_reference.R
# Scrive tests/data/r_reference/mixed_*.csv: test del rapporto di verosimiglianza di tipo II
# (modelli ML), varianze e medie stimate delle celle gruppo x giorno (modello REML).

suppressPackageStartupMessages(library(lme4))
lines <- readLines("../CleanSpeX.qmd", encoding = "UTF-8", warn = FALSE)
start <- grep("^# ── Palette", lines)[1]
end   <- grep("^# ── UI ──", lines)[1] - 1
eval(parse(text = lines[start:end], encoding = "UTF-8"), envir = globalenv())

raw   <- parse_planteye("../tests/data/example_planteye.csv")
daily <- daily_mean_per_plant(raw, classify_params(raw)$all)
out_dir <- "tests/data/r_reference"
num <- function(x) ifelse(is.na(x), NA, sprintf("%.17g", x))

ctrl <- lmerControl(calc.derivs = FALSE)
case <- function(name, d, factors, log_scale) {
  d$y <- if (log_scale) log(d$value) else d$value
  d$day <- factor(format(d$date))
  d$unit <- factor(d$unit)
  terms <- unlist(lapply(seq_along(factors), function(k)
    apply(combn(factors, k), 2, paste, collapse = ":")))
  contains <- function(big, small) all(strsplit(small, ":")[[1]] %in% strsplit(big, ":")[[1]])
  fit <- function(tt, reml) {
    rhs <- if (length(tt)) paste(tt, collapse = " + ") else "1"
    lmer(as.formula(paste("y ~", rhs, "+ (1 | unit)")), data = d, REML = reml, control = ctrl)
  }
  rows <- lapply(terms, function(t) {
    base <- terms[!vapply(terms, contains, TRUE, small = t)]
    m0 <- fit(base, FALSE); m1 <- fit(c(base, t), FALSE)
    data.frame(term = t, df = attr(logLik(m1), "df") - attr(logLik(m0), "df"),
               chi2 = 2 * (as.numeric(logLik(m1)) - as.numeric(logLik(m0))))
  })
  tab <- do.call(rbind, rows)
  tab$p <- pchisq(tab$chi2, tab$df, lower.tail = FALSE)
  full_ml <- fit(terms, FALSE)
  full <- fit(terms, TRUE)
  vc <- as.data.frame(VarCorr(full))
  info <- data.frame(loglik_ml = as.numeric(logLik(full_ml)),
                     plant_var = vc$vcov[vc$grp == "unit"], resid_var = sigma(full)^2)
  cells <- unique(d[, c(factors[factors != "day"], "day")])
  X <- model.matrix(delete.response(terms(full)), cells)
  cells$mean <- as.numeric(X %*% fixef(full))
  cells$se <- sqrt(diag(X %*% as.matrix(vcov(full)) %*% t(X)))
  tab$chi2 <- num(tab$chi2); tab$p <- num(tab$p)
  info[] <- lapply(info, num)
  cells$mean <- num(cells$mean); cells$se <- num(cells$se)
  write.csv(tab, file.path(out_dir, paste0("mixed_", name, "_terms.csv")), row.names = FALSE)
  write.csv(info, file.path(out_dir, paste0("mixed_", name, "_info.csv")), row.names = FALSE)
  write.csv(cells, file.path(out_dir, paste0("mixed_", name, "_means.csv")), row.names = FALSE)
}

d1 <- data.frame(unit = daily$unit, date = daily$date, g = daily$treatment, value = daily$`Height mm`)
d1$g <- factor(d1$g, levels = c("Control", "Drought", "Salt"))
case("treatment", d1, c("g", "day"), FALSE)

d2 <- data.frame(unit = daily$unit, date = daily$date, a = factor(daily$treatment, levels = c("Control", "Drought", "Salt")),
                 b = factor(daily$genotype, levels = c("G1", "G2")), value = daily$`Leaf area mm2`)
case("both_log", d2, c("a", "b", "day"), TRUE)

# PSRI ha valori negativi: niente logaritmo
d3 <- data.frame(unit = daily$unit, date = daily$date, g = factor(daily$genotype, levels = c("G1", "G2")),
                 value = daily$PSRI)
case("genotype_psri", d3, c("g", "day"), FALSE)
cat("Mixed-model reference written to", out_dir, "\n")
