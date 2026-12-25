# School file share (`/shared/`)

Staff send documents (circulars, schemes of work, exam timetables, forms) to staff or
to the parents of a class, and the sender sees who has opened each file. The app is
`fileshare`, a school's own (in `TENANT_APPS`), so a share lives in the schema of the
school that sent it.

## What was here before

Checked on 23 December 2026 against `main` and the two pull requests open that day
(#411, grade bands; #412, Oyo calendar). Neither does any of this.

| | What it is | What this reuses |
| --- | --- | --- |
| `files` | The one upload service: size and type checks, a quota per school, files on disk under the school's schema, the nightly backup to B2 | All of it. A shared file is a new kind, `Kind.SHARED_FILE` |
| `Kind.DOCUMENT` | A PDF kind with rules and no screen. Nothing uploads one | Its PDF rules (`files.pdf`) |
| `notices` | Closed list of messages to families, each sent once | Its hours (07:00 to 20:00 Lagos), its verified channels, its cron |
| `gradebook.assignments` | Who teaches which class this term (`/subject-teachers/`), and where the class teacher enters every subject | `given_pairs()` and `scope_of()` decide which classes a teacher may send to |
| `academics.sections` | The sections a school runs, and the one a person is looking at (`docs/sections.md`) | `view_for()` narrows the class picker and Sent |
| `accounts` | Roles, guardian links | `Role`, `Guardianship`, active memberships |

## Who can send to whom

| Sender | All staff, by role, chosen staff | Parents of a class |
| --- | --- | --- |
| Principal, vice principal (academic), administrator | yes | any open class |
| Teacher | yes | only classes they teach this term on `/subject-teachers/` |
| Class teacher in nursery or primary | yes | their own arm too, with no row there, while "Class teacher enters every subject" is on for that section |
| Bursar, parent, student | no | no |

- A share has one kind of audience: all staff, staff by role, chosen staff, or the
  parents of one or more classes.
- A secondary class teacher (form teacher) who teaches no subject to the class on
  `/subject-teachers/` may not send to its parents. Opening marking to every teacher
  does not widen this, nor does a school having its class teachers enter every
  secondary subject.
- Nobody sends to a class in a section that is switched off.
- A bursar receives files and does not send them: the rule names the senders and a
  bursar is not one of them.
- Somebody with two roles has the wider of the two.
- Every rule is asked on the server when the share is sent (`fileshare.access`,
  `fileshare.sending`). The page only draws what the server offers.

## Sections (`docs/sections.md`)

- **The class picker** lists classes under their sections, youngest first, and only
  sections that are switched on. It has no headings where all its classes are in one.
- **The switcher** is on `/shared/` as on other staff pages. It narrows the picker, and
  Sent: a share to parents is listed in the sections of its classes. It is a filter for
  the eye: who may send, and a link to one share, do not ask it.
- **Always listed**: a share sent to staff, which is about no section, in Sent and in
  Shared with me; and a share no choice on the switcher would list, such as one to a
  class whose section is now off, so that it can still be withdrawn.
- **Parents** have no switcher. `/shared/family/` lists every share for each of their
  children, whatever the section, and keeps what was sent before a section went off.
- A child is a **pupil** in nursery and primary and a **student** in secondary, where the
  sender is told how many have no parent who can sign in.

## The recipient list is fixed when it is sent

`ShareRecipient` is one row per person, written with the share and never added to.

- **Staff**: everybody with an active staff membership here at that moment.
- **Parents**: every guardian linked to a child placed in the class this term, whose
  own access here is active. A guardian who has been added and has not yet answered the
  school cannot sign in here, so they are not on the list. The sender is told how many
  children had no parent to send to.
- **The sender** is never on their own list.
- A child who joins later brings nobody onto the list. A child who changes class or
  leaves takes nobody off it: a parent is on it because of the row, not the class.
- A parent keeps a share as long as they can sign in at the school. Taking a child off
  the roll keeps that (`academics.leaving`). A transfer to another Classnode school
  with no other child here ends the parent's access to the whole school, this included.
- A share sent to somebody as staff needs a staff role to open; one sent to them as a
  parent needs the parent role. A session opened with a guardian's code is a parent's
  only, so it never opens a staff circular.

## Models (all in the school's schema)

People are bare ids with the name copied beside them (`docs/tenancy.md`, option 2).

| Model | One row per | Notes |
| --- | --- | --- |
| `Share` | share sent | title, message, audience, the audience in words, classes, sender, when |
| `ShareFile` | file in it (1 to 5) | the `StoredFile` key, the name shown, the type, the size |
| `ShareRecipient` | person | user, name, and for a parent which children |
| `FileOpening` | time a file was opened | file, recipient, when |
| `ShareWithdrawal` | withdrawn share | who and when |
| `ShareReminder` | press of Remind | who, when, and the Lagos day; one per share per day |
| `ShareEmail` | email to one person | when it may go, whether it went; claimed before it is sent |

All but `ShareEmail` are append-only: a trigger refuses UPDATE and DELETE. The state of
a share is read from its rows (withdrawn if it has a `ShareWithdrawal`), never a column.
`ShareEmail` moves from waiting to claimed to an answer, once.

## Files

- **Allowed**: PDF, .doc, .docx, .xls, .xlsx, .ppt, .pptx, JPEG and PNG. The type is
  read from the contents (`files.shared`), and the stored extension and the type sent
  are the ones found, whatever the name said.
  - PDF: must open, no password, no more than 1,000 pages. Scripts, launch actions and
    embedded files are taken out, as for every PDF here (`files.pdf`).
  - .docx, .xlsx, .pptx: a zip whose own content list says it is that kind of document.
    Any other zip is refused.
  - .doc, .xls, .ppt: the old Office container, read for the stream that names the kind.
  - An Office file carrying macros is refused, old or new: a macro is a script. A
    .docx, .xlsx or .pptx with a password is refused, because it cannot be checked. A
    password on an older .doc, .xls or .ppt is not noticed: the file is shared as it is,
    and whoever opens it is asked for the password.
  - JPEG and PNG: decoded and drawn again, at most 2400 px on the long side, with no
    metadata, so a phone photo does not carry where it was taken.
- **20 MB a file.** One file per request, sent as the raw body of a PUT, so the size is
  read from `Content-Length` and refused before any of the body is read. The page also
  checks it before sending anything.
- **The quota** is the school's one storage allowance (`files.service`), shared with its
  photos and crest. The default goes from 1 GB to **2 GB**
  (`settings.FILES_DEFAULT_QUOTA_BYTES`), and platform staff set a school's own on the
  platform page, as before. The principal sees the space used on `/shared/`. Pupils'
  submitted work has an allowance of its own (`docs/assignments.md`), so it never fills this.
- **Where**: `<FILES_ROOT>/<schema>/...`, the school's own directory.
- **Uploaded first, then sent.** A file is uploaded as soon as it is chosen, while the
  sender types a title. One never sent is removed after 24 hours, and a person may have
  ten waiting at most.

## Opening a file

`GET /api/shared/files/<key>/`, the only way to one. Every time, it checks that the key
is in this school's schema, the share is not withdrawn, the signed-in person is on its
list, and they still hold the role it was sent to them in. Every "no" is the same 404.
`Kind.SHARED_FILE` has no readers on the generic `/files/` route and is never public.

The answer is an attachment with the type found, `nosniff` and a sandbox policy, never a
page. In production Django answers with the path and Caddy sends the bytes. There are no
signed links: there is no link that works without the check.

**Only recipients open a file.** The sender and the principal see who has opened it and
do not get a copy through this page unless they are on the list.

Each opening writes a `FileOpening` before the file is sent. A share is "opened" by
somebody once they have opened any file in it, and unread until then.

## Tracking, reminding, withdrawing

- The sender sees their own shares; the principal sees every share. Each shows how many
  opened it, who and when for each file, and who has not.
- **Remind** emails only those who have not opened it. Once per share per Lagos day,
  held by a unique constraint. The day is the one the emails go out on, so a press at
  22:00 and another at 08:00 cannot both reach people the same morning. Each email asks
  again as it goes: nobody who opened the file in the meantime is emailed, and nobody at
  all if the share was withdrawn.
- **Withdraw** is the sender's or the principal's. Access ends with the row. The share,
  its list and its openings stay, marked with who and when.
- Withdrawn files are deleted from storage 30 days later by the hourly `check_storage`
  (`fileshare.retention`). The nightly backups keep their own copies until they age out
  (up to 12 months, `deploy/media-backup.sh`).

## Email

Optional when sending. It names the school, says a file has been shared and links to the
page, which needs a sign-in. **It carries no file, title or message**: messages here are
a closed list with no free text (`messaging.kinds`, D3), and an inbox is less private
than a signed-in page.

- Staff: the email on their account. Parents: an email they have verified (D4). Anybody
  without one simply sees the share when they sign in.
- Between 20:00 and 07:00 it waits until 07:00, as every school email does.
- Classnode's demo school sends nothing.

## Limits

| | |
| --- | --- |
| Files in a share | 1 to 5 |
| File | 20 MB |
| Title, message | 120 and 2,000 characters |
| School storage | 2 GB by default |
| Uploads waiting to be sent, per person | 10, for 24 hours |
| Reminders | one per share per day |

The web server gives a request 60 seconds (`Dockerfile`, gunicorn's `--timeout`), so a
20 MB file needs about 3 Mbps to arrive in time. A phone's photo is made smaller first
and is far under that. Raising it is a deployment change and is not made here.

## Screens

- `/shared/` for staff: "Shared with me", "Sent", and "Share a file". On a phone "Take a
  photo" opens the camera, the photo is made smaller before it is sent, and a teacher
  with one class has it chosen already.
- `/shared/family/` for parents, linked from their report cards page.

## Tests, and the control for each

`fileshare/tests/`, with two schools in every one that touches a school;
`tests/js/shared_files.test.js` for the pages; and `tests/ui/shared_files.test.js`, which
sends a photo from one phone and opens it on another. Each rule below was broken on
purpose, its tests seen to fail, and put back (23 December 2026; the ones about sections,
`fileshare/tests/test_sections.py`, the day after).

| Rule | Broken by | Goes red |
| --- | --- | --- |
| A teacher only to parents of classes they teach | a teacher is offered and allowed every class | 3: `test_a_teacher_sends_to_the_parents_of_a_class_they_teach_and_no_other` |
| A parent or bursar cannot send | anybody with a role at the school may send | 1: `test_a_parent_a_student_and_a_bursar_cannot_send_or_upload` |
| A guardian's code is only a parent's | roles are read past the narrowing of a code session | 1: `test_a_teacher_who_is_also_a_parent_signed_in_with_a_guardians_code_cannot_send` |
| Only recipients open a file | the list is not asked who the reader is | 1: `test_nobody_else_opens_it_even_with_the_exact_link` |
| The role it was sent to them in | the role they hold now is not asked | 1: `test_a_colleague_sent_a_file_as_staff_who_is_now_only_a_parent_cannot_open_it` |
| A signed-out visitor is refused | the route asks for no sign-in | 1: `test_nobody_else_opens_it_even_with_the_exact_link` |
| Another school's file, by exact link | the link is looked up in every school, and the path check is off | 1: `test_a_person_at_both_schools_opens_each_schools_file_only_there` |
| The list is fixed: joining later gives nothing | the class's parents today are let in too | 1: `test_a_child_who_joins_later_does_not_bring_the_earlier_share` |
| The list is fixed: leaving takes nothing | only the class's parents today are let in | 1: `test_a_parent_whose_child_changes_class_or_leaves_keeps_what_was_sent` |
| A withdrawn share cannot be opened | the withdrawal is not asked about | 2: `test_nobody_opens_a_withdrawn_share_and_its_history_stays` |
| Only the sender and the principal manage it | any member of staff sees and withdraws any share | 1: `test_only_the_sender_and_the_principal_see_and_withdraw_a_share` |
| The type is read from the contents | anything unknown is taken as a PDF | 2: `test_a_pdf_that_cannot_be_checked_is_refused_and_one_with_a_script_loses_it` |
| Macros are refused | a file with macros is let through | 1: `test_macros_are_refused_in_every_format` |
| 21 MB is refused before it is read | the declared size is not checked | 1: `test_a_21_mb_file_is_refused_before_any_of_it_is_read` |
| A size header that lies | the bytes are not counted as they are read | 1: `test_a_header_that_lies_about_the_size_does_not_get_more_in` |
| A school over its quota | the quota is not checked when a file arrives | 1: `test_a_school_over_its_quota_cannot_upload_and_another_still_can` |
| An unsent upload is its sender's alone | any upload can be looked up | 1: `test_an_upload_is_its_senders_alone_until_it_is_shared` |
| The space used is the principal's | everybody is shown it | 1: `test_the_principal_alone_is_shown_the_space_used_of_2_gb` |
| Sent as an attachment | the picture is sent inline | 1: `test_a_recipient_opens_it_as_an_attachment_that_is_never_a_page` |
| Sent with nosniff | the header is not `nosniff` | 1: `test_a_recipient_opens_it_as_an_attachment_that_is_never_a_page` |
| Opening records who and when | nothing is written | 1: `test_opening_records_who_and_when_each_time_and_marks_it_read` |
| Remind picks only the unopened | everybody on the list is picked | 1: `test_remind_emails_only_those_who_have_not_opened_it` |
| An email asks again if it was opened | it is sent whatever happened since | 2: `test_somebody_who_opens_it_after_the_press_is_not_emailed` |
| Remind once a day | each press counts as another day | 3: `test_one_pressed_at_night_is_the_next_days` |
| Two presses at once | the row's day is not today's, so the constraint has nothing to hold | 3: `test_one_pressed_at_night_is_the_next_days` |
| The day is the one the emails go | the day of the press is counted | 1: `test_one_pressed_at_night_is_the_next_days` |
| The demo school sends nothing | no school is quiet | 1: `test_the_demo_school_sends_nothing` |
| History is append-only in Postgres | the triggers do not fire on UPDATE or DELETE | 1: `test_postgres_refuses_to_change_or_delete_any_of_the_history` |
| Withdrawn files go after 30 days | they are kept for 3,000 days | 1: `test_a_withdrawn_shares_files_go_after_30_days_and_its_history_stays` |
| Not before 30 days | they go after 3 days | 1: `test_a_withdrawn_shares_files_go_after_30_days_and_its_history_stays` |
| A sent file is never swept | the sweep does not ask whether it was sent | 2: `test_a_withdrawn_shares_files_go_after_30_days_and_its_history_stays` |
| The class teacher of a nursery or primary arm sends to it | only a Subject teachers row counts | 9: `test_a_primary_class_teacher_sends_to_their_own_arms_parents_and_no_other_arms` |
| Their own arm and no other | every arm of such a section counts | 3: the same test |
| Only while the class teacher enters every subject | the setting is not asked | 1: `test_where_subject_teachers_enter_primary_a_row_is_needed_again` |
| Not in secondary | secondary's marks setting counts too | 1: `test_a_secondary_class_teacher_still_needs_a_row_whatever_the_marks_setting` |
| Nobody sends to a section that is off | closed classes are offered; then, only the section is not asked | 1 each: `test_nobody_sends_to_a_section_that_is_off_and_it_comes_back_with_it` |
| The picker follows the switcher | it lists every class they may send to | 3: `test_the_picker_groups_by_section_and_follows_the_switcher` |
| The picker names each section | no name is sent | 5: the same test |
| Sent follows the switcher | nothing is narrowed | 1: `test_sent_follows_it_and_a_share_to_staff_is_in_every_section` |
| A share to staff or to a section that is off is always listed | only the section looked at is listed | 2: `test_what_was_sent_there_before_is_still_the_familys_and_can_be_withdrawn` |
| A parent sees every child's shares | only secondary's are listed | 3: `test_a_parent_with_a_child_in_primary_3_and_one_in_jss_2_sees_both` |
| Pupil in primary, student in secondary | "student" for everybody | 1: `test_a_child_is_a_pupil_in_primary_and_a_student_in_secondary` |

## Out of scope

Replies and comments, folders, sharing with students, sharing between schools, viewing a
file inside Classnode, virus scanning, SMS or WhatsApp notices, editing a share after it
is sent, scheduled sending, and sending one share to staff and parents at once.
