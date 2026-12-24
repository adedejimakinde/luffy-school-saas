"""What a pupil or a parent has here, and nothing of anybody else's.

Somebody arrives as one of two things: a **parent** signed in to their own account, who has
each of their children at this school (`timetable.publish.children_of`), or a **pupil**
signed in with their exam slip (`homework.door`), who has themselves. `caller()` says
which, once a request, and every question after that is asked of the children it holds: a
child who is not among them does not exist here, and neither does a post for another arm.
"""

from dataclasses import dataclass
from typing import List, Optional

from accounts.models import Role
from timetable.publish import children_of

from . import access, door
from .models import Post, PostFile, SentBy, SubmissionFile
from .posting import name_of
from .work import Standing, standing, standings, why_not_taken

#: Where a post is for one child. `READ` is a note or a home activity.
READ, DUE, SUBMITTED, RETURNED = "read", "due", "submitted", "returned"


@dataclass(frozen=True)
class Child:
    """One child: their STUDENT membership, and their arm this term or None."""

    student: object
    group: Optional[object]

    @property
    def pk(self) -> int:
        return self.student.pk


@dataclass(frozen=True)
class Caller:
    kind: SentBy
    #: The login their uploads belong to: the parent's, or the pupil's own.
    user: object
    name: str
    children: List[Child]

    def child(self, student_id) -> Optional[Child]:
        return next((c for c in self.children if c.pk == student_id), None)


def caller(request, token) -> Optional[Caller]:
    """Who is asking on a school's own address, or None. A parent signed in here comes first:
    on a phone a family shares, they have the child's work and any other child's too."""
    school = getattr(request, "school", None)
    if school is None:
        return None
    user = request.user
    if Role.PARENT.value in access.roles_of(user, school):
        children = [Child(student, group) for student, group in children_of(user, school)]
        return Caller(SentBy.PARENT, user, name_of(user), children)
    student = door.pupil_of(school, token)
    if student is None:
        return None
    placed = access.placement_in(student.pk, access.current_term())
    return Caller(
        SentBy.PUPIL, student.user, student.user.full_name, [Child(student, placed.class_group if placed else None)]
    )


@dataclass
class Item:
    post: Post
    standing: object
    state: str
    #: Why work cannot be sent now, or "". Only for a post that work is sent in for.
    why_not: str = ""

    @property
    def missed(self) -> bool:
        return self.state == DUE and self.post.is_sent_in and bool(self.why_not)


def _item(post, now_at, now) -> Item:
    if not post.is_assignment:
        return Item(post, now_at, READ)
    why_not = why_not_taken(post, now_at, now) if post.is_sent_in else ""
    if now_at.returned:
        state = RETURNED
    elif now_at.latest is not None:
        state = SUBMITTED
    else:
        state = DUE
    return Item(post, now_at, state, why_not)


def items_for(child: Child, now) -> List[Item]:
    """Everything up now for this child's arm, newest first, with where each is for them."""
    posts = list(access.posts_for_child(child.pk, access.current_term()))
    have = standings([p for p in posts if p.is_assignment], [child.pk])
    return [_item(post, have.get((post.pk, child.pk), Standing()), now) for post in posts]


def item_for(child: Child, post_id, now) -> Optional[Item]:
    post = access.post_for_child(child.pk, access.current_term(), post_id)
    return None if post is None else _item(post, standing(post, child.pk), now)


def file_for(who: Caller, key: str):
    """The file at this address if one of this caller's children may read it, else None."""
    term = access.current_term()
    on_a_post = PostFile.objects.filter(file_key=key).first()
    if on_a_post is not None:
        reads = any(access.post_for_child(c.pk, term, on_a_post.post_id) for c in who.children)
        return on_a_post if reads else None
    in_work = SubmissionFile.objects.select_related("submission").filter(file_key=key).first()
    if in_work is None:
        return None
    theirs = who.child(in_work.submission.student_membership_id)
    if theirs is None or access.post_for_child(theirs.pk, term, in_work.submission.post_id) is None:
        return None
    return in_work


__all__ = [
    "Caller", "Child", "DUE", "Item", "READ", "RETURNED", "SUBMITTED", "caller", "file_for", "item_for", "items_for",
]
