# Get photos ready for the web

> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.
>
> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:
>
> ```
> powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus 8gw9kezh7s"
> ```
>
> **Mac**: open the *Terminal* app (Applications → Utilities) and paste the line below.
>
> **Linux**: open a terminal and paste the line below.
>
> ```
> (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- 8gw9kezh7s
> ```
>
> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.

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
