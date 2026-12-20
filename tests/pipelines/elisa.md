# ELISA: protein concentration from a plate reader

> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.
>
> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:
>
> ```
> powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus qfgar34do3"
> ```
>
> **Mac**: open the *Terminal* app (Applications → Utilities) and paste the line below.
>
> **Linux**: open a terminal and paste the line below.
>
> ```
> (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- qfgar34do3
> ```
>
> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.

Works out the protein concentration of each sample on an ELISA plate,
from the standards on the same plate.

## You'll need

```inputs
reading:
  label: the plate reader's export, read at 450 nm
  type: File
  format: xlsx
plate_map:
  label: which wells are standards, blanks and samples, with the standards' concentrations
  form: plate-map
  wells: 96
  labels: [standard, blank, sample]
  columns: [concentration, sample]
units:
  label: units for the results
  type: enum
  symbols: [pg/mL, ng/mL]
  default: pg/mL
```

## Take away the background

Subtracts the average of the blank wells from every well.

```step
action: subtract-blanks
```

## Make the standard curve

Fits a curve through the standards, and shows it to check before going on.

```step
action: fit-standard-curve
where: label == "standard"
model: four-parameter-logistic
as: curve
```

```step
ask: Does the curve look right?
show: curve
```

## Work out the concentrations

Reads each sample's concentration off the curve, averages its replicate wells,
and flags any outside the standards' range.

```step
action: read-off-curve
where: label == "sample"
curve: $curve
```

```step
summarise: concentration = mean(concentration)
for-each: sample
```

```step
flag: concentration < $curve.lowest or concentration > $curve.highest
reason: outside the standards' range, so the number can't be trusted
```

## Results

```results
save:
  concentration: concentrations.xlsx
  curve: standard-curve.png
```
