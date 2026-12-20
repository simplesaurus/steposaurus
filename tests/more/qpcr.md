# Gene expression by qPCR (ΔΔCt)

Works out how much each gene's expression changes against the control sample,
using a reference gene on the same plate.

## You'll need

```inputs
results:
  label: the qPCR machine's results, a row per well with sample, target and Ct
  type: File
  format: csv
  columns: [well, sample, target, ct]
reference_gene:
  label: the reference (housekeeping) gene
  type: string
  default: GAPDH
control_sample:
  label: the sample everything is compared with
  type: string
  default: untreated
```

## Average the replicates

Averages each sample's replicate wells for each gene.

```step
summarise: ct = mean(ct)
for-each: [sample, target]
```

## Compare with the reference gene

Takes away the reference gene's Ct in the same sample.

```step
calculate: delta_ct = ct - first(ct[target == $reference_gene])
for-each: sample
```

## Compare with the control sample

Compares each gene with the control sample, as a fold change.

```step
calculate:
  - delta_delta_ct = delta_ct - first(delta_ct[sample == $control_sample])
  - fold_change = 2 ** -delta_delta_ct
for-each: target
```

## Results

```results
save:
  fold_change: fold-change.xlsx
chart:
  data: fold_change
  mark: bar
  x: sample
  y: fold_change
  colour: target
```
