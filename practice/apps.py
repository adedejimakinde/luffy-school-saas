from django.apps import AppConfig


class PracticeConfig(AppConfig):
    """Free public CBT practice on www.classnode.co (`docs/cbt-practice.md`).

    A shared app: its tables are in the public schema and never in a school's.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "practice"
    verbose_name = "CBT practice"
