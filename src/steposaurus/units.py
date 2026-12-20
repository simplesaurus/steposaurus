"""Units: `0.3 mm`, `100 µL`, `30 µm²`, carried through formulas by pint.

One registry for everything, so quantities from inputs, settings and formulas
can be combined. Pixels are their own dimension here: pint's `px` is a CSS
pixel (1/96 inch), which would turn an image's pixels into millimetres.
"""

from __future__ import annotations

import re

import pint

ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
ureg.define("image_pixel = [image_pixel]")
Quantity = ureg.Quantity

_PIXEL = re.compile(r"\b(px|pixels?)\b")
_SUPERSCRIPT = str.maketrans({"²": "**2", "³": "**3"})


class UnitError(ValueError):
    """A unit Steposaurus can't read, or two that don't go together."""


def _prepare(text: str) -> str:
    return _PIXEL.sub("image_pixel", text.translate(_SUPERSCRIPT)).replace("^", "**")


def unit(text: str | None):
    """A unit from its name (`mL`, `µm²`, `px`); None for none."""
    if text is None or str(text).strip() in ("", "1"):
        return ureg.dimensionless
    try:
        return ureg.Unit(_prepare(str(text).strip()))
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, ValueError, TypeError,
            AttributeError) as e:
        raise UnitError(f"{text!r} isn't a unit Steposaurus knows") from e


def quantity(value, default_unit=None):
    """A number with its unit, from `0.3 mm`, `100`, or a number.

    A bare number takes default_unit (the setting's or input's own unit).
    """
    if isinstance(value, bool):
        raise UnitError(f"{value!r} isn't a number")
    if isinstance(value, (int, float)):
        return Quantity(value, unit(default_unit))
    text = str(value).strip().replace("_", "")
    try:
        q = Quantity(_prepare(text))
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, ValueError, TypeError,
            AttributeError) as e:
        raise UnitError(f"{value!r} isn't a number with a unit (like 0.3 mm)") from e
    if not isinstance(q, pint.Quantity):
        q = Quantity(q, ureg.dimensionless)
    if q.unitless and default_unit is not None:
        q = Quantity(q.magnitude, unit(default_unit))
    return q


def same_kind(a, b) -> bool:
    return unit(a).dimensionality == unit(b).dimensionality


def show(u) -> str:
    """A unit as a person writes it: mL, µm², px."""
    if u is None or u == ureg.dimensionless:
        return ""
    text = f"{u:~P}".replace("image_pixel", "px")
    # Litres as labs write them: mL, µL, not ml, μl.
    return re.sub(r"(?<![A-Za-z])(μ|m|n|d|c|k)?l(?![A-Za-z])", lambda m: (m.group(1) or "") + "L", text)
