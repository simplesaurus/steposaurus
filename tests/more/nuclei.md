# Fluorescence in each nucleus

Finds the nuclei in each image (blue channel) and measures the green signal
inside them, then compares treatments.

## You'll need

```inputs
images:
  label: a folder of two-channel images, one per well
  type: Directory
  names: "{well}.tif"
plate_map:
  label: the treatment each well had
  form: plate-map
  wells: 96
  columns: [treatment]
```

## Find the nuclei

Finds the nuclei in the blue channel.

```step
action: find-objects
channel: 1
smallest: 30 px**2
```

## Measure the green signal

Measures the green signal inside the nuclei, and averages it for each treatment.

```step
action: measure-objects
channel: 2
```

```step
summarise:
  - brightness = mean(mean_brightness)
  - nuclei = sum(objects)
for-each: treatment
```

## Results

```results
save:
  brightness: brightness.xlsx
chart:
  data: brightness
  mark: bar
  x: treatment
  y: brightness
```
