# Bacterial growth curves (sliding window)

Works out each strain's doubling time from a plate reader's growth run (OD600
read every 15 minutes).

## You'll need

```inputs
readings:
  label: the plate reader's export, a row per time and a column per well
  type: File
  format: xlsx
  value: od
plate_map:
  label: which strain is in each well
  form: plate-map
  wells: 96
  columns: [strain]
```

## Fit each well

Finds each well's fastest growth.

```step
action: growth-rate
for-each: well
as: growth
```

```step
in: $growth
summarise: doubling_time = mean(doubling_time)
for-each: strain
```

## Results

```results
save:
  doubling_time: doubling-times.xlsx
chart:
  data: od
  mark: line
  x: time
  y: od
  colour: strain
```
