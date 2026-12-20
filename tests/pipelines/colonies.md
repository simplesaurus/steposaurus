# Count colonies on agar plates

> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.
>
> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:
>
> ```
> powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus ne31kfksbs"
> ```
>
> **Mac**: open the *Terminal* app (Applications → Utilities) and paste the line below.
>
> **Linux**: open a terminal and paste the line below.
>
> ```
> (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- ne31kfksbs
> ```
>
> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.

## You'll need

```inputs
photos:
  label: a folder of photos of the plates, taken from above
  type: Directory
  names: plate{plate}.jpg
sample_sheet:
  label: a row for each plate, with its plate number, strain and dilution
  type: File
  format: [xlsx, csv]
  columns: [plate, strain, dilution]
volume_plated:
  label: volume spread on each plate
  type: float
  unit: mL
  default: 0.1
```

## Count the colonies

Finds the plate in each photo, then counts the colonies on it, ignoring specks
smaller than 0.3 mm and splitting colonies that touch.

```step
action: count-colonies
smallest: 0.3 mm
split_touching: true
```

## Leave out plates that can't be counted

Plates with more than 300 colonies are too crowded to count, so they're left out and listed in the results.

```step
skip: colonies > 300
reason: too many colonies to count reliably
```

## Work out CFU per mL

Works out the colony-forming units per mL from each plate's count and dilution, then averages them for each strain.

```step
calculate: cfu_per_ml = colonies * dilution / $volume_plated
```

```step
summarise: cfu_per_ml = mean(cfu_per_ml)
for-each: strain
```

## Results

```results
show:
  colonies: circled on each photo
chart:
  data: cfu_per_ml
  mark: bar
  x: strain
  y: cfu_per_ml
save:
  colonies: colonies.xlsx
```
