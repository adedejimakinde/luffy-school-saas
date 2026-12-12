"""A test's paper as one student's device receives it: their order, and **no key**.

`docs/cbt.md`, "Offline": "No keys and no explanations ever reach the device." This is
the one function that shapes a paper for a student, so the rule is held in one place:
`for_device()` builds each item from the fields named in `SENT`, and nothing else of a
`TestItem` is read. A test asserts the payload carries no `correct_index`, no
`explanation` and no other student's order.

Each option keeps its **original index**, because marking compares original indexes,
never letters (`docs/cbt.md`, "Integrity"); the letters a student sees are only their
order on this student's screen. The order comes from a seed (stored on the attempt in
step 4), so a student who signs in again gets the same paper in the same order.

**An option's picture travels with the option** (`docs/cbt.md`, "Pictures in options"):
each option is built from its original index, its words and its picture together, so a
shuffle moves them as one and cannot pair a picture with another option's words. An
option without a picture is sent as it always was, `{"index", "text"}`; one with a picture
adds `image` (where it is fetched from) and `image_alt` (what it shows, said in its place
when it cannot be fetched).

In step 3 nothing sends this to a student: the preview a teacher, the vice principal or
the principal opens ("Try it as a student") is the same function, so what they review is
what a student would get.
"""

import random

from django.db.models import Q

from .models import TestItem, option_pictures_of

#: The only fields of a `TestItem` a device is sent.
SENT = ("id", "stem", "image_key", "image_alt", "options", "option_images", "marks")


def order_for(seed, count: int, shuffle: bool) -> list:
    """The positions `0..count-1` in this seed's order, or as set if not shuffled."""
    order = list(range(count))
    if shuffle:
        random.Random(f"q:{seed}").shuffle(order)
    return order


def option_order_for(seed, item_id, count: int, shuffle: bool) -> list:
    order = list(range(count))
    if shuffle:
        random.Random(f"o:{seed}:{item_id}").shuffle(order)
    return order


def option_for_device(index, text, picture, image_url=None) -> dict:
    """One option as a device gets it: its original index, its words, and its picture."""
    option = {"index": index, "text": text}
    if picture["key"]:
        option["image"] = image_url(picture["key"]) if image_url else None
        option["image_alt"] = picture["alt"]
    return option


def items_naming(key):
    """The test items whose copy carries this picture, as the question's own or an
    option's (frozen in `option_images`, found by Postgres' JSON containment). Who may be
    sent a picture is asked of these, so an option's picture and the question's answer to
    exactly the same rules (`bank_api.picture`, `sit_views.picture`)."""
    return TestItem.objects.filter(Q(image_key=key) | Q(option_images__contains=[{"key": key}]))


def section_seed(seed, position: int) -> str:
    """The seed a section's questions are shuffled by: the attempt's own for the first,
    so a class test's order is exactly what it always was, and its own for each other
    subject of a UTME-style sitting."""
    return seed if position == 0 else f"{seed}:s{position}"


def ordered(test, items, seed, sections=None) -> list:
    """`[(section index, number in its section, item)]`: one student's paper in their order.

    The test's subjects one after another, in their positions, and each subject's questions
    shuffled by `section_seed()` and numbered from 1 within it. A test of one section is
    numbered and ordered exactly as `order_for(seed, ...)` always ordered it. `sections`
    is `{section id: position}`; read from the items when not given.
    """
    if sections is None:
        sections = {s.pk: s.position for s in test.sections.all()} if len({i.section_id for i in items}) > 1 else {}
    groups = {}
    for item in sorted(items, key=lambda i: i.position):
        groups.setdefault(sections.get(item.section_id, 0), []).append(item)
    out = []
    for index, position in enumerate(sorted(groups)):
        group = groups[position]
        for number, at in enumerate(order_for(section_seed(seed, position), len(group), test.shuffle_questions), start=1):
            out.append((index, number, group[at]))
    return out


def for_device(test, items, seed, *, image_url=None, sections=None) -> dict:
    """The paper for one student: items in their order, options in theirs, no answers.

    `items` are the test's `TestItem` rows; `image_url(key)` says where a picture is
    fetched from, or the key is left out. `sections` is the test's subjects as
    `cbt.modes.sections_of()` gives them; each item names the one it is in (`section`,
    an index into them), and is numbered within it.
    """
    sections = sections if sections is not None else _sections(test)
    positions = {s["id"]: s["position"] for s in sections}
    shown = []
    for index, number, item in ordered(test, items, seed, positions):
        values = {name: getattr(item, name) for name in SENT}
        options = values["options"]
        pictures = option_pictures_of(options, values["option_images"])
        picture = values["image_key"]
        shown.append(
            {
                "id": values["id"],
                "number": number,
                "section": index,
                "stem": values["stem"],
                "image": image_url(picture) if picture and image_url else None,
                "image_alt": values["image_alt"] if picture else "",
                "marks": values["marks"],
                "options": [
                    option_for_device(i, options[i], pictures[i], image_url)
                    for i in option_order_for(seed, values["id"], len(options), test.shuffle_options)
                ],
            }
        )
    return {
        "title": test.title,
        "mode": test.kind,
        "sections": [{"subject": s["subject"], "count": s["count"]} for s in sections],
        "duration": test.duration,
        "can_go_back": test.can_go_back,
        "grid": test.grid,
        "calculator": test.calculator,
        "items": shown,
    }


def _sections(test) -> list:
    from .modes import sections_of

    return sections_of(test)


__all__ = ["SENT", "for_device", "ordered", "section_seed", "items_naming", "option_for_device", "option_order_for", "order_for"]
