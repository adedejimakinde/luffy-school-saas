"""Whether a school's own pages say "Assignments" (`/assignments/mine/`).

There is no switch: a school whose teachers have posted something this term has the link on
its sign-in doors, for a pupil who has no account, and on a parent's Report cards page. A
school that does not use this is not offered an empty page. One statement.
"""

from django.db.models import Exists, OuterRef

from .models import Post, PostRemoval

PATH = "/assignments/mine/"


def is_used(class_group_ids=None) -> bool:
    """Something is up this term, for these arms or for any."""
    posts = Post.objects.filter(term__is_current=True).exclude(
        Exists(PostRemoval.objects.filter(post=OuterRef("pk")))
    )
    if class_group_ids is not None:
        posts = posts.filter(class_group_id__in=class_group_ids)
    return posts.exists()


__all__ = ["PATH", "is_used"]
