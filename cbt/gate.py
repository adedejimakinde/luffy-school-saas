"""The door every staff CBT route shares: a login that holds no CBT role here is not found.

`docs/cbt.md`, "Live invigilation". The principal, the vice principal, a teacher and the
administrator reach CBT by their roles, and each route then asks its own question of them
(`cbt.access`), answering 403 with a sentence where the page has one to say. **Anybody else
signed in here** (a bursar, a parent, a student, a bursar named invigilator) is told the
route is not there, 404, before any route is asked: the same answer as a route that does
not exist, so nothing about the school's tests can be learnt from which routes refuse.

Two kinds of route stay on the plain `session_auth`, each asking its own question: the
live view and the invigilator routes (`cbt.live_api`), which an invigilator of any staff
role reads, and a parent's or a student's released scores (`cbt.results_api`).

Reads `request.school_roles`, which `SchoolAccessMiddleware` already read with
`User.roles_at()` for this request, so the door costs no query. It is used here only to
**refuse**: a login it lets through is asked again by `roles_at()` in the route's own gate.
"""

from django.http import Http404

from accounts.models import Role
from accounts.session import SchoolSessionAuth

#: Who reaches the staff CBT routes at all, by role.
CBT_ROLES = frozenset(
    {Role.PRINCIPAL.value, Role.VICE_PRINCIPAL_ACADEMIC.value, Role.TEACHER.value, Role.ADMIN.value}
)


class CbtStaffAuth(SchoolSessionAuth):
    def authenticate(self, request, key):
        user = super().authenticate(request, key)
        if user is not None and not set(getattr(request, "school_roles", ())) & CBT_ROLES:
            raise Http404("Not found.")
        return user


#: The staff CBT routers' auth: `session_auth`, and 404 for a login with no CBT role here.
cbt_staff_auth = CbtStaffAuth()

__all__ = ["CBT_ROLES", "CbtStaffAuth", "cbt_staff_auth"]
