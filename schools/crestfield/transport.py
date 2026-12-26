"""Crestfield's school bus (`docs/transport.md`), set up as its staff would set it up.

The administrator switched it on, the bursar added one bus and two routes and put sixteen
pupils on them, through `transport`'s own services, so every fee on a bill is a charge the
bursar's form made and every step is in the audit trail.

- **Bus 1**, 18 seats, with the demo's teacher as its attendant, so `cfc.teacher` has
  Transport in the menu, and today's list with Boarded and Dropped to tick.
- **Kuto route** and **Obantoko route**, three stops each. The demo's parent's two children
  ride the first one, both ways, so `cfc.parent` sees their stop and times.
- **One pupil moved** from one route to the other after six weeks. The bursar took the
  suggested credit for the old route and the suggested charge for the new one.
- About half have paid the bus fee. The driver's name and number are not shown to parents.

The names are in plain spelling and the numbers are reserved for fiction, as everywhere here.
"""

import uuid
from datetime import time, timedelta

KOBO = 100

BUS = {"name": "Bus 1", "plate_number": "ABK 214 XA", "seats": 18, "driver_name": "Mr Sunday Ogunleye",
       "driver_phone": "+12085550150"}
CONTACT_NUMBER = "+12085550151"
#: `(name, one way, both ways, ((stop, landmark, morning, afternoon), ...))`, naira a term.
ROUTES = (
    ("Kuto route", 20_000, 30_000, (
        ("Panseke Junction", "Opposite the filling station", "06:35", "15:25"),
        ("Kuto Roundabout", "By the motor park gate", "06:50", "15:10"),
        ("Ibara Housing Estate", "At the first gate", "07:05", "14:55"),
    )),
    ("Obantoko route", 25_000, 40_000, (
        ("Obantoko Market", "In front of the bank", "06:20", "15:45"),
        ("Asero Bus Stop", "By the stadium road", "06:40", "15:30"),
        ("Onikolobo Junction", "Beside the pharmacy", "06:55", "15:15"),
    )),
)
#: `(class, seat in the class, route, stop, morning, afternoon)`. Seat 0 of JSS 2A and of SS 1A
#: are the demo's parent's children. A smaller class has as many riders as it has seats for.
RIDERS = (
    ("JSS 2A", 0, 0, 0, True, True), ("SS 1A", 0, 0, 0, True, True),
    ("JSS 1A", 1, 0, 0, True, True), ("JSS 1A", 2, 0, 1, True, True), ("JSS 1B", 3, 0, 1, True, False),
    ("JSS 2A", 4, 0, 2, True, True), ("JSS 3B", 2, 0, 2, False, True), ("SS 2A", 1, 0, 1, True, True),
    ("JSS 1B", 1, 1, 0, True, True), ("JSS 2B", 5, 1, 0, True, True), ("JSS 3A", 3, 1, 1, True, True),
    ("SS 1B", 4, 1, 1, True, False), ("SS 1B", 6, 1, 2, True, True), ("SS 2B", 2, 1, 2, False, True),
    ("SS 3A", 7, 1, 0, True, True),
)
#: Moved after six weeks: the class and seat, then where from and where to.
MOVED = ("JSS 3A", 1, (0, 1), (1, 2))
REASON = "Family moved from Kuto to Onikolobo in week six"


def add(school, term, staff, placed, *, parents_children=()):
    """The bus, its routes and its riders. `parents_children` ride wherever they sit in class."""
    from fees import services as fees
    from fees.models import PaymentMethod
    from transport import fleet, places

    admin, bursar = staff["admin"].user, staff["bursar"].user
    fleet.switch_as(admin, school, True)
    school.refresh_from_db(fields=["transport_on"])
    fleet.save_settings_as(bursar, school, boarding_check=True, contact_number=CONTACT_NUMBER,
                           show_driver_to_parents=False)
    bus = fleet.save_bus_as(bursar, school, attendant_id=staff["teacher"].pk, **BUS)
    stops = []
    for name, one_way, both_ways, wanted in ROUTES:
        route = fleet.save_route_as(
            bursar, school, name=name, bus_id=bus.pk, one_way_kobo=one_way * KOBO, both_ways_kobo=both_ways * KOBO,
            stops=[fleet.StopIn(name=stop, landmark=landmark, morning_at=time.fromisoformat(morning),
                                afternoon_at=time.fromisoformat(afternoon))
                   for stop, landmark, morning, afternoon in wanted],
        )
        stops.append(list(route.stops.order_by("position")))

    def ride(child, stop, *, day=term.starts_on, morning=True, afternoon=True, **more):
        return places.assign_as(bursar, school, child.pk, stop_id=stop.pk, morning=morning, afternoon=afternoon,
                                day=day, form_key=uuid.uuid4(), **more).rider

    at_home = {child.pk for child in parents_children}
    taken = set()

    def child_of(class_name, seat):
        """The child in that seat; seat 0 is the parent's own child in that class."""
        here = placed[class_name]
        if seat == 0:
            return next((c for c in here if c.pk in at_home), None)
        return next((c for c in here[seat:] if c.pk not in at_home and c.pk not in taken), None)

    for n, (class_name, seat, route, stop, morning, afternoon) in enumerate(RIDERS):
        child = child_of(class_name, seat)
        if child is None:
            continue
        taken.add(child.pk)
        rider = ride(child, stops[route][stop], morning=morning, afternoon=afternoon)
        if n % 2 == 0:
            fees.record_payment(child, term, rider.charge.entry.amount_kobo, method=PaymentMethod.CASH,
                                effective_on=term.starts_on + timedelta(days=n % 5), recorded_by=bursar)
    class_name, seat, (route, stop), (to_route, to_stop) = MOVED
    child = child_of(class_name, seat)
    if child is not None:
        ride(child, stops[route][stop])
        ride(child, stops[to_route][to_stop], day=term.starts_on + timedelta(weeks=6),
             credit=places.Choice(places.SUGGESTED, reason=REASON), charge=places.Choice(places.SUGGESTED))
    return bus


__all__ = ["BUS", "CONTACT_NUMBER", "MOVED", "REASON", "RIDERS", "ROUTES", "add"]
