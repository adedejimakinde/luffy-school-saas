# Enrolment details

The details Oyo schools are asked for about each student, and a check that shows
what is missing. It is for every school; nothing here depends on the template.

## Name as on birth certificate

Optional, on the student's record beside the usual name (the roll, Details) and in
the student import. Typed exactly as the certificate has it: only the spaces are
tidied. A blank in an import never clears it.

## The photo check

On the student's Details panel, and in the answer to an upload once the photo has
been drawn (`academics.details.photo_flags`). It flags a photo that is:

- missing;
- under 300 x 300 pixels, either way;
- not portrait or square (wider than it is tall).

A file over the upload limit (15 MB, `files.kinds`) is flagged on the page before
it is sent, and refused by the server. The panel shows the guide "Plain light
background, face centred, no cap." Nothing looks for a face, and a flagged photo is
kept: the flag is advice.

The size judged is the stored master's, which is the upload's own unless its long
side was over 1200 px. A photo from before the upload service is kept only as the
card's 280 x 360 crop, so its size is not judged.

## The "Enrolment details" check

On the National CA page (`/results/national-ca/`), under the readiness check, for
the term and class chosen there. It lists each student lacking any of: the name on
the birth certificate, date of birth, state of origin, LGA of origin, photo, NIN or
NLIN, with a link to the student's record. "Download CSV" gives the same list
(Class, Admission number, Student name, Missing). The file says only that a NIN is
missing, never what one is.

It is for the principal and an administrator, the roles that keep a student's
details. A teacher or a parent is refused, and so is a teacher named EMIS officer,
who uses the rest of that page but is not shown this section.
