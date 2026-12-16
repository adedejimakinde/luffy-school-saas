"""An SVG drawn once as a PNG, so no SVG is ever kept or served.

SVG is refused by every upload kind (`files.kinds`): it is a document, not a picture,
and it can carry script, links, event handlers, HTML in a `foreignObject` and references
to other files and hosts. The free CBT practice's import takes SVG diagrams all the same
(`practice.pictures`), because that is what most diagram tools write, and it turns each
one into a PNG here **before** it reaches the upload service. What the service then keeps
is a WebP drawn from that PNG's pixels (`files.images`), as for any question picture.

Two steps, each enough on its own for a picture shown in an `<img>`, together because an
uploaded file is hostile until shown otherwise:

1. **Cleaned** (`clean()`): parsed with no DTD, no entities and no network, and rebuilt
   with only drawing elements. Removed: `script`, `foreignObject`, `image`, `feImage`,
   animation (which can rewrite a link), every element outside the SVG namespace, every
   comment and processing instruction, every `on...` attribute, every link (`a` is
   unwrapped to its contents), and every reference that is not to a part of the same
   picture (`href`, `xlink:href` and `url(...)` must start with `#`; `@import` goes).
   A file that declares entities is refused outright.
2. **Drawn** (`to_png()`) by resvg, which runs no script and reaches no network, at a
   size worked out here from the file's own width, height or viewBox, so a picture that
   claims to be a million pixels wide is drawn at most `MAX_WIDTH` by `MAX_HEIGHT`.
"""

import io
import re

from .images import Refused
from .kinds import Kind, profile_for

#: The widest a drawn diagram is: the question picture's own width (`files.kinds`).
MAX_WIDTH = profile_for(Kind.QUESTION_IMAGE).widths[0]
#: A small diagram is drawn at least this wide, so it is sharp on a phone at 2x.
MIN_WIDTH = 640
MAX_HEIGHT = 2400

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"

#: What a diagram is drawn with. Everything else is taken out with its contents.
ELEMENTS = frozenset({
    "svg", "g", "defs", "symbol", "use", "title", "desc", "switch", "style",
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "text", "tspan", "textPath",
    "linearGradient", "radialGradient", "stop", "pattern", "clipPath", "mask", "marker",
    "filter", "feBlend", "feColorMatrix", "feComponentTransfer", "feComposite", "feConvolveMatrix",
    "feDiffuseLighting", "feDisplacementMap", "feDistantLight", "feDropShadow", "feFlood",
    "feFuncA", "feFuncB", "feFuncG", "feFuncR", "feGaussianBlur", "feMerge", "feMergeNode",
    "feMorphology", "feOffset", "fePointLight", "feSpecularLighting", "feSpotLight", "feTile",
    "feTurbulence",
})
#: Kept for their contents, without themselves: a link around a label keeps the label.
UNWRAPPED = frozenset({"a"})

_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)
_DANGER = re.compile(r"javascript:|vbscript:|data:|expression\s*\(|@import|behavior\s*:|-moz-binding", re.I)
_LENGTH = re.compile(r"^\s*([0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?)\s*(px|pt|pc|mm|cm|in)?\s*$", re.I)
_PER_UNIT = {None: 1.0, "px": 1.0, "pt": 96 / 72, "pc": 16.0, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96.0}


def looks_like_svg(raw: bytes) -> bool:
    head = bytes(raw[:2048]).lstrip(b"\xef\xbb\xbf").lstrip().lower()
    return head.startswith((b"<svg", b"<?xml", b"<!--", b"<!doctype svg")) and b"<svg" in raw[:65536].lower()


def _local(tag) -> tuple:
    """`(namespace, name)` of an element or attribute name."""
    if not isinstance(tag, str):
        return None, None
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return None, tag


def _external(value: str) -> bool:
    """Does this value point anywhere outside the picture, or run anything?"""
    if _DANGER.search(value):
        return True
    return any(not target.strip().startswith("#") for _, target in _URL.findall(value))


def _clean_attributes(element):
    for name in list(element.attrib):
        ns, local = _local(name)
        value = element.attrib[name]
        keep = True
        if local.lower().startswith("on"):
            keep = False
        elif ns not in (None, XLINK_NS, XML_NS):
            keep = False
        elif local == "href":
            keep = value.strip().startswith("#") and not _DANGER.search(value)
        elif ns == XLINK_NS:
            keep = False
        elif _external(value):
            keep = False
        if not keep:
            del element.attrib[name]


def _unwrap(element):
    """Put an element's children where it was, and remove it."""
    parent = element.getparent()
    at = parent.index(element)
    if element.text:
        _append_text(parent, at, element.text)
    for child in list(element):
        at += 1
        parent.insert(at, child)
    tail = element.tail
    parent.remove(element)
    if tail:
        _append_text(parent, at, tail)


def _append_text(parent, at, text):
    if at == 0:
        parent.text = (parent.text or "") + text
    else:
        sibling = parent[at - 1]
        sibling.tail = (sibling.tail or "") + text


def _drop(element):
    parent = element.getparent()
    if element.tail:
        _append_text(parent, parent.index(element), element.tail)
    parent.remove(element)


def clean(raw: bytes) -> bytes:
    """The SVG with only its drawing left in it, as UTF-8, or `Refused`."""
    from lxml import etree

    if len(raw) > 4 * 1024 * 1024:
        raise Refused("That SVG is far too large to be a diagram.")
    if re.search(rb"<!ENTITY", raw, re.I):
        raise Refused("That SVG declares entities, which are not allowed. Save it again as plain SVG.")
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False,
        remove_comments=True, remove_pis=True,
    )
    try:
        root = etree.fromstring(raw, parser)
    except (etree.XMLSyntaxError, ValueError):
        raise Refused("That SVG could not be read. Save it again as plain SVG.")
    if root is None or _local(root.tag) != (SVG_NS, "svg"):
        raise Refused("That file is not an SVG picture.")
    # Depth first, from the bottom, so removing an element never skips its siblings.
    for element in reversed(list(root.iter())):
        if element is root:
            continue
        ns, local = _local(element.tag)
        if ns is None and local is None:  # a comment or an entity left by the parser
            _drop(element)
        elif ns == SVG_NS and local in UNWRAPPED:
            _clean_attributes(element)
            _unwrap(element)
        elif ns != SVG_NS or local not in ELEMENTS:
            _drop(element)
        else:
            _clean_attributes(element)
            if local == "style" and element.text and _external(element.text):
                element.text = ""
    _clean_attributes(root)
    return etree.tostring(root, encoding="utf-8")


def _length(value):
    match = _LENGTH.match(value or "")
    if not match:
        return None
    number = float(match.group(1)) * _PER_UNIT[(match.group(2) or "").lower() or None]
    return number if number > 0 else None


def natural_size(cleaned: bytes):
    """`(width, height)` the SVG says it is, in CSS pixels: its width and height, or its viewBox."""
    from lxml import etree

    root = etree.fromstring(cleaned, etree.XMLParser(resolve_entities=False, no_network=True))
    width, height = _length(root.get("width")), _length(root.get("height"))
    box = [float(n) for n in re.findall(r"-?[0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?", root.get("viewBox") or "", re.I)]
    if len(box) == 4 and box[2] > 0 and box[3] > 0:
        if width and not height:
            height = width * box[3] / box[2]
        elif height and not width:
            width = height * box[2] / box[3]
        elif not width and not height:
            width, height = box[2], box[3]
    return (width or 100.0, height or 100.0)


def drawn_size(width: float, height: float):
    """The pixels a diagram this size is drawn at: `MIN_WIDTH` to `MAX_WIDTH` wide, at most `MAX_HEIGHT` tall."""
    target_w = min(MAX_WIDTH, max(MIN_WIDTH, width))
    target_h = target_w * height / width
    if target_h > MAX_HEIGHT:
        target_h = MAX_HEIGHT
        target_w = target_h * width / height
    return max(1, round(target_w)), max(1, round(target_h))


def to_png(raw: bytes) -> bytes:
    """The SVG, cleaned, drawn as a PNG. `Refused` for anything that is not a readable SVG."""
    import resvg_py
    from PIL import Image

    cleaned = clean(raw)
    width, height = drawn_size(*natural_size(cleaned))
    try:
        png = bytes(resvg_py.svg_to_bytes(svg_string=cleaned.decode("utf-8"), width=width, height=height))
    except (ValueError, RuntimeError):
        raise Refused("That SVG could not be drawn. Save it again as plain SVG, or as a PNG.")
    try:
        with Image.open(io.BytesIO(png)) as image:
            if image.format != "PNG" or image.width > MAX_WIDTH or image.height > MAX_HEIGHT:
                raise Refused("That SVG could not be drawn. Save it again as a PNG.")
    except OSError:
        raise Refused("That SVG could not be drawn. Save it again as a PNG.")
    return png


__all__ = ["MAX_HEIGHT", "MAX_WIDTH", "MIN_WIDTH", "clean", "drawn_size", "looks_like_svg", "natural_size", "to_png"]
