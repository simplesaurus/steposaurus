# Get photos ready for the web

## You'll need

```inputs
photos:
  label: a folder of raw photos from the camera
  type: Directory
  format: orf
fewest_stars:
  label: the fewest stars a photo needs
  type: int
  default: 3
web_size:
  label: length of the longest side
  type: int
  unit: px
  default: 2048
watermark:
  label: text for the corner of each photo
  type: string
  default: © Your Name
```

## Choose the photos

Keeps only the photos rated with at least the fewest stars.

```step
keep-only: stars >= $fewest_stars
reason: rated below the fewest stars
```

## Develop

Converts each raw file with the camera's own colours, lightens or darkens it
gently, and straightens it if it's tilted by less than 3°.

```step
action: develop-raw
colours: camera
```

```step
action: fix-exposure
strength: gentle
```

```step
action: straighten
largest_tilt: 3 deg
```

## Prepare for the web

Shrinks each photo to the web size and adds the watermark in the bottom right corner.

```step
action: resize
longest_side: $web_size
```

```step
action: add-text
text: $watermark
corner: bottom-right
```

## Results

```results
save:
  photos:
    file: "web/{date_taken:%Y-%m-%d}_{number:03}.jpg"
    quality: 85
```
