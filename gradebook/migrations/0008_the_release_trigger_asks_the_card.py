"""The trigger that stops a released mark changing asks the card, not the conduct section.

Audit finding H-11 (`docs/audit/2026-12-part3-offline-limits-backups.md`), the database
half of part 1's F-06 (issue #34).

## What was wrong

`gradebook_scores_stop_at_release` (`0002`) asked two questions. The first, "has a card
for this child gone home this term?", was answered from `results_releasedtraitrating`,
the frozen conduct section. A school with the conduct section switched off freezes no
rating for anybody, so the first question found nothing, and the second asked about the
class the child sits in *now*. Release JSS 1A, move the child to JSS 3B whose sheet is a
draft, and one `UPDATE gradebook_score SET value = 3` changed a mark on a card a parent
was holding. The service had already moved to `ReleasedCard` (`gradebook.services.
_require_this_card_has_not_gone_home()`); the trigger had not.

## What this does

The first question is now asked of `results_releasedcard`: one row for every child on
the roster of every class whose sheet was released, written inside the release
transaction whatever the school has switched on (`results.cards.freeze_for_release()`).
The card carries the term and the class the child was in when it went home, so this is
the release state of the score's own term and of the class the score was marked in,
and neither the conduct switch nor a later class move can reach it. Any version of the
card counts: a revision does not un-send the card that went home.

The other question, the current class's sheet state, stays, and is now asked first.
Either refusal is a refusal; the order only decides which sentence a child who stayed
put is given, and asking it first keeps the one `0002` gave them. It is also the only
question that reaches a child placed into a class after it was released, who has no
card (issue #165).

The message keeps its sentence, so every refusal that names it still finds it.
"""

from importlib import import_module

from django.db import migrations

LIVE_FUNCTION = """
CREATE OR REPLACE FUNCTION gradebook_scores_stop_at_release() RETURNS trigger AS $$
DECLARE
    subject gradebook_score%ROWTYPE;
    released_group text;
    card_went_home boolean;
    class_is_released boolean;
BEGIN
    IF TG_OP = 'DELETE' THEN
        subject := OLD;
    ELSE
        subject := NEW;
    END IF;

    -- Is the child's current class released? Asked first only so that a child who
    -- stayed put is refused with the sentence `0002` gave them; it is also the only
    -- question that reaches a child placed into a class after its release, who has
    -- no card (issue #165).
    SELECT g.name, TRUE INTO released_group, class_is_released
    FROM gradebook_assessment a
    JOIN results_resultsheet s
      ON s.term_id = a.term_id
    JOIN academics_classplacement p
      ON p.class_group_id = s.class_group_id AND p.term_id = s.term_id
    JOIN academics_classgroup g
      ON g.id = s.class_group_id
    WHERE a.id = subject.assessment_id
      AND p.student_membership_id = subject.student_membership_id
      AND s.state = 'released'
    LIMIT 1;

    IF class_is_released THEN
        RAISE EXCEPTION
            'this term has been released for %; its marks are part of a card '
            'somebody is holding and % is not allowed. Correcting a released '
            'result is a revision, which makes a new version.',
            released_group, TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;

    -- Has a card for this child, this term, been released? Asked of the card, which
    -- every release writes for every child on the roster, so neither the conduct
    -- section being off nor a class move since can hide it. This is the check the
    -- moved child meets.
    SELECT rc.class_group_name, TRUE INTO released_group, card_went_home
    FROM gradebook_assessment a
    JOIN results_releasedcard rc
      ON rc.term_id = a.term_id
    WHERE a.id = subject.assessment_id
      AND rc.student_membership_id = subject.student_membership_id
    LIMIT 1;

    IF card_went_home THEN
        RAISE EXCEPTION
            'this card was released to a parent with %; a released card has to '
            'keep saying what it said and % is not allowed. Correcting a '
            'released mark is a revision, which makes a new version.',
            released_group, TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

# The body `0002` created, put back on reverse so that unapplying this migration
# restores exactly what was there.
PREVIOUS_FUNCTION = import_module(
    "gradebook.migrations.0002_a_released_mark_stays_released"
).LIVE_FUNCTION


class Migration(migrations.Migration):

    dependencies = [
        ("gradebook", "0007_a_marks_version_never_repeats"),
        # `results_releasedcard` arrives here, and the first check reads it.
        ("results", "0016_the_report_card_snapshot"),
    ]

    operations = [
        migrations.RunSQL(sql=LIVE_FUNCTION, reverse_sql=PREVIOUS_FUNCTION),
    ]
