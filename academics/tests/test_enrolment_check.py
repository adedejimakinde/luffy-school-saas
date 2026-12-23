"""The "Enrolment details" check and its CSV (`academics.enrolment_check`).

Two schools in every test, on the details fixture (`test_student_details`),
imported by module. St Mary's has Ada, Emeka, Bisi and Tunde in JSS 1A and
Bimpe in JSS 1B; Grace has one child of its own, who lacks everything.
"""

import csv
import io
from datetime import date

from academics import details, national
from academics.models import ClassGroup
from accounts.models import Role, User
from accounts.services import grant_membership
from results.tests.fixtures import PASSWORD
from schools.tests.tenants import connected_to

from . import test_student_details as student_details

CHECK = "/api/academics/enrolment-details/"
EXPORT = f"{CHECK}export/"
HOST = student_details.HOST
THEIR_HOST = student_details.THEIR_HOST

ALL = [
    "name on birth certificate", "date of birth", "state of origin",
    "LGA of origin", "photo", "NIN", "NLIN",
]


class CheckSetUp(student_details.DetailsSetUp):
    def setUp(self):
        super().setUp()
        self.bisi = self.children["bisi"]
        self.tunde = self.children["tunde"]
        self.number = 0

    def fill(self, child, *, without=()):
        """Record everything for `child` except what is named in `without`."""
        self.number += 1
        with connected_to(self.stmarys):
            details.record(
                child.pk,
                date_of_birth=None if "date of birth" in without else date(2013, 5, 2),
                name_as_on_birth_certificate="" if "name on birth certificate" in without else "Name On Paper",
                state_of_origin="" if "state of origin" in without else "Oyo",
                lga_of_origin="" if "LGA of origin" in without else "Ibadan North",
            )
            national.record_ids(
                child.pk,
                nin="" if "NIN" in without else f"{self.number:011d}",
                nlin="" if "NLIN" in without else f"NL-{self.number}",
            )
        if "photo" not in without:
            response = self.send_photo(self.admin, child, student_details.picture(size=(600, 800)))
            assert response.status_code == 200, response.content

    def check(self, who=None, host=HOST, term=None, class_group=None, url=CHECK):
        self.client.force_login((who or self.admin).user)
        query = {"term_id": term or self.term_id}
        if class_group:
            query["class_group_id"] = class_group
        return self.client.get(url, query, HTTP_HOST=host)

    def listed(self, **kwargs):
        """`{class name: {student name: what is missing}}`."""
        response = self.check(**kwargs)
        assert response.status_code == 200, response.content
        return {
            c["name"]: {s["name"]: s["missing"] for s in c["students"]} for c in response.json()["classes"]
        }

    def theirs(self):
        return self.listed(who=self.their_admin, host=THEIR_HOST, term=self.grace_term_id)


class WhatIsMissingTests(CheckSetUp):
    def test_each_child_is_listed_for_exactly_what_they_lack(self):
        everyone = [self.ada, self.emeka, self.bisi, self.tunde]
        for child, lacking in zip(everyone, ((), ("photo",), ("date of birth",), ("NIN", "NLIN"))):
            self.fill(child, without=lacking)
        self.fill(self.bimpe, without=("name on birth certificate",))

        listed = self.listed()

        self.assertEqual(
            listed,
            {
                "JSS 1A": {"Emeka Nwosu": ["photo"], "Bisi Ade": ["date of birth"], "Tunde Cole": ["NIN", "NLIN"]},
                "JSS 1B": {"Bimpe Ojo": ["name on birth certificate"]},
            },
        )
        self.assertEqual(self.theirs(), {"JSS 1A": {"Chidi Eze": ALL}})

    def test_every_item_on_its_own_puts_a_child_on_the_list(self):
        for item in ALL:
            with self.subTest(item=item):
                self.fill(self.ada, without=(item,))
                if item == "photo":
                    self.client.force_login(self.admin.user)
                    self.client.delete(self.details_url(self.ada, "photo"), HTTP_HOST=HOST)

                self.assertEqual(self.listed(class_group=self.jss1a_id)["JSS 1A"]["Ada Obi"], [item])
        self.assertEqual(list(self.theirs()["JSS 1A"]), ["Chidi Eze"])

    def test_a_complete_child_is_not_listed_and_a_class_counts_its_size(self):
        self.fill(self.ada)

        body = self.check(class_group=self.jss1a_id).json()

        self.assertEqual(len(body["classes"]), 1)
        self.assertEqual(body["classes"][0]["size"], 4)
        self.assertNotIn("Ada Obi", [s["name"] for s in body["classes"][0]["students"]])
        self.assertEqual(list(self.theirs()["JSS 1A"]), ["Chidi Eze"])

    def test_no_list_ever_names_the_other_schools_children(self):
        ours = [name for students in self.listed().values() for name in students]
        theirs = [name for students in self.theirs().values() for name in students]

        self.assertEqual(sorted(ours), ["Ada Obi", "Bimpe Ojo", "Bisi Ade", "Emeka Nwosu", "Tunde Cole"])
        self.assertEqual(theirs, ["Chidi Eze"])

    def test_a_class_or_term_that_is_not_here_is_a_404(self):
        self.assertEqual(self.check(class_group=999999).status_code, 404)
        self.assertEqual(self.check(term=999999).status_code, 404)
        with connected_to(self.grace):
            self.assertEqual(ClassGroup.objects.count(), 1)


class WhoMaySeeItTests(CheckSetUp):
    def test_the_office_may_and_nobody_else(self):
        parent = grant_membership(
            User.objects.create_user("mama", PASSWORD, full_name="Mama Obi"), self.stmarys, Role.PARENT
        )
        for url in (CHECK, EXPORT):
            for who in (self.admin, self.head):
                with self.subTest(url=url, who=who):
                    self.assertEqual(self.check(who=who, url=url).status_code, 200)
            for who in (self.teacher, self.bursar, self.vp, parent):
                with self.subTest(url=url, who=who):
                    self.assertEqual(self.check(who=who, url=url).status_code, 403)
            with self.subTest(url=url, who="the other school's office"):
                self.assertIn(self.check(who=self.their_admin, url=url).status_code, (403, 404))

    def test_a_teacher_named_emis_officer_is_still_not_shown_it(self):
        self.client.force_login(self.admin.user)
        response = self.client.put(
            "/api/academics/national/",
            data={"nsin": "1", "waec_centre_number": "", "neco_centre_number": "", "emis_officer": self.teacher.pk},
            content_type="application/json",
            HTTP_HOST=HOST,
        )
        self.assertEqual(response.status_code, 200, response.content)

        self.assertEqual(self.check(who=self.teacher).status_code, 403)
        self.assertEqual(list(self.theirs()["JSS 1A"]), ["Chidi Eze"])


class TheCsvTests(CheckSetUp):
    def rows(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment; filename=", response["Content-Disposition"])
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_it_holds_the_same_list_and_no_number(self):
        self.fill(self.ada, without=("photo",))

        rows = self.rows(self.check(url=EXPORT, class_group=self.jss1a_id))

        self.assertEqual(rows[0], ["Class", "Admission number", "Student name", "Missing"])
        by_name = {row[2]: row for row in rows[1:]}
        self.assertEqual(sorted(by_name), ["Ada Obi", "Bisi Ade", "Emeka Nwosu", "Tunde Cole"])
        self.assertEqual((by_name["Ada Obi"][0], by_name["Ada Obi"][3]), ("JSS 1A", "photo"))
        self.assertEqual(by_name["Emeka Nwosu"][3], ", ".join(ALL))
        self.assertNotIn(f"{self.number:011d}", str(rows))
        self.assertNotIn("Chidi Eze", str(rows))

    def test_a_name_a_spreadsheet_would_run_is_written_as_text(self):
        self.ada.display_name = "=HYPERLINK(1)"
        self.ada.save(update_fields=["display_name"])

        rows = self.rows(self.check(url=EXPORT))

        self.assertIn("'=HYPERLINK(1)", [row[2] for row in rows])
        self.assertNotIn("=HYPERLINK(1)", str(self.rows(self.check(
            who=self.their_admin, host=THEIR_HOST, term=self.grace_term_id, url=EXPORT
        ))))
