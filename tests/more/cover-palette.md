# Colour palette of a poster or book cover

> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.
>
> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:
>
> ```
> powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus m8cxfywdds"
> ```
>
> **Mac**: open the *Terminal* app (Applications → Utilities) and paste the line below.
>
> **Linux**: open a terminal and paste the line below.
>
> ```
> (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- m8cxfywdds
> ```
>
> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.

Finds the poster, book cover or other rectangle in each photo, straightens it
as if it had been photographed head on, and works out its main colours.

## You'll need

```inputs
photos:
  label: a folder of photos, each with one poster, cover or other rectangle in it
  type: Directory
  format: [jpg, jpeg, png, webp]
colours:
  label: how many colours in each palette
  type: int
  default: 6
```

## Find and straighten the rectangle

Finds the largest four-cornered shape in each photo with OpenCV, and
straightens it. Photos with no clear rectangle are used whole.

```python
# Find the largest rectangle in the photo and straighten it.
# packages: opencv-python-headless==5.1.0.95
import cv2
import numpy as np


def each(file, row, folder):
    image = cv2.imread(str(file))
    if image is None:
        raise ValueError(f"{file.name} can't be read as an image")
    scale = min(1.0, 1000 / max(image.shape[:2]))
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    grey = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    edges = cv2.dilate(cv2.Canny(grey, 50, 150), None, iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    photo = small.shape[0] * small.shape[1]
    corners = None
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        # Not too small, and not the photo's own edge.
        if len(approx) == 4 and cv2.isContourConvex(approx) and 0.1 * photo < cv2.contourArea(approx) < 0.95 * photo:
            corners = approx.reshape(4, 2) / scale
            break
    if corners is None:
        return {"found": "no", "outlined": None}

    # Top left has the smallest x + y; top right the smallest y - x.
    total, diff = corners.sum(axis=1), np.diff(corners, axis=1).ravel()
    tl, br, tr, bl = (corners[total.argmin()], corners[total.argmax()],
                      corners[diff.argmin()], corners[diff.argmax()])
    width = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    m = cv2.getPerspectiveTransform(np.float32([tl, tr, br, bl]),
                                    np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]]))
    cover = folder / "cover.png"
    cv2.imwrite(str(cover), cv2.warpPerspective(image, m, (width, height)))

    outlined = image.copy()
    cv2.polylines(outlined, [np.int32([tl, tr, br, bl])], True, (180, 30, 255), max(3, image.shape[1] // 250))
    cv2.imwrite(str(folder / "outlined.jpg"), outlined)
    return {"file": cover, "found": "yes", "outlined": folder / "outlined.jpg"}
```

## Work out the colours

Finds the main colours with Pylette, from most to least of the cover.

```python
# Find the main colours, from most to least of the picture.
# packages: pylette==6.0.0
from pylette import extract_colors


def each(file, row, folder):
    palette = extract_colors(image=str(file), palette_size=int(inputs["colours"]), sort_mode="frequency")
    colours = [c for c in palette.colors if c.frequency > 0]
    palette.save(w=80, h=80, filename=str(folder / "palette"), extension="png")
    return {
        "palette": " ".join(c.hex for c in colours),
        "shares": " ".join(f"{c.frequency:.0%}" for c in colours),
        "main_colour": colours[0].hex,
        "swatches": folder / "palette.png",
    }
```

## Results

```results
show:
  outlined: the rectangle found in each photo
save:
  palette: palettes.xlsx
  file: "covers/{stem}.png"
  swatches: "palettes/{stem}.png"
```
