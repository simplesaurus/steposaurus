# Wound healing: how fast the gap closes

## You'll need

```inputs
images:
  label: a folder of images, one for each well at each time point
  type: Directory
  names: "{well}_t{time_point}.tif"
interval:
  label: time between images
  type: float
  unit: min
  default: 30
plate_map:
  label: the treatment each well had
  form: plate-map
  wells: 96
  columns: [treatment]
```

## Measure the gap

Finds the gap in each image (the area with no cells) and measures its area.

```step
action: measure-gap
as: gap_area
```

## Work out how fast it closes

Works out how much of the gap is left at each time, compared with the first image of the
same well, then fits a straight line through it for each well: its slope is how fast the
gap closes. Then averages the speeds for each treatment.

```step
calculate:
  - time = time_point * $interval
  - gap_left = gap_area / first(gap_area)
for-each: well
order-by: time
```

```step
action: fit-line
x: time
y: gap_left
for-each: well
as: fit
```

```step
in: $fit
calculate: closing_speed = -slope
```

```step
summarise: closing_speed = mean(closing_speed)
for-each: treatment
```

## Results

```results
chart:
  data: gap_left
  mark: line
  x: time
  y: gap_left
  colour: treatment
save:
  gap_area: gaps.xlsx
  closing_speed: closing-speed.xlsx
```
